"""Real PostgreSQL races; every event, amount and identifier is synthetic."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
import os
import subprocess
import sys
from threading import Barrier
import unittest
from uuid import uuid4

from backend import db
from backend import queue_service as q
from m3 import contract as m

BRIOI = m.choose('HappyWan', 480, 'standard')
LOOPLING = m.choose('Kling 4.5', 480, 'text_or_frames')


def uid():
    return str(uuid4())


@unittest.skipUnless(os.getenv('FILM_TEST_SOCKET'), 'Ayrı test kümesi gerekli.')
class QueueTests(unittest.TestCase):
    def setUp(self):
        with db.connect() as conn:
            self.scope = db.scope_for(conn, 'D01', 'D01-S04', 2, take=uid())
            self.other = db.scope_for(conn, 'D02', 'D02-S04', 2, take=uid())

    def simulate(self, route=BRIOI, scope=None):
        with db.connect() as conn:
            return q.simulate_route(conn, scope or self.scope, route, uid())['trial_id']

    def finish(self, conn, scope, trial_id, external_id=None):
        if external_id is None:
            external_id = uid()
            q.record_event(conn, scope, trial_id, 'sent', external_id)
        q.record_event(conn, scope, trial_id, 'completed', external_id, actual='0.15')

    def race(self, fn):
        start = Barrier(2, timeout=5)

        def worker(i):
            with db.connect() as conn:
                start.wait()
                try:
                    return fn(conn, i)
                except ValueError:
                    return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, (0, 1)))

    def test_all_offline_adapters(self):
        with db.connect() as conn:
            trials = []
            for r in m.ROUTES:
                route = m.choose(r['model'], r['height'], r['mode'])
                if route['origin'] != 'M3':
                    with self.assertRaises(ValueError):
                        q.simulate_route(conn, self.scope, route, uid())
                    continue
                trial = q.simulate_route(conn, self.scope, route, uid())
                self.assertFalse(trial['allowed'])
                self.assertTrue(trial['simulated'])
                self.assertIsNone(trial['actual_usd'])
                self.assertEqual(trial['replay_key'],
                                 trial['trial_id'] if r['provider'] == 'loopling' else None)
                trials.append(trial)
            self.assertEqual(len(trials), 6)
            self.assertEqual(len({t['job_id'] for t in trials}), 1)
            self.assertEqual(len({t['trial_id'] for t in trials}), 6)
            self.assertEqual(trials[1]['estimate'], '0.07')  # 5 s output + 2 s reference
            self.assertEqual(trials[3]['unit'], 'quote')
            self.assertEqual(trials[0]['unit'], 'included')
            self.assertEqual(trials[5]['unit'], 'per_million_tokens')
            self.assertEqual(trials[5]['estimate'], '0.015')

    def test_concurrent_request_replay_and_changed_binding(self):
        request = uid()
        a, b = self.race(lambda conn, _: q.simulate_route(conn, self.scope, LOOPLING, request))
        self.assertIsNotNone(a)
        self.assertEqual(a, b)
        with db.connect() as conn:
            rows = [t for t in q.list_trials(conn, self.scope) if t['take'] == self.scope.take]
            self.assertEqual(rows, [a])
            for scope, route in ((self.other, LOOPLING), (self.scope, BRIOI)):
                with self.assertRaises(ValueError):
                    q.simulate_route(conn, scope, route, request)
            self.assertNotIn(a, q.list_trials(conn, self.other))

    def test_foreign_scope_or_old_revision(self):
        t = self.simulate()
        with db.connect() as conn:
            for field, value in dict(project='D02', production='D02', scene='S06', episode='E02',
                                     work='D01-S06', attempt=1, edition='1' * 64, epoch='old',
                                     revision='old', plan='P02', take='another').items():
                with self.subTest(field), self.assertRaises(ValueError):
                    q.claim(conn, replace(self.scope, **{field: value}), t, uid())
            with self.assertRaises(ValueError):
                q.recover(conn, self.other, t)
            with self.assertRaises(ValueError):
                q.record_event(conn, self.scope, t, 'sent', uid())
            self.assertEqual(q.recover(conn, self.scope, t), 'NO_DISPATCH')

    def test_concurrent_workers_one_trial(self):
        t = self.simulate()
        winners = self.race(lambda conn, _: q.claim(conn, self.scope, t, uid()))
        self.assertEqual(winners.count(None), 1)
        with db.connect() as conn:
            self.finish(conn, self.scope, t)

    def test_one_provider_slot_across_projects(self):
        jobs = [(self.scope, self.simulate()), (self.other, self.simulate(scope=self.other))]
        results = self.race(lambda conn, i: q.claim(conn, *jobs[i], uid()))
        self.assertEqual(results.count(None), 1)
        blocked = results.index(None)
        with db.connect() as conn:
            self.finish(conn, *jobs[1 - blocked])
            q.claim(conn, *jobs[blocked], uid())
            self.finish(conn, *jobs[blocked])

    def test_one_take_cannot_run_on_two_providers(self):
        trials = [self.simulate(), self.simulate(LOOPLING)]
        results = self.race(lambda conn, i: q.claim(conn, self.scope, trials[i], uid()))
        self.assertEqual(results.count(None), 1)
        blocked = results.index(None)
        with db.connect() as conn:
            self.finish(conn, self.scope, trials[1 - blocked])
            with self.assertRaises(ValueError):
                q.claim(conn, self.scope, trials[blocked], uid())

    def test_preflight_nonce_and_account_binding(self):
        a = self.simulate()
        b = self.simulate(LOOPLING, self.other)
        nonce = uid()
        with db.connect() as conn:
            with self.assertRaises(ValueError):
                q.claim(conn, self.scope, a, a)
            q.claim(conn, self.scope, a, nonce)
            with self.assertRaises(ValueError):
                q.claim(conn, self.other, b, nonce)
            q.claim(conn, self.other, b, uid())  # independent capacity
            self.finish(conn, self.scope, a)
            self.finish(conn, self.other, b)
        scope = replace(self.other, take=uid())
        trial = self.simulate(LOOPLING, scope)
        with db.connect() as conn:
            conn.execute("UPDATE queue_trials SET account_alias='different' WHERE trial_id=%s", (trial,))
            with self.assertRaises(ValueError):
                q.claim(conn, scope, trial, uid())
            conn.rollback()

    def test_process_crash_before_external_id(self):
        # A real process exits abruptly, once before commit and once just after.
        trial, alternative = self.simulate(), self.simulate(LOOPLING)
        script = """
import os, sys
from backend import db, queue_service as q
conn = db.connect()
scope = db.scope_for(conn, 'D01', 'D01-S04', 2, take=sys.argv[1])
q.claim(conn, scope, sys.argv[2], sys.argv[3])
if sys.argv[4] == 'commit':
    conn.commit()
os._exit(42)
"""
        for phase, action in [('rollback', 'NO_DISPATCH'), ('commit', 'RECONCILE_JOB_AND_COST')]:
            proc = subprocess.run([sys.executable, '-B', '-c', script, self.scope.take, trial,
                                   uid(), phase], timeout=15)
            self.assertEqual(proc.returncode, 42)
            with db.connect() as conn:
                self.assertEqual(q.recover(conn, self.scope, trial), action)
        with db.connect() as conn:
            for t in (trial, alternative):
                with self.assertRaises(ValueError):
                    q.claim(conn, self.scope, t, uid())
            self.finish(conn, self.scope, trial, uid())  # delayed external confirmation

    def test_lost_reply_unknown_cost_and_late_events(self):
        trial, alternative = self.simulate(LOOPLING), self.simulate()
        external_id = uid()
        with db.connect() as conn:
            q.claim(conn, self.scope, trial, uid())
            timeout = q.record_event(conn, self.scope, trial, 'uncertain', None)
            self.assertEqual(timeout['replay_key'], trial)
            self.assertIsNone(timeout['actual_usd'])
        with db.connect() as conn:
            self.assertEqual(q.recover(conn, self.scope, trial), 'RECONCILE_JOB_AND_COST')
            q.record_event(conn, self.scope, trial, 'running', external_id)
            self.assertEqual(q.recover(conn, self.scope, trial), 'READ_STATUS_ONLY')
            with self.assertRaises(ValueError):
                q.record_event(conn, self.scope, trial, 'completed', uid())
            q.record_event(conn, self.scope, trial, 'completed', external_id)
            self.assertEqual(q.recover(conn, self.scope, trial), 'RECONCILE_JOB_AND_COST')
            with self.assertRaises(ValueError):
                q.completed_trial(conn, self.scope, trial)
            with self.assertRaises(ValueError):
                q.claim(conn, self.scope, alternative, uid())
            for _ in range(2):
                self.finish(conn, self.scope, trial, external_id)
            for event, cost in [('running', None), ('failed', '0'), ('completed', '0.01')]:
                with self.assertRaises(ValueError):
                    q.record_event(conn, self.scope, trial, event, external_id, actual=cost)
            self.assertEqual(q.recover(conn, self.scope, trial), 'VERIFY_LOCAL_RECEIPT')
            saved, cost = q.completed_trial(conn, self.scope, trial)
            self.assertEqual(saved.replay_key, trial)
            self.assertEqual((saved.state, cost), ('completed', Decimal('0.15')))
            self.assertNotEqual(timeout['estimate'], str(cost))

    def test_failure_requires_cost_reconciliation_and_new_trial(self):
        a, b = self.simulate(), self.simulate(LOOPLING)
        external_id = uid()
        with db.connect() as conn:
            q.claim(conn, self.scope, a, uid())
            q.record_event(conn, self.scope, a, 'sent', external_id)
            q.record_event(conn, self.scope, a, 'failed', external_id)
            with self.assertRaises(ValueError):
                q.claim(conn, self.scope, b, uid())
            q.record_event(conn, self.scope, a, 'failed', external_id, actual='0.04')
            with self.assertRaises(ValueError):
                q.claim(conn, self.scope, a, uid())
            q.claim(conn, self.scope, b, uid())
            self.finish(conn, self.scope, b)
