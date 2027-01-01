"""Host worker failure boundaries. Disposable local PostgreSQL and synthetic responses only."""
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, call, patch
from uuid import uuid4

from araclar import draft_archive
from araclar.submission_transport import Transports
from araclar.submission_worker import JobReceipt, Worker, _response
from araclar.test_take_submission_gate import panel_fixture
from backend import db, local, submission_queue as ledger
from backend.tests.test_submission_queue import approval


class SubmissionFailureTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = cls.enterClassContext(local.temporary_cluster())
        with db.connect() as conn:
            conn.execute("""UPDATE applications SET epoch='test-worker'
                            WHERE project_id='D01' AND work_id='D01-S04' AND attempt=2""")
            conn.execute("""UPDATE panel_mapping SET remote_work='test-panel'
                            WHERE project_id='D01' AND work_id='D01-S04'""")

    def prepare(self, provider="brioi"):
        with db.connect() as conn:
            scope = db.scope_for(conn, "D01", "D01-S04", 2, plan=str(uuid4()))
        self.request = ledger.prepare(scope, provider, "test-account", "A blue square rises.",
                                      request_id=str(uuid4()))
        _, offer, grant = approval(self.request)
        self.panel = Mock(side_effect=panel_fixture(replace(scope, work=self.request.remote_work)))
        self.quote = Mock(return_value=offer)
        self.director = Mock(return_value=grant)
        self.bill = Mock(return_value=None)
        self.offline = Mock(side_effect=AssertionError("No live connector"))
        self.transport = Transports(rest_key=self.offline, mcp_call=self.offline, https=self.offline)
        self.send = Mock()
        self.transport.submit = Mock(side_effect=self.dispatch)
        self.transport.poll = Mock()
        self.transport.download = Mock(wraps=self.transport.download)
        return self.restart()

    def dispatch(self, *args, before_send):
        before_send()
        return self.send(*args)

    def restart(self):
        return Worker(panel_call=self.panel, quote=self.quote, director=self.director,
                      settlement=self.bill, transports=self.transport)

    def row(self):
        with db.connect() as conn:
            return ledger.locked(conn, self.request)

    def check(self, result, state, action, *, actual=None):
        self.assertEqual((result["state"], result["action"]), (state, action))
        self.assertIs(result["allowed"], False)
        self.assertIs(result["requires_director"], True)
        self.assertIs(result["auto_retry"], False)
        if actual is None:
            self.assertIsNone(result["actual_usd"])
        else:
            self.assertEqual(Decimal(result["actual_usd"]), actual)

    def tearDown(self):
        # Every case exercises exactly one original send, no repeat approvals or dispatches.
        self.offline.assert_not_called()
        self.quote.assert_called_once_with(self.request)
        self.director.assert_called_once_with(self.request, self.quote.return_value)
        self.assertEqual([c.args[0] for c in self.panel.call_args_list],
                         ["film_agency_status", "film_agency_preflight", "film_agency_status"])
        self.transport.submit.assert_called_once()
        row = self.row()
        self.send.assert_called_once_with(self.request.provider, self.request.account,
                                          self.request.payload, row["trial_id"])
        with self.assertRaises(ValueError):
            self.restart().review(self.request)
        with db.connect() as conn:
            for table in ("submission_media", "output_receipts"):
                self.assertIsNone(conn.execute("SELECT 1 FROM " + table +
                                               " WHERE trial_id=%s", (row["trial_id"],)).fetchone())
            self.assertIsNone(row["proposal_sha"])
            conn.execute("DELETE FROM queue_trials WHERE trial_id=%s", (row["trial_id"],))

    def test_lost_acknowledgment_cannot_retry_poll_or_change_request(self):
        worker = self.prepare("loopling")
        self.send.side_effect = TimeoutError("private transport detail")
        first = worker.step(self.request)
        self.check(first, "uncertain", "reconcile")
        self.assertNotIn("private transport detail", str(first))
        self.assertIsNone(self.row()["provider_job"])
        restarted = self.restart()
        self.assertEqual(restarted.submit(self.request), first)
        self.assertEqual(restarted.step(self.request), first)
        for change in (dict(prompt="A circle moves."), dict(account="another"), dict(job=str(uuid4())),
                       dict(provider="brioi"), dict(remote_work="different")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                restarted.submit(replace(self.request, **change))
        self.transport.poll.assert_not_called()
        self.transport.download.assert_not_called()
        self.bill.assert_not_called()

    def test_only_confirmed_account_receipt_can_recover_an_unknown_job(self):
        worker = self.prepare()
        self.send.side_effect = TimeoutError()
        lost = worker.step(self.request)
        receipt = JobReceipt(lost["trial_id"], self.request.identity, "task_recovered")
        worker = self.restart()
        for bad in (None, replace(receipt, intent="other"), replace(receipt, trial_id=str(uuid4())),
                    replace(receipt, provider_job="vgen_wrong")):
            self.assertEqual(worker.reconcile(self.request, lookup=Mock(return_value=bad)), lost)
        self.transport.poll.assert_not_called()
        lookup = Mock(return_value=receipt)
        self.transport.poll.side_effect = [dict(id="task_other", status="queued"),
                                           dict(id="task_recovered", status="in_progress")]
        self.assertEqual(worker.reconcile(self.request, lookup=lookup), lost)
        self.assertIsNone(self.row()["provider_job"])
        self.check(worker.reconcile(self.request, lookup=lookup), "running", "poll")
        self.assertEqual(self.row()["provider_job"], "task_recovered")
        with self.assertRaises(ValueError):
            worker.reconcile(self.request, lookup=lookup)
        self.assertEqual(lookup.call_count, 2)

    def test_ambiguous_ack_retains_only_validated_identity_for_polling(self):
        worker = self.prepare()
        self.send.return_value = dict(id="task_known", status="unrecognized")
        self.check(worker.step(self.request), "uncertain", "reconcile")
        self.assertEqual(self.row()["provider_job"], "task_known")
        self.transport.poll.return_value = dict(id="task_known", status="in_progress")
        self.check(self.restart().advance(self.request), "running", "poll")

    def test_echoed_higgsfield_settings_cannot_change_price_or_request(self):
        worker = self.prepare("higgsfield")
        result = dict(id="one", type="video", model=self.request.target[3], status="queued")
        self.send.return_value = dict(results=[result])
        self.check(worker.step(self.request), "sent", "poll")
        item = dict(index=0, job_id="one", status="in_progress")
        for change in [dict(use_credits=True), dict(use_unlim=1), dict(duration=8),
                       dict(resolution="720p"), dict(count=2), dict(prompt="Unexpected")]:
            self.transport.poll.return_value = dict(jobs=[dict(item, params=change)])
            self.check(worker.advance(self.request), "uncertain", "reconcile")
        self.transport.download.assert_not_called()
        self.bill.assert_not_called()

    def test_contradictory_delivery_flags_never_download(self):
        worker = self.prepare("loopling")
        url = "https://media.loopling.ai/clip.mp4?sig=fixture"
        completed = dict(id="vgen_clip", status="succeeded", video_url=url)
        self.assertEqual(_response(self.request, completed, "vgen_clip"), ("vgen_clip", "completed", url))
        self.send.return_value = dict(id="vgen_clip", status="queued")
        self.check(worker.step(self.request), "sent", "poll")
        for change in [dict(success=False), dict(result_expired=True), dict(video=dict(url=url+"2")),
                       dict(video=dict(url=url, content_type="text/plain"))]:
            self.transport.poll.return_value = dict(completed, **change)
            self.check(worker.advance(self.request), "uncertain", "reconcile")
        self.transport.download.assert_not_called()
        self.bill.assert_not_called()

    def test_cdn_hint_is_never_a_credential_target(self):
        worker = self.prepare()
        self.send.return_value = dict(id="task_bound", status="completed",
                                      metadata=dict(url="https://example.invalid/media.mp4"))
        self.transport.download.side_effect = TimeoutError()
        self.check(worker.submit(self.request), "completed", "reconcile_media")
        self.assertEqual(self.transport.download.call_args.args[3],
                         "https://vip.brioi.com/v1/videos/task_bound/content")

    def test_conflicting_prompt_cannot_bind_an_acknowledged_job(self):
        worker = self.prepare()
        self.send.return_value = dict(id="task_wrong", status="failed", model="happywan",
                                      request=dict(model="happywan", prompt="A different scene."))
        self.check(worker.submit(self.request), "uncertain", "reconcile")
        self.assertIsNone(self.row()["provider_job"])
        self.bill.assert_not_called()

    def test_compact_job_with_other_prompt_cannot_report_failure(self):
        worker = self.prepare("higgsfield")
        self.send.return_value = dict(results=[dict(id="one", status="pending", type="video",
                                                    model=self.request.target[3])])
        self.check(worker.submit(self.request), "sent", "poll")
        self.transport.poll.return_value = dict(jobs=[dict(index=0, job_id="one", status="failed",
                                                          prompt="Unexpected prompt.")])
        self.check(self.restart().step(self.request), "uncertain", "reconcile")
        self.assertEqual(self.row()["provider_job"], "one")
        self.transport.poll.assert_called_once_with("higgsfield", "test-account", "one")
        self.bill.assert_not_called()

    def test_poll_timeout_and_wrong_job_recover_only_on_the_known_identifier(self):
        worker = self.prepare()
        self.send.return_value = dict(id="task_ours", status="queued")
        self.check(worker.step(self.request), "sent", "poll")
        self.transport.poll.side_effect = [TimeoutError(), dict(id="task_other", status="failed"),
                                           dict(id="task_ours", status="in_progress")]
        for _ in range(2):
            self.check(self.restart().step(self.request), "uncertain", "reconcile")
            self.assertEqual(self.row()["provider_job"], "task_ours")
        self.check(self.restart().step(self.request), "running", "poll")
        self.assertEqual(self.transport.poll.call_args_list, [call("brioi", "test-account", "task_ours")] * 3)
        self.bill.assert_not_called()

    def test_failed_job_must_reconcile_even_when_no_output_exists(self):
        worker = self.prepare()
        self.send.return_value = dict(id="task_failed", status="failed")
        bill = ledger.Settlement(self.request.identity, "task_failed", Decimal("0.01"))
        self.bill.side_effect = [None, TimeoutError(), replace(bill, intent="wrong"),
                                 replace(bill, provider_job="task_other"),
                                 replace(bill, actual_usd=Decimal("0.024")), bill]
        for _ in range(5):
            self.check(worker.step(self.request), "failed", "reconcile")
            self.assertIsNone(self.row()["actual_usd"])
        self.check(self.restart().step(self.request), "failed", "stop", actual=bill.actual_usd)
        self.check(self.restart().step(self.request), "failed", "stop", actual=bill.actual_usd)
        self.assertEqual(self.bill.call_args_list, [call(self.request, "task_failed")] * 6)
        self.transport.poll.assert_not_called()
        self.transport.download.assert_not_called()

    def test_other_job_url_then_unreadable_bytes_never_reach_the_archive(self):
        worker = self.prepare()
        wrong = "https://vip.brioi.com/v1/videos/task_other/content"
        correct = "https://vip.brioi.com/v1/videos/task_ours/content"
        self.send.return_value = dict(id="task_ours", status="completed", result_url=wrong)
        # Wrap the real URL validator. Even a credential lookup would trip the offline guard.
        self.check(worker.submit(self.request), "completed", "reconcile_media")
        self.transport.download.assert_called_once()
        self.assertEqual(self.transport.download.call_args.args[3], wrong)
        self.offline.assert_not_called()

        def corrupt(provider, account, job, url, path):
            path.write_bytes(b"invalid synthetic media")

        self.transport.download.side_effect = corrupt
        self.transport.poll.return_value = dict(self.send.return_value, result_url=correct)
        with patch.object(draft_archive, "probe", wraps=draft_archive.probe) as probe:
            self.check(self.restart().step(self.request), "completed", "reconcile_media")
            probe.assert_called_once()
        self.transport.poll.assert_called_once_with("brioi", "test-account", "task_ours")
        self.assertEqual(self.transport.download.call_args.args[3], correct)
        self.assertEqual(list((self.root / "projects" / "D01" / "media").iterdir()), [])
        self.bill.assert_not_called()
