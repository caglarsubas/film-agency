from types import SimpleNamespace
from unittest import TestCase

from backend.after_cut import HEIGHT, PIXELS, WIDTH, observe, topics_for


def signals(frames, markers=(0,)):
    edit = SimpleNamespace(frames=len(frames), fps=24, markers=[SimpleNamespace(frame=i) for i in markers])
    return [(i.kind, i.frame, i.through) for i in observe(frames, edit)]


class MeasurementTests(TestCase):
    def test_flash_and_short_spacing_are_review_cues(self):
        a, b = bytes([60])*PIXELS, bytes([180])*PIXELS
        events = signals([a]*3 + [b] + [a]*4 + [b]*6 + [a]*2, markers=(0, 8))
        self.assertIn(("flash", 3, 3), events)
        self.assertIn(("short_interval", 8, 13), events)
        self.assertNotIn(("internal_change", 8, 8), events)
        self.assertIn(("internal_change", 14, 14), events)

    def test_dark_margins_need_sustained_visible_content(self):
        picture = bytes([96])*PIXELS
        bars = (bytes(3) + bytes([96])*(WIDTH-6) + bytes(3))*HEIGHT
        self.assertIn(("framing", 12, 12), signals([bars]*12+[picture]*10))
        self.assertFalse(any(k=="framing" for k, *_ in signals([bars]*9+[picture]*14)))
        self.assertFalse(any(k=="framing" for k, *_ in signals([bytes(PIXELS)]*16+[picture]*10)))
        self.assertEqual(signals([picture]*12), [("hold",0,11)])

    def test_route_review_without_guessing_grade(self):
        self.assertEqual(topics_for(["Check facial identity and lip sync.", "El ve nesne konumu", "Müzik"]),
                         ["blocking", "identity", "props", "speech", "sound"])
        self.assertEqual(topics_for([]), [])

    def test_partial_decodes_never_pass(self):
        edit = SimpleNamespace(frames=1, fps=24, markers=[])
        for frames in [[], [b""], [bytes(PIXELS)]*2]:
            with self.assertRaises(ValueError):
                observe(frames, edit)
