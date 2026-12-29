"""Exercise a real local PostgreSQL restart, pg_dump and pg_restore on fixtures."""
import os
import unittest
from uuid import uuid4

from backend import db, local, queue_service as queue
from m3 import contract as m


def snapshot(conn):
    return {
        'migrations': conn.execute('SELECT * FROM schema_migrations ORDER BY version').fetchall(),
        'projects': conn.execute('SELECT * FROM projects ORDER BY project_id').fetchall(),
        'episodes': conn.execute('SELECT * FROM episodes ORDER BY project_id, episode_id').fetchall(),
        'works': conn.execute('SELECT * FROM works ORDER BY project_id, work_id').fetchall(),
        'applications': conn.execute(
            'SELECT * FROM applications ORDER BY project_id, work_id, attempt').fetchall(),
        'mappings': conn.execute('SELECT * FROM panel_mapping ORDER BY project_id, work_id').fetchall(),
        'drafts': conn.execute('SELECT * FROM drafts ORDER BY project_id, work_id, attempt, session_id').fetchall(),
        'comparisons': conn.execute('SELECT * FROM comparison_plans ORDER BY request_id').fetchall(),
        'jobs': conn.execute('SELECT * FROM queue_jobs ORDER BY job_id').fetchall(),
        'trials': conn.execute('SELECT * FROM queue_trials ORDER BY trial_id').fetchall(),
    }


@unittest.skipUnless(os.getenv('FILM_TEST_SOCKET'), 'Ayrı test kümesi gerekli.')
class RestartTests(unittest.TestCase):
    def test_restart_and_restore_in_separate_database(self):
        # This test owns the only postmaster it stops. The suite's socket and
        # any ongoing application process stay untouched throughout.
        suite_socket = db.socket_dir()
        root = self.enterContext(local.temporary_cluster())
        self.assertEqual(db.socket_dir(), root / 'socket')
        self.assertNotEqual(db.socket_dir(), suite_socket)
        session = uuid4()
        request = str(uuid4())
        route = m.choose('Kling 4.5', 480, 'text_or_frames')
        with db.connect() as conn:
            started = conn.execute('SELECT pg_postmaster_start_time() AS t').fetchone()['t']
            conn.execute("UPDATE works SET title='Başlangıçta korunacak başlık' "
                         "WHERE project_id='D01' AND work_id='D01-S06'")
            conn.execute("INSERT INTO drafts VALUES ('D01','D01-S06',2,%s,3,'Kaydedilmiş taslak')",
                         (session,))
            scope = db.scope_for(conn, 'D01', 'D01-S06', 2)
            trial = queue.simulate_route(conn, scope, route, request)
            trial_id = trial['trial_id']
            queue.claim(conn, scope, trial_id, str(uuid4()))
        with db.connect() as conn:
            from psycopg.types.json import Jsonb
            conn.execute("""INSERT INTO comparison_plans
                (request_id,project_id,work_id,version,fingerprint,payload,simulations)
                VALUES (%s,'demo','local',1,%s,%s,%s)""",
                (uuid4(), '0' * 64, Jsonb(dict(plan='P01', take='T01', revision='v2',
                    prompt='A local comparison', aspect='16:9', seconds=5,
                    variants=[dict(provider='brioi', model='HappyWan', height=480, mode='standard',
                                   seed=None, override='', note='', clip_id=None)])),
                 Jsonb([dict(estimate='0.07', reference_kind='video', pin=None, fingerprint='1'*64)])))
            queue.record_event(conn, scope, trial_id, 'sent', 'fixture-external-job')
            before = snapshot(conn)
            self.assertEqual([len(before[k]) for k in ('projects', 'works', 'applications')], [2, 3, 6])
            self.assertEqual(before['works'][1]['title'], 'Başlangıçta korunacak başlık')
            self.assertEqual(before['drafts'][0]['session_id'], session)
            self.assertEqual(before['trials'][0]['replay_key'], trial_id)

        local.stop()
        local.start()  # migration and seed are run again
        with db.connect() as conn:
            self.assertGreater(conn.execute('SELECT pg_postmaster_start_time() AS t').fetchone()['t'],
                               started)
            self.assertEqual(snapshot(conn), before)
            self.assertEqual(queue.recover(conn, scope, trial_id), 'READ_STATUS_ONLY')
            self.assertEqual(queue.simulate_route(conn, scope, route, request)['trial_id'], trial_id)

        dump = local.backup()
        self.assertGreater(dump.stat().st_size, 0)
        restored = local.restore_copy(dump)
        self.assertNotEqual(restored, db.DATABASE)
        with db.connect(restored) as conn:
            self.assertEqual(conn.execute('SELECT current_database() AS db').fetchone()['db'], restored)
            self.assertEqual(snapshot(conn), before)
            self.assertEqual(queue.recover(conn, scope, trial_id), 'READ_STATUS_ONLY')
            queue.record_event(conn, scope, trial_id, 'completed', 'fixture-external-job', actual='0.04')
            conn.execute('UPDATE drafts SET version=4 WHERE session_id=%s', (session,))
        with db.connect() as conn:
            self.assertEqual(snapshot(conn), before)
