"""Director packet acceptance with temporary local fixtures. No accounts or network."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import pilot_brief, pilot_decision
from backend import draft_pilot, pilot_quotes, pilot_snapshot, provider_access as access
from backend.tests.test_pilot_record import sample
from backend.tests.test_pilot_snapshot import write
from backend.tests.test_provider_view import access_fixture


class DecisionTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(root), PICTAL_PROVIDER_PROJECTION="0",
                                     PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch("backend.db.connect", side_effect=AssertionError("database")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        now = self.now = access._now()
        self.clock = self.enterContext(patch.object(access, "_now", return_value=now))
        folder = self.folder = root / "pilot" / "record-prep"
        folder.mkdir(parents=True)
        original, receipt, _, _, _, _, before, after = sample(2)
        original["t"]["checks"] = pilot_snapshot.pattern_fixture()["checks"]
        receipt.pop("items")
        receipt.update(verdict="GEÇER", stage="AWAITING_HUMAN_REVIEW", source="Pictal-M1-pilot-v2.json",
                       total=0, next_offset=None, duplicate=False)
        receipt["counts"].update(proposed=70, unresolved=0, missing_rules=0, issues=0, risks=0, inputs=0, plans=0)
        write(folder / "receipt-v2.json", receipt)
        write(folder / "pilot-v2.json", original)
        write(folder / "mapped-v2.json", pilot_snapshot._mapping())
        write(folder.parent / "studio-pilot.json", pilot_snapshot.export())
        inbox = dict(allowed=False, status="INBOX", next_works=None, works=[deepcopy(receipt)])
        self.data = dict(checked_at=(now-timedelta(seconds=10)).isoformat(), before=before, after=after,
                         review=dict(receipt, items=[]), inbox=inbox, second_inbox=deepcopy(inbox), draft=original)
        rates = access_fixture()
        for row in rates["items"][1:]:
            row.update(reason="account_rate", price_scope="account_rate")
        rates["cap_blocked"] = ["brioi", "loopling"]
        access._file().parent.mkdir()
        write(access._file(), rates)
        h, b, _ = draft_pilot.build_pilot()["variants"]
        quotes = dict(pilot_quotes.scope(rates),
                      higgsfield=dict(request_sha256=h["request_sha256"], model=h["model_id"],
                                      quote_ref_present=True, cost=dict(credits=0, credits_exact=0),
                                      changes=[], error=False),
                      brioi=dict(request_sha256=b["request_sha256"], model=b["model_id"],
                                 billing="per_second", tier="480p", seconds=5, count=1,
                                 reference_count=0, unitUsd="0.02468", estimatedUsd="0.1234"))
        write(pilot_quotes._file(), quotes)

    def run_cli(self, body, code):
        result = StringIO()
        with redirect_stdout(result):
            self.assertEqual(pilot_decision.main(BytesIO(body), []), code)
        self.assertNotIn("private", result.getvalue())
        return json.loads(result.getvalue())

    def test_complete_packet_is_local_non_authorizing_and_repeatable(self):
        self.data["review"]["message"] = "private"
        self.data["review"]["link"] = "https://example.invalid/unsafe"
        raw = draft_pilot.request_bytes(self.data) + b"\n"
        result = self.run_cli(raw, 0)
        self.assertEqual(result, self.run_cli(raw, 0))
        self.assertFalse(result["allowed"])
        self.assertTrue(result["requires_director"])
        self.assertEqual(result["max_live_spend_usd"], "0")
        self.assertEqual(result["submissions"], 0)
        path = self.folder.parent / "approval" / (result["brief_sha256"] + ".html")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        page = path.read_text()
        self.assertNotIn("example.invalid", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("<form", page)
        self.assertEqual(page.count("<article>"), 3)
        self.assertIn("70 proposals", page)
        self.assertEqual(page.count("Insufficient"), 2)
        self.assertIn("$0.6912", page)
        self.assertIn("$0.70", page)
        self.assertIn("Production on hold", page)
        self.assertIn("#pilot-rehearsal", page)
        self.assertIn("#work=demo-D01-S04", page)
        path.write_text("existing")
        self.run_cli(raw, 2)
        self.assertEqual(path.read_text(), "existing")

    def test_no_commitment_or_changed_review_can_masquerade_as_pending(self):
        for key, fields in (("after", dict(allowed=True)), ("before", dict(epoch="new")),
                            ("review", dict(items=["private"])), ("review", dict(total=False)),
                            ("review", dict(next_offset=8)), ("review", dict(attempt=1)),
                            ("review", dict(stage="APPROVED")), ("second_inbox", dict(next_works=2)),
                            ("draft", dict(confirm=True))):
            case = deepcopy(self.data)
            case[key].update(fields)
            with self.subTest(key=key, fields=fields), self.assertRaises(ValueError):
                pilot_decision.build(case)

    def test_changed_counts_proposal_or_receipt_hold_the_brief(self):
        case = deepcopy(self.data)
        case["second_inbox"]["works"][0]["counts"]["unresolved"] = 1
        with self.assertRaises(ValueError):
            pilot_decision.build(case)
        case = deepcopy(self.data)
        next(iter(case["draft"]["t"]["checks"].values()))["ok"] = True
        with self.assertRaises(ValueError):
            pilot_decision.build(case)
        (self.folder / "receipt-v2.json").chmod(0o644)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)

    def test_first_observation_sets_expiry(self):
        result = pilot_decision.build(self.data)
        self.assertEqual(result["expires_at"], (self.now+timedelta(seconds=890)).isoformat())
        self.clock.return_value = self.now + timedelta(seconds=890)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)
        self.clock.return_value = self.now
        for delta in (1, -900):
            changed = dict(self.data, checked_at=(self.now+timedelta(seconds=delta)).isoformat())
            with self.assertRaises(ValueError):
                pilot_decision.build(changed)

    def test_missing_quote_or_changed_access_cannot_use_old_price(self):
        saved = access.report()
        del saved["cap_blocked"]
        write(access._file(), saved)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)
        pilot_quotes._file().unlink()
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)

    def test_unsafe_or_oversize_input_produces_no_brief(self):
        for raw in (b'{}', b'{"review":0,"review":1}\n', b"x"*131072+b"\n", b'{}\n'):
            self.assertFalse(self.run_cli(raw, 2)["allowed"])
        self.assertFalse((self.folder.parent / "approval").exists())

    def bridge(self):
        rows = deepcopy(self.data)
        review = rows["review"]
        draft = json.dumps(rows["draft"], ensure_ascii=False)
        first, second = draft[:157], draft[157:]
        return [rows["before"], rows["inbox"], review,
                dict(review, chunk=first, next_offset=len(first)),
                dict(review, chunk=second, next_offset=None), rows["second_inbox"], rows["after"]]

    def stream(self, rows, code=0):
        body = b"".join(draft_pilot.request_bytes(row)+b"\n" for row in rows)
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(pilot_decision.main(BytesIO(body), ["--stdio"]), code)
        self.assertNotIn("private", out.getvalue())
        return [json.loads(s) for s in out.getvalue().splitlines()]

    def test_bridge_requests_only_read_operations_for_one_work(self):
        self.data["checked_at"] = self.now.isoformat()
        result = self.stream(self.bridge())
        self.assertEqual(result[-1]["brief_sha256"], pilot_decision.build(self.data)["brief_sha256"])
        self.assertEqual([r["tool"] for r in result[:-1]], ["film_agency_" + op for op in
                         ("status", "inbox", "review", "review", "review", "inbox", "status")])
        for r in result[:-1]:
            self.assertEqual(r["arguments"]["work"], "demo-D01-S04")
        self.assertEqual([r["arguments"].get("offset") for r in result[3:5]], [0, 157])
        self.assertEqual([r["arguments"]["view"] for r in result[2:5]], ["issues","draft","draft"])

    def test_bridge_stops_on_wrong_page_or_changed_review(self):
        for i, change in ((0, dict(reason="different")), (1, dict(next_works=2)),
                          (2, dict(items=["private"])), (3, dict(next_offset=158)),
                          (3, dict(next_offset=True)), (4, dict(attempt=3)),
                          (4, dict(chunk="")), (5, dict(release="different")), (6, dict(allowed=True))):
            rows = self.bridge()
            rows[i].update(change)
            with self.subTest(i=i, change=change):
                result = self.stream(rows, 2)
                self.assertEqual(len(result), i+2)
                self.assertFalse(result[-1]["allowed"])
                self.assertNotIn("brief_sha256", result[-1])

    def test_duplicate_draft_fields_and_invalid_transport_rejected(self):
        rows = self.bridge()
        rows[4]["chunk"] = rows[4]["chunk"][:-1] + ', "confirm":null}'
        self.stream(rows, 2)
        self.stream([dict(isError=True, text="private")], 2)
        self.stream(self.bridge()[:4], 2)

    def test_local_text_is_escaped(self):
        value = pilot_decision.build(self.data)
        value["review"]["decisions"][0]["answer"] = "<script>alert(1)</script>"
        self.assertIn("&lt;script&gt;", pilot_brief.render(value))
        self.assertNotIn("<script>", pilot_brief.render(value))
