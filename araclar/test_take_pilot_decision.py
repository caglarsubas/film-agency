"""Director packet acceptance with temporary local fixtures. No accounts or network."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from araclar import brioi_policy, brioi_pricing, loopling_mcp, pilot_amendment, pilot_approval, pilot_brief, pilot_decision, pilot_quota
from backend import db, draft_pilot, pilot_quotes, pilot_snapshot, provider_access as access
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

    def stream(self, rows, code=0, *, review_only=False):
        body = b"".join(draft_pilot.request_bytes(row)+b"\n" for row in rows)
        out = StringIO()
        with redirect_stdout(out):
            args = ["--stdio", "--review-only"] if review_only else ["--stdio"]
            self.assertEqual(pilot_decision.main(BytesIO(body), args), code)
        self.assertNotIn("private", out.getvalue())
        return [json.loads(s) for s in out.getvalue().splitlines()]

    def test_expired_prices_never_appear_in_policy_review(self):
        self.mcp_offer()
        self.clock.return_value += timedelta(minutes=45)
        self.data["checked_at"] = self.clock.return_value.isoformat()
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)
        with patch.object(access, "report", side_effect=AssertionError("no pricing in policy review")):
            reply = self.stream(self.bridge(), review_only=True)[-1]
            packet = pilot_decision.build(self.data, review_only=True)
        self.assertEqual(reply["brief_sha256"], packet["brief_sha256"])
        self.assertEqual(packet["pricing"], "recheck_required")
        self.assertFalse(packet["live_rate_approved"] or reply["allowed"])
        self.assertEqual((reply["max_live_spend_usd"], reply["submissions"]), ("0", 0))
        html = pilot_brief.render(packet)
        self.assertIn("Approved limits · $0.70 combined", html)
        self.assertIn("Decision pending · Brioi", html)
        for claim in ("$0.1234", "$0.5678", "$0.20", "Indicative total", "Verified in console"):
            self.assertNotIn(claim, html)
        self.assertNotIn("loopling_mcp", packet)

    def test_policy_review_still_requires_creative_approval_and_current_panel(self):
        self.stream(self.bridge(), 2, review_only=True)
        self.approve()
        for part, change in ((0, dict(reason="replaced")), (2, dict(total=1)), (-1, dict(allowed=True))):
            rows = self.bridge()
            rows[part].update(change)
            self.assertNotIn("brief_sha256", self.stream(rows, 2, review_only=True)[-1])
        self.clock.return_value += timedelta(minutes=20)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data, review_only=True)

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

    def approve(self):
        packet = pilot_decision.build(self.data)
        pilot_decision.publish(packet)
        folder = self.folder.parent / "approval"
        self.original = folder / (packet["brief_sha256"] + ".html")
        pilot_id = packet["preparation"]["pilot_id"]
        self.receipt = folder / (pilot_id + ".creative.json")
        self.limits = folder / (pilot_id + ".limits.json")
        caps = dict(brioi="0.13", loopling="0.57")
        self.observation = dict(pilot_id=pilot_id, observed_at=self.now.isoformat(), **caps)
        self.director = dict(version=1, source="director_message", recorded_at=self.now.isoformat(),
                             pilot_id=pilot_id, brief_sha256=packet["brief_sha256"],
                             html_sha256=sha256(self.original.read_bytes()).hexdigest(),
                             review_sha256=sha256(draft_pilot.request_bytes(packet["review"])).hexdigest(),
                             creative_approved=True, approved_caps_usd=caps, allowed=False, max_live_spend_usd="0")
        write(self.receipt, self.director)

    def refresh(self, *, price="0.5678"):
        current = access.report()
        quotes = pilot_quotes.matched(current)
        current.pop("cap_blocked", None)
        current["items"][2]["price_usd"] = price
        current["checked_at"] = self.clock.return_value.isoformat()
        write(access._file(), current)
        write(pilot_quotes._file(), dict(quotes, **pilot_quotes.scope(current)))

    def observe_limits(self, **changes):
        data = dict(self.observation, **changes)
        pilot_approval.record_limits(BytesIO(draft_pilot.request_bytes(data)+b"\n"))

    def test_approved_brief_does_not_confirm_accounts_or_permission(self):
        self.approve()
        packet = pilot_decision.build(self.data)
        self.assertFalse(packet["director"]["console_match"])
        page = pilot_brief.render(packet)
        self.assertIn("Creative brief approved", page)
        self.assertEqual(page.count("Insufficient"), 2)
        self.assertNotIn("Verified in console", page)
        self.assertIn("Production on hold", page)
        with self.assertRaises(ValueError):
            self.observe_limits()
        self.assertFalse(self.limits.exists())

    def test_rechecked_caps_do_not_authorize_submission_or_expose_balances(self):
        self.approve()
        self.refresh()
        self.assertFalse(pilot_decision.build(self.data)["director"]["console_match"])
        self.observe_limits()
        self.assertEqual(self.limits.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("0.57", self.limits.read_text())
        packet = pilot_decision.build(self.data)
        self.assertTrue(packet["director"]["console_match"])
        self.assertNotEqual(packet["brief_sha256"], self.director["brief_sha256"])
        page = pilot_brief.render(packet)
        self.assertEqual(page.count("Verified in console"), 2)
        self.assertIn("$0.13 approved", page)
        self.assertIn("no binding transaction quotes", page)
        self.assertIn("Pre-production Review still awaits", page)
        self.assertEqual(packet["release"], "no_release")
        self.assertFalse(packet["allowed"])
        self.assertTrue(packet["requires_director"])
        self.assertEqual((packet["submissions"], packet["max_live_spend_usd"]), (0, "0"))
        pilot_decision.publish(packet)
        self.assertIn("Creative review pending", self.original.read_text())

    def test_no_larger_limit_other_time_or_unrelated_account_fields(self):
        self.approve()
        self.refresh()
        for change in (dict(brioi="0.14"), dict(loopling="0.56"), dict(brioi=True), dict(pilot_id="changed"),
                       dict(observed_at=(self.now-timedelta(seconds=1)).isoformat()), dict(raw="private")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.observe_limits(**change)
        self.assertFalse(self.limits.exists())

    def test_repriced_or_refreshed_accounts_need_new_console_evidence(self):
        self.approve()
        self.refresh()
        self.observe_limits()
        self.refresh(price="0.5679")
        self.assertFalse(pilot_decision.build(self.data)["director"]["console_match"])
        self.refresh(price="0.58")
        page = pilot_brief.render(pilot_decision.build(self.data))
        self.assertEqual(page.count("Exceeds approved cap"), 1)
        self.assertNotIn("Verified in console", page)
        with self.assertRaises(ValueError):
            self.observe_limits()
        self.clock.return_value += timedelta(seconds=3)
        self.refresh()
        self.assertFalse(pilot_decision.build(self.data)["director"]["console_match"])
        self.observe_limits(observed_at=self.clock.return_value.isoformat())
        self.assertTrue(pilot_decision.build(self.data)["director"]["console_match"])

    def test_invalid_or_changed_receipt_does_not_render(self):
        self.approve()
        for change in (dict(version=True), dict(creative_approved=1), dict(allowed=0), dict(max_live_spend_usd="1"),
                       dict(recorded_at=(self.now+timedelta(seconds=1)).isoformat()), dict(approved=True),
                       dict(review_sha256="a"*64), dict(pilot_id="b"*64), dict(brief_sha256="../private"),
                       dict(approved_caps_usd=dict(brioi="0.14", loopling="0.57"))):
            write(self.receipt, dict(self.director, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                pilot_decision.build(self.data)
        write(self.receipt, self.director)
        self.original.write_text(self.original.read_text()+"changed")
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)

    def test_untrusted_console_claim_never_overrides_pending(self):
        self.approve()
        self.refresh()
        self.observe_limits()
        saved = pilot_snapshot._read(self.limits)
        for item in (dict(saved, allowed=True), dict(saved, matches_approved=dict(brioi=1, loopling=True)),
                     dict(saved, decision_sha256="d"*64), dict(saved, source="private")):
            write(self.limits, item)
            self.assertFalse(pilot_decision.build(self.data)["director"]["console_match"])
        write(self.limits, saved)
        self.limits.chmod(0o644)
        self.assertFalse(pilot_decision.build(self.data)["director"]["console_match"])
        self.receipt.chmod(0o644)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)

    def test_conflicting_or_incomplete_readback_retires_previous_match(self):
        self.approve()
        self.refresh()
        for change in (dict(loopling="0.56"), dict(brioi="0.14"), dict(brioi=None)):
            self.observe_limits()
            self.assertTrue(pilot_decision.build(self.data)["director"]["console_match"])
            with self.assertRaises(ValueError):
                self.observe_limits(**change)
            packet = pilot_decision.build(self.data)
            self.assertFalse(packet["director"]["console_match"])
            self.assertNotIn("Verified in console", pilot_brief.render(packet))

    def mcp_offer(self):
        self.approve()
        self.refresh()
        self.observe_limits()
        row = loopling_mcp._summary(draft_pilot.build_pilot(), 20, self.now, self.now + timedelta(minutes=4))
        data = dict(scope=pilot_quotes.scope(access.report()), offer=row)
        write(loopling_mcp._file(), data)
        return data

    def budget(self, **changes):
        data = dict(pilot_id=self.observation["pilot_id"], observed_at=self.now.isoformat(),
                    base_usd_per_second="0.04936", group_multiplier="0.5",
                    groups=["HappyWan | Budget"], strategy="custom", quota_usd="0.13", remaining_usd="0.13",
                    support_confirmed_pre_execution_limit=True, price_locked=False)
        brioi_pricing.record(BytesIO(draft_pilot.request_bytes(dict(data, **changes))+b"\n"))

    def policy(self):
        pilot = draft_pilot.build_pilot()
        row = brioi_policy._expected(pilot, pilot_snapshot.report(), self.now.isoformat())
        raw = draft_pilot.request_bytes(row) + b"\n"
        brioi_policy.record(BytesIO(raw))
        brioi_policy.record(BytesIO(raw))
        path = brioi_policy._file(pilot)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        return row, path

    def test_approved_variable_price_is_bound_to_one_take_and_never_a_grant(self):
        from decimal import Decimal
        from backend import submission_queue as ledger

        data = self.mcp_offer()
        data["offer"].update(billing_key="pilot")
        write(loopling_mcp._file(dedicated=True), data)
        self.budget()
        before = pilot_decision.build(self.data)
        decision, _ = self.policy()
        packet = pilot_decision.build(self.data)
        self.assertNotEqual(before["brief_sha256"], packet["brief_sha256"])
        self.assertTrue(packet["live_rate_approved"])
        self.assertEqual(packet["brioi_policy"]["count"], 1)
        self.assertEqual(packet["brioi_policy"]["take"], "T02")
        self.assertFalse(packet["allowed"] or decision["allowed"])
        self.assertEqual(packet["max_live_spend_usd"], "0")
        page = pilot_brief.render(packet)
        self.assertIn("Variable rate approved for T02 only", page)
        self.assertIn("Combined ceiling · $0.70", page)
        amendment = packet["review_proposal"]
        self.assertFalse(amendment["allowed"] or amendment["submitted"] or amendment["retry"] or amendment["fallback"])
        self.assertTrue(amendment["requires_new_review"])
        self.assertEqual(amendment["max_live_spend_usd"], "0")
        self.assertEqual(amendment["combined_cap_usd"], "0.70")
        self.assertEqual([(v["take"], v["cap_usd"], v["count"]) for v in amendment["requests"]],
                         [("T01", "0", 1), ("T02", "0.13", 1), ("T03", "0.57", 1)])
        self.assertEqual([v["transport"] for v in amendment["requests"]], ["mcp", "rest", "mcp"])
        self.assertEqual(amendment["requests"][2]["settings_sha256"], packet["loopling_route"]["settings_sha256"])
        self.assertNotIn("review_proposal", before)
        self.assertIn("16.5 requires a new review", page)
        self.assertIn("Maximum total $0.70", page)
        self.assertNotIn("requires a binding price", page)
        r = Mock(provider="brioi", wire=draft_pilot.build_pilot()["variants"][1]["request"])
        r.scope.take = "T02"
        brioi_policy.check(r, Decimal("0.13"))
        with self.assertRaises(ValueError):
            brioi_policy.check(r, Decimal("0.14"))
        r.scope.take = "T03"
        with self.assertRaises(ValueError):
            brioi_policy.check(r, Decimal("0.13"))
        with self.assertRaises(ValueError):
            ledger.validate_quote(r, decision)
        self.limits.unlink()
        self.assertIn("Recheck Budget-only routing", pilot_brief.render(pilot_decision.build(self.data)))
        self.clock.return_value += timedelta(minutes=25)
        case = dict(self.data, checked_at=self.clock.return_value.isoformat())
        self.assertIn("Variable rate approved for T02 only", pilot_brief.render(
            pilot_decision.build(case, review_only=True)))

    def test_approved_budget_cannot_turn_account_rate_into_dedicated_mcp_quote(self):
        self.approve()
        self.refresh()
        self.observe_limits()
        self.budget()
        self.policy()
        packet = pilot_decision.build(self.data)
        self.assertNotIn("loopling_route", packet)
        html = pilot_brief.render(packet)
        self.assertIn("T03 · Loopling · MCP planned", html)
        self.assertIn("Account rate only · dedicated pilot quote pending", html)
        self.assertIn("No REST fallback", html)
        self.assertNotIn("Single-clip quote", html)
        self.assertFalse(packet["allowed"])

    def amendment(self):
        self.approve()
        self.refresh()
        self.observe_limits()
        self.budget()
        self.policy()
        self.data["checked_at"] = self.now.isoformat()
        reviewed = pilot_decision.build(self.data, review_only=True)
        pilot_decision.publish(reviewed)
        self.reviewed = self.original.with_name(reviewed["brief_sha256"] + ".html")
        self.amendment_path = pilot_amendment._file(draft_pilot.build_pilot())
        return dict(brief_sha256=reviewed["brief_sha256"], recorded_at=self.now.isoformat(),
                    budget_approved=True, combined_cap_usd="0.70")

    def approve_amendment(self, approval):
        pilot_amendment.record(BytesIO(draft_pilot.request_bytes(approval) + b"\n"))

    def test_budget_amendment_binds_reviewed_policy_and_preserves_zero_production_authority(self):
        approval = self.amendment()
        original = self.reviewed.read_bytes()
        self.approve_amendment(approval)
        self.approve_amendment(approval)
        self.assertEqual(self.amendment_path.stat().st_mode & 0o777, 0o600)
        receipt = pilot_amendment.read(draft_pilot.build_pilot(), pilot_snapshot.report())
        self.assertEqual(receipt["html_sha256"], sha256(original).hexdigest())
        self.assertEqual(receipt["creative_sha256"], pilot_approval._digest(self.director))
        self.assertTrue(receipt["budget_approved"] and receipt["requires_new_review"])
        self.assertFalse(receipt["submitted"])
        for policy_only in (False, True):
            packet = pilot_decision.build(self.data, review_only=policy_only)
            self.assertEqual(packet["budget_amendment"], receipt)
            self.assertEqual(receipt["proposal_sha256"], pilot_approval._digest(packet["review_proposal"]))
            self.assertNotEqual(packet["brief_sha256"], approval["brief_sha256"])
            self.assertEqual(packet["submissions"], 0)
            for row in (packet, receipt):
                self.assertFalse(row["allowed"])
                self.assertTrue(row["requires_director"])
                self.assertEqual((row["release"], row["max_live_spend_usd"]), ("no_release", "0"))
            html = pilot_brief.render(packet)
            self.assertIn("Budget amendment approved · $0.70", html)
            self.assertIn("16.5 requires a new human review", html)
            self.assertIn("Final director authorization and permission to spend are pending", html)
            self.assertNotIn("Budget amendment for review", html)
            self.assertIn("Production on hold", html)
        self.assertEqual(self.reviewed.read_bytes(), original)

    def test_approved_historical_terms_never_refresh_provider_evidence(self):
        approval = self.amendment()
        self.clock.return_value += timedelta(hours=3)
        approval.update(recorded_at=self.clock.return_value.isoformat())
        self.data["checked_at"] = approval["recorded_at"]
        self.approve_amendment(approval)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)
        with patch.object(access, "report", side_effect=AssertionError("no old quote")):
            packet = pilot_decision.build(self.data, review_only=True)
        self.assertEqual(packet["pricing"], "recheck_required")
        self.assertNotIn("loopling_mcp", packet)
        self.assertIn("Budget amendment approved", pilot_brief.render(packet))
        self.assertNotIn("Verified in console", pilot_brief.render(packet))

    def test_budget_amendment_requires_one_explicit_approval_of_the_exact_unpriced_sheet(self):
        approval = self.amendment()
        other = pilot_decision.build(self.data)
        pilot_decision.publish(other)
        for change in (dict(combined_cap_usd="0.71"), dict(combined_cap_usd=0.70), dict(budget_approved=1),
                       dict(budget_approved=False), dict(brief_sha256="../other"), dict(allowed=True),
                       dict(brief_sha256=self.director["brief_sha256"]), dict(brief_sha256=other["brief_sha256"]),
                       dict(recorded_at=(self.now+timedelta(seconds=1)).isoformat()),
                       dict(recorded_at=(self.now-timedelta(seconds=1)).isoformat())):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.approve_amendment(dict(approval, **change))
        raw = draft_pilot.request_bytes(approval)
        for malformed in (raw, raw+b"\n{}\n", raw[:-1]+b',"budget_approved":true}\n', b"x"*1025+b"\n"):
            with self.assertRaises(ValueError):
                pilot_amendment.record(BytesIO(malformed))
        original = self.reviewed.read_bytes()
        self.reviewed.write_bytes(original.replace(b"Maximum total $0.70", b"Maximum total $0.73"))
        with self.assertRaises(ValueError):
            self.approve_amendment(approval)
        self.assertFalse(self.amendment_path.exists())

    def test_amendment_never_overwrites_and_invalidates_on_source_or_scope_change(self):
        approval = self.amendment()
        self.approve_amendment(approval)
        original = self.amendment_path.read_bytes()
        self.clock.return_value += timedelta(seconds=1)
        with self.assertRaises(ValueError):
            self.approve_amendment(dict(approval, recorded_at=self.clock.return_value.isoformat()))
        self.assertEqual(self.amendment_path.read_bytes(), original)
        receipt = json.loads(original)
        for change in (dict(proposal_sha256="a"*64), dict(policy_sha256="b"*64), dict(allowed=True),
                       dict(combined_cap_usd="0.73"), dict(revision="v3"), dict(submitted=True),
                       dict(budget_approved=1), dict(max_live_spend_usd="1")):
            write(self.amendment_path, dict(receipt, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                pilot_decision.build(self.data)
        self.amendment_path.write_bytes(original)
        self.reviewed.chmod(0o644)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data)
        self.reviewed.chmod(0o600)
        self.reviewed.write_bytes(self.reviewed.read_bytes()+b"changed")
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data, review_only=True)

    def test_policy_conflicts_cannot_replace_or_expand_a_decision(self):
        self.approve()
        row, path = self.policy()
        original = path.read_bytes()
        self.clock.return_value += timedelta(seconds=1)
        for change in (dict(cap_usd="0.14"), dict(take="T03"), dict(count=True), dict(count=2),
                       dict(revision="v3"), dict(fallback=True), dict(retry=True), dict(allowed=True),
                       dict(max_live_spend_usd="0.13"), dict(creative_sha256="0"*64),
                       dict(request_sha256="1"*64), dict(group="auto"), dict(pilot_id="2"*64),
                       dict(recorded_at=(self.now-timedelta(seconds=1)).isoformat()),
                       dict(recorded_at=(self.now+timedelta(seconds=3)).isoformat())):
            other = dict(row, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                brioi_policy.record(BytesIO(draft_pilot.request_bytes(other)+b"\n"))
            self.assertEqual(path.read_bytes(), original)
            write(path, other)
            with self.assertRaises(ValueError):
                pilot_decision.build(self.data, review_only=True)
            path.write_bytes(original)
        duplicate = dict(row, recorded_at=self.clock.return_value.isoformat())
        with self.assertRaises(ValueError):
            brioi_policy.record(BytesIO(draft_pilot.request_bytes(duplicate)+b"\n"))
        self.assertEqual(path.read_bytes(), original)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            pilot_decision.build(self.data, review_only=True)

    def test_budget_observation_only_confirms_terms_and_never_authorizes(self):
        data = self.mcp_offer()
        data["offer"].update(billing_key="pilot")
        write(loopling_mcp._file(dedicated=True), data)
        self.budget()
        packet = pilot_decision.build(self.data)
        self.assertFalse(packet["brioi_terms"]["price_locked"])
        self.assertFalse(packet["brioi_terms"]["allowed"])
        self.assertNotIn("remaining_usd", packet["brioi_terms"])
        self.assertIn("Live rate only", pilot_brief.render(packet))
        self.assertIn("no price lock", pilot_brief.render(packet))
        self.assertFalse(packet["allowed"])
        self.assertEqual(packet["max_live_spend_usd"], "0")
        self.assertEqual(brioi_pricing._file().stat().st_mode & 0o777, 0o600)
        for dedicated in (True, False):
            loopling_mcp._file(dedicated=dedicated).unlink()
            self.assertIn("no price lock", pilot_brief.render(pilot_decision.build(self.data)))
        self.limits.unlink()
        self.assertNotIn("brioi_terms", pilot_decision.build(self.data))

    def test_changed_terms_routing_or_headroom_retire_check(self):
        self.mcp_offer()
        for change in (dict(quota_usd="0.14"), dict(remaining_usd="0.10"), dict(groups=[]),
                       dict(groups=["HappyWan | Budget", "HappyWan | Official"]),
                       dict(strategy="auto"), dict(group_multiplier="0.51"), dict(allowed=True),
                       dict(price_locked=True), dict(support_confirmed_pre_execution_limit=1),
                       dict(observed_at=(self.now-timedelta(seconds=1)).isoformat())):
            self.budget()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.budget(**change)
            self.assertNotIn("brioi_terms", pilot_decision.build(self.data))

    def _quota_fixture(self):
        self.approve_amendment(self.amendment())
        self.refresh(price="0.57")
        self.observe_limits()
        self.budget()

    def _native_read(self, provider, payload):
        headers = dict(provider=provider, **payload, unused=True, allowed=False)
        rows = [headers]
        if provider == "loopling":
            rows.extend([dict(models=[dict(model="kling-4.5", seconds=dict(min=3, max=15),
                                           audio="always", aspect_ratios=["16:9"],
                                           rates=[dict(resolution="480p", usd_per_second="$0.114")])]),
                         dict(price_cents=57, price="$0.57", quote="observed", enough=True,
                              priced_as=dict(model="kling-4.5", duration=5, resolution="480p",
                                             aspect_ratio="16:9", generate_audio=True),
                              quote_ends_at=(self.now + timedelta(minutes=20)).isoformat())])
        return b"".join(draft_pilot.request_bytes(row) + b"\n" for row in rows)

    def test_quota_reads_are_private_short_lived_and_only_match_the_same_offer(self):
        self._quota_fixture()
        for provider in ("brioi", "loopling"):
            result = pilot_quota.collect(provider, reader=self._native_read)
            self.assertFalse(result["allowed"])
            self.assertTrue(result["unused_cap_match"])
            path = pilot_quota._file(provider)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for omitted in ("cents", "balance", "challenge", "key", "quote_ends", "observed"):
                self.assertNotIn(omitted, path.read_text())
        full = pilot_decision.build(self.data)
        self.assertEqual(set(full["quota_checks"]), {"brioi", "loopling"})
        self.assertFalse(full["allowed"])
        self.assertEqual(full["max_live_spend_usd"], "0")
        html = pilot_brief.render(full)
        self.assertEqual(html.count("Full quota verified by API"), 2)
        self.assertIn("Same key verified with zero charges", html)
        self.assertNotIn("quota_checks", pilot_decision.build(self.data, review_only=True))
        offer_path = loopling_mcp._file(dedicated=True)
        record = json.loads(offer_path.read_text())
        record["offer"]["expires_at"] = (self.now + timedelta(minutes=19)).isoformat()
        write(offer_path, record)
        packet = pilot_decision.build(self.data)
        self.assertIn("loopling_route", packet)
        self.assertEqual(set(packet["quota_checks"]), {"brioi"})
        self.clock.return_value += timedelta(seconds=1)
        self.refresh(price="0.57")
        self.observe_limits(observed_at=self.clock.return_value.isoformat())
        self.budget(observed_at=self.clock.return_value.isoformat())
        self.assertFalse(pilot_decision.build(self.data)["quota_checks"])

    def test_quota_invalid_responses_cannot_reuse_a_prior_success(self):
        self._quota_fixture()
        for changes in (dict(allowed=True), dict(unused=1), dict(cents=58), dict(provider="brioi"),
                        dict(challenge="other"), dict(wallet="sensitive")):
            def changed(provider, payload):
                first, *other = self._native_read(provider, payload).splitlines()
                return b"\n".join([draft_pilot.request_bytes(dict(json.loads(first), **changes)), *other]) + b"\n"

            pilot_quota.collect("loopling", reader=self._native_read)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                pilot_quota.collect("loopling", reader=changed)
            packet = pilot_decision.build(self.data)
            self.assertEqual(packet["quota_checks"], {})
            self.assertNotIn("loopling_mcp", packet)
            self.assertNotIn("sensitive", pilot_brief.render(packet))

    def test_quota_stops_on_missing_approval_or_expiry_during_key_access(self):
        proposal = self.amendment()
        read = Mock()
        with self.assertRaises(ValueError):
            pilot_quota.collect("brioi", reader=read)
        read.assert_not_called()
        self.approve_amendment(proposal)

        def expired(provider, payload):
            self.clock.return_value += timedelta(minutes=15)
            return self._native_read(provider, payload)

        with self.assertRaises(ValueError):
            pilot_quota.collect("brioi", reader=expired)
        self.assertEqual(json.loads(pilot_quota._file("brioi").read_text()), dict(allowed=False, state="unverified"))

    def test_worker_reads_the_original_private_limits_and_blocks_a_changed_document(self):
        from araclar.loopling_dispatch import pilot_limit
        from decimal import Decimal

        proposal = self.amendment()
        with self.assertRaises(ValueError):
            pilot_limit("brioi")
        self.approve_amendment(proposal)
        for provider, value in self.director["approved_caps_usd"].items():
            self.assertEqual(pilot_limit(provider), Decimal(value))
        self.original.write_bytes(self.original.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            pilot_limit("loopling")

    def test_budget_observation_cannot_be_carried_to_new_access_check(self):
        self.mcp_offer()
        self.budget()
        self.clock.return_value += timedelta(seconds=1)
        self.refresh()
        self.observe_limits(observed_at=self.clock.return_value.isoformat())
        self.assertNotIn("brioi_terms", pilot_decision.build(self.data))

    def test_mcp_offer_never_replaces_a_rest_rate_or_cap(self):
        self.mcp_offer()
        packet = pilot_decision.build(self.data)
        self.assertEqual(packet["loopling_mcp"]["price_usd"], "0.20")
        self.assertEqual(packet["expires_at"], (self.now + timedelta(minutes=4)).isoformat())
        self.assertEqual(packet["preparation"]["items"][2]["price_usd"], "0.5678")
        self.assertEqual(packet["preparation"]["total_usd"], "0.6912")
        self.assertFalse(packet["allowed"])
        page = pilot_brief.render(packet)
        self.assertIn("Loopling MCP · $0.20", page)
        self.assertIn("Playground key", page)
        self.assertIn("REST submission remains blocked", page)
        self.assertIn("Authorized spend $0", page)
        self.clock.return_value += timedelta(minutes=4)
        self.assertNotIn("loopling_mcp", pilot_decision.build(self.data))

    def test_dedicated_offer_replaces_playground_only_for_the_mcp_route(self):
        data = self.mcp_offer()
        self.refresh(price="0.57")
        self.observe_limits()
        data.update(scope=pilot_quotes.scope(access.report()))
        write(loopling_mcp._file(), data)
        data["offer"].update(billing_key="pilot", price_usd="0.57")
        write(loopling_mcp._file(dedicated=True), data)
        packet = pilot_decision.build(self.data)
        page = pilot_brief.render(packet)
        self.assertIn("T03 · Loopling · MCP", page)
        self.assertIn("fits the verified key limit", page)
        self.assertIn("Quote settings SHA-256", page)
        self.assertIn("Firm price pending", page)
        self.assertNotIn("Playground", page)
        self.assertFalse(packet["allowed"])
        self.assertEqual(packet["max_live_spend_usd"], "0")
        self.limits.unlink()
        self.assertIn("Check the key limits", pilot_brief.render(pilot_decision.build(self.data)))

    def test_dedicated_price_conflict_never_displays_stale_total(self):
        data = self.mcp_offer()
        for price, warning in (("0.56", "differs from"), ("0.58", "Exceeds approved cap")):
            data["offer"].update(billing_key="pilot", price_usd=price)
            write(loopling_mcp._file(dedicated=True), data)
            page = pilot_brief.render(pilot_decision.build(self.data))
            self.assertIn(warning, page)
            self.assertNotIn("$0.6912", page)
            self.assertNotIn("fits the verified key limit", page)
            self.assertIn("Production on hold", page)

    def test_edited_or_different_account_offer_hidden(self):
        data = self.mcp_offer()
        for change in (dict(rest_compatible=True), dict(allowed=True), dict(billing_key="pilot"),
                       dict(request_sha256="c"*64), dict(generate_audio=1), dict(quote="private"),
                       dict(pilot_id="d"*64), dict(price_usd="0.00"), dict(transport="rest")):
            write(loopling_mcp._file(), dict(data, offer=dict(data["offer"], **change)))
            with self.subTest(change=change):
                self.assertNotIn("loopling_mcp", pilot_decision.build(self.data))
        write(loopling_mcp._file(), data)
        self.refresh(price="0.5679")
        self.assertNotIn("loopling_mcp", pilot_decision.build(self.data))

    def test_failed_refresh_retires_previous_offer(self):
        self.mcp_offer()
        def offline():
            raise ValueError("Not connected")
        with self.assertRaises(ValueError):
            loopling_mcp.collect(offline)
        self.assertNotIn("loopling_mcp", pilot_decision.build(self.data))

    def test_no_report_can_authorize_the_rest_worker(self):
        from uuid import uuid4
        from araclar import submission_worker
        from araclar.submission_transport import Transports
        from m3.contract import Scope

        self.mcp_offer()
        packet = pilot_decision.build(self.data)
        panel, director, settlement = Mock(), Mock(), Mock()
        transport = Mock(spec=Transports)
        with patch.object(submission_worker, "_read", return_value=None), \
                patch.object(submission_worker.ledger, "claim") as claim:
            for evidence in [packet["loopling_mcp"], packet["director"], *packet["preparation"]["items"]]:
                quote = Mock(return_value=evidence)
                worker = submission_worker.Worker(panel_call=panel, quote=quote, director=director,
                                                  settlement=settlement, transports=transport)
                scope = Scope("fixture", "E01", "Synthetic", "local", 1, "v1", db.EDITION,
                              "unit-test", "S01", "P01", "T01", "ai_video")
                request = submission_worker.ledger.Request(
                    scope, "remote", "job", str(uuid4()), evidence.get("provider", "loopling"),
                    "fixture", "Synthetic film")
                with self.assertRaisesRegex(ValueError, "Quote or director decision unavailable"):
                    worker.submit(request)
                quote.assert_called_once_with(request)
            for action in (panel, director, settlement, claim, transport.submit):
                action.assert_not_called()
