"""Offline, synthetic Loopling clip responses. No provider or account access."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from araclar.loopling_result import job_id, parse


class ClipResultTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("external access")))
        self.clip = "clip_123-A"
        self.prompt = "A red square rises."
        self.url = "https://media.loopling.ai/temporary/video.mp4?sig=fixture"
        self.now = datetime.now(timezone.utc)
        self.end = (self.now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        self.ceiling = Decimal("0.20")
        self.pending = dict(id=self.clip, status="queued", held_cents=20)
        self.done = dict(id=self.clip, status="succeeded", charged_cents=20, video_url=self.url,
                         video_expires_at=self.end, duration_s=5)
        self.failed = dict(id=self.clip, status="failed", error="private diagnostic", charged_cents=0)

    def check(self, row):
        return parse(row, self.clip, self.ceiling, self.prompt)

    def reject(self, row, *cases):
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError) as caught:
                self.check(dict(row, **change))
            self.assertNotIn("private", str(caught.exception))
            self.assertNotIn("sig=", str(caught.exception))

    def test_clip_id_is_bounded_and_independent_of_rest(self):
        for value in (self.clip, "9", "x" * 64):
            self.assertEqual(job_id(value), value)
        for value in (None, 0, True, "", ".", "x/1", "x\n", "x?key", " foo", "ç", "x" * 65):
            with self.subTest(value=value), self.assertRaises(ValueError):
                job_id(value)

    def test_one_ack_and_polled_state_have_no_terminal_charge(self):
        ack = parse(self.pending, None, self.ceiling, self.prompt)
        self.assertEqual(ack, (self.clip, "sent", None, None))
        self.assertEqual(self.check(dict(self.pending, status="running", charged_cents=0)),
                         (self.clip, "running", None, None))

    def test_final_billing_and_video_are_bound_to_one_job(self):
        self.assertEqual(self.check(self.done), (self.clip, "completed", self.url, self.ceiling))
        self.assertEqual(self.check(dict(self.done, duration_s=5.0, charged_cents=19, held_cents=0))[-1],
                         Decimal("0.19"))
        self.assertEqual(self.check(self.failed), (self.clip, "failed", None, Decimal("0")))
        self.reject(self.done, dict(id="other"), dict(job_id="other"), dict(task_id="other"),
                    dict(status=[]), dict(status="cancelled"), dict(status="completed"), dict(status=None))

    def test_holds_are_not_settlements(self):
        self.reject(self.pending, dict(held_cents=True), dict(held_cents=20.0), dict(held_cents=0),
                    dict(held_cents=19), dict(held_cents=21), dict(charged_cents=1), dict(charged_cents=False),
                    dict(video_url=self.url), dict(video_expires_at=self.end))
        self.reject(self.done, dict(charged_cents=21), dict(charged_cents=20.0), dict(charged_cents=True),
                    dict(charged_cents=-1), dict(held_cents=1), dict(held_cents=False))
        self.reject(self.failed, dict(charged_cents=1), dict(held_cents=1), dict(video_url=self.url))
        for row, key in ((self.failed, "charged_cents"), (self.done, "charged_cents"), (self.pending, "held_cents")):
            with self.assertRaises(ValueError):
                self.check({k: v for k, v in row.items() if k != key})

    def test_echoed_settings_must_not_drift(self):
        request = dict(prompt=self.prompt, model="kling-4.5", duration=5, resolution="480p",
                       aspect_ratio="16:9", generate_audio=True)
        self.assertEqual(self.check(dict(self.done, request=request)), self.check(self.done))
        for key, value in (("prompt", "wrong"), ("model", "other"), ("duration", 6), ("resolution", "720p"),
                           ("duration_s", 4), ("duration_s", Decimal("sNaN")), ("provider", "other"),
                           ("aspect_ratio", "1:1"), ("generate_audio", 1), ("audio", False),
                           ("first_frame_url", "private"), ("reference_image_urls", ["private"]),
                           ("count", True), ("price_cents", 21), ("price", "$0.21")):
            drift = {key: value}
            self.reject(self.done, drift, dict(priced_as=drift), dict(params=drift),
                        dict(request=dict(request, **drift)))
        self.reject(self.done, dict(request={}), dict(params=[]), dict(priced_as=None))

    def test_expired_or_ambiguous_media_is_not_accepted(self):
        self.reject(self.done, dict(duration_s=6), dict(duration_s="5"), dict(video_url="https://example.invalid/"),
                    dict(video_url="https://media.loopling.ai/no-signature.mp4"), dict(video_url=None),
                    dict(image_url=self.url), dict(result_url=self.url), dict(video={"url": self.url}),
                    dict(video_expires_at=self.now.isoformat()), dict(video_expires_at=None),
                    dict(video_expires_at="2099-06-03T04:12:01"), dict(video_expires_at="private"),
                    dict(error="private"), dict(isError=True), dict(result_expired=True), dict(success=False))

    def test_invalid_cap_or_unknown_response_never_returns_evidence(self):
        for value in (0.20, "0.20", Decimal("-1"), Decimal("NaN"), Decimal("0.201"), Decimal("Infinity")):
            with self.assertRaises(ValueError):
                parse(self.done, self.clip, value, self.prompt)
        for value in (None, [], {}, True, dict(error="private")):
            with self.assertRaises(ValueError):
                self.check(value)
