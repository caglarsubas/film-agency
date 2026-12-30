"""Inert, redacted projections of the three supported pilot events."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from backend import draft_pilot
from backend.result_events import acknowledgment, completion


REFERENCE = "https://media.invalid/çekim.mp4?x=1%2F2&y=3"
JOB = "fixture-1"
HIGGS = dict(id=JOB, model="seedance_2_5", type="video", status="queued")
WAIT = dict(index=0, job_id=JOB, status="completed", result_url=REFERENCE)
REST = (("brioi", "task_01", "happywan", "video", "completed", "metadata"),
        ("loopling", "vgen_02", "kling-4.5", "video.generation", "succeeded", "video"))


class ResultEventsTests(TestCase):
    def reject(self, fn, provider, *responses):
        for response in responses:
            with self.assertRaisesRegex(ValueError, "^Invalid pilot event$"):
                fn(provider, response)

    def test_projections_do_not_read_write_or_normalize_urls(self):
        for target in ("socket.socket", "os.getenv", "builtins.open", "io.open"):
            self.enterContext(patch(target, side_effect=AssertionError(target)))
        expected = sha256(REFERENCE.encode("utf-8")).hexdigest()
        events = [
            ("higgsfield", JOB, dict(results=[HIGGS]),
             dict(results=[dict(HIGGS, status="completed", results=dict(rawUrl=REFERENCE))])),
            ("higgsfield", JOB, dict(results=[HIGGS]), dict(jobs=[WAIT])),
            ("brioi", "task_a", dict(id="task_a", status="queued"),
             dict(id="task_a", status="completed", result_url=REFERENCE)),
        ]
        for provider, job, model, kind, status, field in REST:
            sent = dict(id=job, task_id=job, status="queued", model=model, object=kind,
                        request=dict(prompt=draft_pilot.PROMPT, model=model))
            events.append((provider, job, sent, dict(sent, status=status, **{field: dict(url=REFERENCE)})))
        original = deepcopy(events)
        for provider, job, ack, result in events:
            self.assertEqual(acknowledgment(provider, ack), job)
            self.assertEqual(completion(provider, result), (job, expected))
            self.reject(acknowledgment, provider, result)
            self.reject(completion, provider, ack)
        self.assertEqual(events, original)
        other = dict(WAIT, result_url=REFERENCE.replace("%2F", "%2f"))
        self.assertNotEqual(completion("higgsfield", dict(jobs=[other]))[1], expected)

    def test_ambiguous_input_never_assigns_a_job(self):
        for provider in (None, [], "other", "Higgsfield", "higgsfield", "brioi", "loopling"):
            for fn in (acknowledgment, completion):
                self.reject(fn, provider, None, [], {}, dict(id=[], status="queued"))
        self.reject(acknowledgment, "higgsfield",
                    dict(jobs=[dict(WAIT, status="pending")]), dict(results=[HIGGS, HIGGS]),
                    dict(results=[HIGGS], unlim_choice=True), dict(results=[HIGGS], adjustments={}),
                    dict(results=[dict(HIGGS, results=dict(rawUrl=REFERENCE))]),
                    dict(results=[dict(HIGGS, type="image")]), dict(results=[dict(HIGGS, model="latest")]))
        for status in ("pending", "waiting", "queued"):
            self.assertEqual(acknowledgment("higgsfield", dict(results=[dict(HIGGS, status=status)])), JOB)

    def test_compact_lookup_requires_one_unambiguous_job(self):
        for key, value in (("index", False), ("index", 1), ("job_id", None), ("job_id", "bad id"),
                           ("status", "failed"), ("status", "in_progress"), ("type", "image"),
                           ("model", "old"), ("error", "failure"), ("prompt", "different")):
            self.reject(completion, "higgsfield", dict(jobs=[dict(WAIT, **{key: value})]))
        row = dict(HIGGS, status="completed", results=dict(rawUrl=REFERENCE))
        self.reject(completion, "higgsfield", dict(jobs=[]), dict(jobs=[WAIT, WAIT]),
                    dict(jobs=[WAIT], results=[row]), dict(jobs=[WAIT], aborted=True),
                    dict(results=[row], prompt="different"), dict(results=[row, row]),
                    dict(results=[dict(row, results=dict(rawUrl=REFERENCE, url=REFERENCE))]))

    def test_rest_conflicts_and_nonterminal_statuses(self):
        for provider, job, model, _, status, field in REST:
            ack = dict(id=job, status="queued")
            result = dict(id=job, status=status, **{field: dict(url=REFERENCE)})
            self.assertEqual(completion(provider, result)[0], job)
            self.reject(acknowledgment, provider, dict(ack, **{field: dict(url=REFERENCE)}))
            self.reject(completion, provider, dict(result, result_url=REFERENCE),
                        dict(result, **{field: {"url": REFERENCE, "id": job}}))
            for fn, reply in ((acknowledgment, ack), (completion, result)):
                for key, value in (("id", job + "/other"), ("task_id", job + "a"), ("model", "old"),
                                   ("object", "other"), ("prompt", draft_pilot.PROMPT + " "),
                                   ("request", dict(model=model, prompt="different")),
                                   ("status", "running"), ("status", "failed"), ("status", ["completed"]),
                                   ("error", {"message": REFERENCE}), ("auto_retry", True)):
                    self.reject(fn, provider, dict(reply, **{key: value}))

    def test_output_must_be_one_https_reference(self):
        for url in (None, [], [REFERENCE], "", "file:///media", "https://user@media.invalid/a",
                    "https://media.invalid:99999/a", "https://.invalid/a", "https://media.invalid/%z",
                    "https://media.invalid/?q=1", REFERENCE + "#fragment", REFERENCE + "\x00",
                    REFERENCE + "\ud800", REFERENCE + "\n", REFERENCE + "x" * 8200):
            self.reject(completion, "higgsfield", dict(jobs=[dict(WAIT, result_url=url)]))
            self.reject(completion, "brioi", dict(id="task_a", status="completed", result_url=url))
            self.reject(completion, "loopling", dict(id="vgen_b", status="succeeded", video=dict(url=url)))
