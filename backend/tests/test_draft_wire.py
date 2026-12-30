"""İki metin rotasında tüm istekler ve yanıtlar sentetiktir."""
from unittest import TestCase
from unittest.mock import patch

from backend.draft_wire import decode, encode


PROMPT = " Kırmızı bir küp beyaz zeminde dönüyor.\nKamera sabit. "
LINK = "https://example.invalid/fixture.mp4?demo=discard"
JOBS = {"brioi": "task_fixture_a", "loopling": "vgen_fixture_b"}


class DraftWireTests(TestCase):
    def test_exact_json_bodies_without_headers_or_reference_fields(self):
        for provider, path, model in (
            ("brioi", "/v1/videos", "happywan"),
            ("loopling", "/v1/video/generations", "kling-4.5"),
        ):
            expected = dict(transport="rest", operation="POST " + path,
                            payload=dict(model=model, prompt=PROMPT, resolution="480p",
                                         aspect_ratio="16:9", duration=5))
            draft = encode(provider, PROMPT, 5)
            self.assertEqual(draft, expected)
            draft["payload"].clear()
            self.assertEqual(encode(provider, PROMPT, 5), expected)

    def test_unknown_providers_do_not_fall_back(self):
        for provider in (None, [], "", "Brioi", "loopling ", "higgsfield"):
            with self.assertRaises(ValueError):
                encode(provider, PROMPT, 5)
            with self.assertRaises(ValueError):
                decode(provider, {})

    def test_prompt_limits_and_fixed_integer_duration(self):
        for provider, limit in (("brioi", 20_000), ("loopling", 22_000)):
            longest = "ğ" * limit
            self.assertEqual(encode(provider, longest, 5)["payload"]["prompt"], longest)
            for prompt in (None, {}, "", " \t\n", "test\0", "\ud800", longest + "x"):
                with self.assertRaisesRegex(ValueError, "^Pilot metni geçersiz[.]$"):
                    encode(provider, prompt, 5)
            for seconds in (True, 5.0, "5", None, -1, 4, 6):
                with self.assertRaises(ValueError):
                    encode(provider, PROMPT, seconds)

    def test_progress_and_terminal_events_only_emit_allowlisted_fields(self):
        for provider, model, kind, events in (
            ("brioi", "happywan", "video",
             dict(queued="sent", in_progress="running", completed="completed", failed="failed")),
            ("loopling", "kling-4.5", "video.generation",
             dict(queued="sent", running="running", succeeded="completed", failed="failed", cancelled="failed")),
        ):
            job = JOBS[provider]
            for status, event in events.items():
                with self.subTest(provider=provider, status=status):
                    reply = dict(id=job, task_id=job, model=model, object=kind, status=status,
                                 request=dict(prompt=PROMPT), usd_payg_reserved=42, auto_retry=True)
                    if event == "completed":
                        reply["metadata" if provider == "brioi" else "video"] = dict(url=LINK)
                    elif event == "failed":
                        reply["error"] = dict(message=LINK)
                    self.assertEqual(decode(provider, reply),
                                     dict(provider_job=job, status=event, ambiguous=False, auto_retry=False))

    def test_untrusted_or_conflicting_identities_and_lost_responses(self):
        for provider, job in JOBS.items():
            other = JOBS["loopling" if provider == "brioi" else "brioi"]
            no_identity = dict(provider_job=None, status="uncertain", ambiguous=True, auto_retry=False)
            for bad in (None, [], 5, "", " ", other, job[:5], job + " ", job + "\n",
                        job + "?demo=discard", job + "/x", job + "a" * 128, LINK):
                self.assertEqual(decode(provider, dict(id=bad, status="queued")), no_identity)
            for reply in (None, [], {}, dict(task_id=job, status="queued"),
                          dict(error=dict(code="idempotency_conflict", message=LINK)),
                          dict(id=job, task_id=job + "b", status="queued"),
                          dict(id=job, model="other", status="queued"),
                          dict(id=job, object="image", status="queued")):
                self.assertEqual(decode(provider, reply), no_identity)

    def test_unknown_or_contradictory_status_keeps_only_valid_job_for_reconciliation(self):
        for provider, job in JOBS.items():
            unknown = dict(provider_job=job, status="uncertain", ambiguous=True, auto_retry=False)
            wrong = "in_progress" if provider == "loopling" else "running"
            for fields in ({}, dict(status=[]), dict(status=wrong), dict(status="unknown"),
                           dict(status="queued", error=dict(message=LINK))):
                self.assertEqual(decode(provider, dict(id=job, **fields)), unknown)

    def test_completion_requires_provider_specific_result_link(self):
        for provider, status, key in (("brioi", "completed", "metadata"), ("loopling", "succeeded", "video")):
            job = JOBS[provider]
            reply = dict(id=job, status=status)
            unknown = dict(provider_job=job, status="uncertain", ambiguous=True, auto_retry=False)
            for malformed in (None, [], "", "file:///fixture", "https://", "https://bad link"):
                self.assertEqual(decode(provider, {**reply, key: dict(url=malformed)}), unknown)
            fallback = decode(provider, dict(reply, result_url=LINK))
            if provider == "loopling":
                self.assertEqual(fallback, unknown)
            else:
                self.assertEqual(fallback, dict(provider_job=job, status="completed",
                                                ambiguous=False, auto_retry=False))

    def test_no_transport_or_configuration_reads(self):
        for target in ("socket.socket", "os.getenv", "builtins.open", "io.open"):
            self.enterContext(patch(target, side_effect=AssertionError(target)))
        for provider, job in JOBS.items():
            encode(provider, PROMPT, 5)
            self.assertEqual(decode(provider, dict(id=job, status="queued"))["status"], "sent")
