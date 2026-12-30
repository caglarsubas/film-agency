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


class CalibratedReviewTests(TestCase):
    def test_low_contrast_and_fast_motion(self):
        from backend.cut_review import picture
        still = lambda value: bytes([value])*PIXELS
        a,b = still(50),still(67)
        edit = SimpleNamespace(frames=24)
        self.assertEqual([(c.frame,c.kind) for c in picture([a]*12+[b]*12,edit)], [(12,"change")])
        # Repeated high movement is not an isolated edit.
        pan = [still(20+33*abs(i%10-5)) for i in range(24)]
        self.assertFalse(any(c.kind=="change" for c in picture(pan, edit)))
        wipe = [a]*12+[still(25)]+[b]*11
        self.assertIn((12,"one_frame"), [(c.frame,c.kind) for c in picture(wipe, edit)])
        with self.assertRaises(ValueError):
            picture(wipe[:-1],edit)

    def test_distinguish_dark_effects_and_mattes(self):
        from backend.cut_review import picture
        full = bytes([97])*PIXELS
        def matte(n):
            return (bytes(n)+bytes([97])*(WIDTH-2*n)+bytes(n))*HEIGHT
        def borders(n):
            rows = picture([full]*12+[matte(n)]*12, SimpleNamespace(frames=24))
            return [c.frame for c in rows if c.kind=="border"]
        self.assertEqual(borders(3),[12])
        self.assertEqual(borders(15),[])

    def test_caption_voice_and_missing_tracks(self):
        from backend.review_scan import evaluate
        edit = SimpleNamespace(frames=72,fps=24)
        def check(**context):
            return evaluate(edit, "a"*64, [], context, None)
        self.assertIsNone(check().captions)
        text = "private "*6
        caps = [dict(start=1,end=2,text=text)]
        voice = [dict(cue=1,start=24,end=48,first_active=23,end_active_exclusive=40)]
        report = check(captions=caps,voice=voice)
        self.assertEqual([c.kind for c in report.cues], ["voice_lead","caption_speed","caption_width"])
        self.assertNotIn(text, report.model_dump_json())
        with self.assertRaises(ValueError):
            check(captions=caps,voice=[dict(voice[0],start=25)])
        extra = check(captions=caps+[dict(start=1.9,end=3.1,text="OK")])
        self.assertEqual([c.kind for c in extra.cues][-2:],["caption_overlap","caption_overrun"])

    def test_span_coverage_and_framed_audio(self):
        from backend.cut_review import plate_sizes,audio_step
        edit=SimpleNamespace(height=720,frames=20,fps=24)
        parts = [dict(frame=0,end_exclusive=9,height=480),dict(frame=9,end_exclusive=20,height=None)]
        n,cues=plate_sizes(parts,edit)
        self.assertEqual((n, cues[0].through, cues[0].value), (9,8,480))
        with self.assertRaises(ValueError):
            plate_sizes(parts*2,edit)
        self.assertEqual(audio_step([-20]*10+[-30]*10,edit,10).value,-10)
        self.assertEqual(audio_step([-20]*20,edit,10).kind,"audio_unclear")
        with self.assertRaises(ValueError):
            audio_step([-20]*10,edit,10)

    def test_rehearsal_trim_is_not_a_failed_line(self):
        from backend.cut_review import rehearsal
        edit=SimpleNamespace(frames=100,fps=24)
        take=SimpleNamespace(group="take", id="r1", frames=60, fps=24)
        def check(a,b,action=None):
            return [(c.kind,c.value) for c in rehearsal(edit,take,"b"*64,frame=4,guide_frames=30,
                                                      speech_in=a,speech_out=b,action_out=action)]
        self.assertEqual(check(15,37),[("speech_trim",7)])
        self.assertEqual(check(2,34),[("speech_span",2)])
        self.assertEqual(check(0,30,52),[("action_trim",22)])
        self.assertEqual(check(None,None),[])
        with self.assertRaises(ValueError):
            check(0,61)
        take.fps=25
        with self.assertRaises(ValueError):
            check(2,34)

    def test_reference_measurements_use_explicit_stems_and_anchors(self):
        from backend.review_scan import evaluate
        edit = SimpleNamespace(frames=60, fps=20, height=100)
        context = dict(captions=[dict(start=n,end=n+1,text="Hold") for n in range(3)],
                       voice=[dict(cue=n+1,start=n*20,end=n*20+20,first_active=n*20,
                                   end_active_exclusive=n*20+19,margin_db=2 if n==1 else 6)
                              for n in range(3)],
                       lower_edges=[88]*20+[92]*20+[88]*20,
                       ramps=[dict(action_start=10,action_settled=14,ramp_seconds=.9)])
        result = evaluate(edit,"f"*64,[],context,None)
        self.assertEqual([(r.frame,r.kind,r.value) for r in result.cues],
                         [(10,"late_ramp",4), (20,"caption_inset",4), (20,"voice_margin",2)])
        with self.assertRaises(ValueError):
            evaluate(edit,"f"*64,[],dict(context, lower_edges=[]),None)
        with self.assertRaises(ValueError):
            evaluate(edit,"f"*64,[],dict(context, lower_edges=[-1]*60),None)
