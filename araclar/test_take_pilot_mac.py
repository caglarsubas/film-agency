"""Mac pilot worker tests. No private files, native libraries, providers or queued jobs."""
from ctypes import addressof, c_void_p, create_string_buffer
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import Mock, call, patch
from uuid import uuid4

from araclar import brioi_budget, pilot_mac as mac
from araclar.pilot_paid import PaidBindings
from araclar.test_take_submission_transport import BUDGET, CAP, QUOTA
from backend.tests.test_brioi_read import account, catalog, tariff


KEY = "sk-" + "q" * 26
REQUEST = replace(BUDGET, budget_key_sha=sha256(KEY.encode()).hexdigest())
ESTIMATE = dict(model="happywan", billing="per_second", tier="480p", seconds=5, count=1,
                unitUsd=0.02205, estimatedUsd=0.11025)


def rpc(fields):
    return dict(jsonrpc="2.0", id=1, result=dict(content=[dict(type="text", text=json.dumps(fields))]))


def reply(payload, status=200, **headers):
    response = Mock(status=status)
    response.getheader.side_effect = {"Content-Type": "application/json", **headers}.get
    response.read.return_value = payload if isinstance(payload, bytes) else json.dumps(payload, default=float).encode()
    return response


class Offline(TestCase):
    def setUp(self):
        self.network = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.library = self.enterContext(patch.object(mac.ct, "CDLL", side_effect=AssertionError("no Keychain")))
        self.https = Mock()
        self.mac = mac.MacPilotAccounts(https=self.https)

    def tearDown(self):
        self.network.assert_not_called()


class MacTests(Offline):
    def test_aliases_only_and_no_implicit_permission_dialog(self):
        with patch.object(mac, "_copy_password") as lookup:
            explicit = mac.MacPilotAccounts(allow_keychain_ui=True)
            lookup.assert_not_called()
            lookup.side_effect = [KEY, "lpl_" + "b" * 20, ValueError("private"), KEY]
            self.assertEqual(self.mac.brioi_key(), KEY)
            self.assertTrue(explicit.loopling_key().startswith("lpl_"))
            for read in (self.mac.brioi_key, self.mac.loopling_key):
                with self.assertRaisesRegex(ValueError, "^Pilot credential unavailable$") as error:
                    read()
                self.assertIsNone(error.exception.__context__)
            self.assertEqual(lookup.call_args_list, [call("Brioi · HappyWan Budget", False),
                                                    call("Loopling · Kling 4.5", True),
                                                    call("Brioi · HappyWan Budget", False),
                                                    call("Loopling · Kling 4.5", False)])
        with self.assertRaises(ValueError):
            mac.MacPilotAccounts(allow_keychain_ui=1)
        with self.assertRaises(ValueError):
            mac._copy_password("unknown", False)
        with patch.object(mac.sys, "platform", "darwin"), patch.dict("os.environ", PICTAL_PROVIDER_PROJECTION="1"):
            with self.assertRaises(ValueError):
                self.mac.brioi_key()
        with patch.object(mac.sys, "platform", "darwin"), self.assertRaises(ValueError):
            self.mac.brioi_key()
        self.library.assert_not_called()
        self.https.assert_not_called()

    def test_simulated_native_query_checks_type_length_and_releases_allocations(self):
        class Pointer(c_void_p):
            @staticmethod
            def in_dll(lib, name):
                return Mock(value=name)

        def copy(query, item):
            item._obj.value = 4
            return 0

        self.mac = mac.MacPilotAccounts(allow_keychain_ui=True)
        cf, sec = Mock(), Mock()
        buf = create_string_buffer(KEY.encode())
        cf.CFStringCreateWithCString.side_effect = lambda _, text, encoding: text
        cf.CFDictionaryCreateMutable.return_value = 3
        sec.SecItemCopyMatching.side_effect = copy
        cf.CFGetTypeID.return_value = cf.CFDataGetTypeID.return_value = 5
        cf.CFDataGetLength.return_value = len(KEY)
        cf.CFDataGetBytePtr.return_value = addressof(buf)
        self.library.side_effect = lambda name: sec if "Security.framework" in name else cf
        with patch.object(mac.sys, "platform", "darwin"), patch.object(mac.ct, "c_void_p", Pointer), \
                patch.dict("os.environ", PICTAL_PROVIDER_PROJECTION="0"):
            self.assertEqual(self.mac.brioi_key(), KEY)
            args = {k: v for (_, k, v), _kwargs in cf.CFDictionarySetValue.call_args_list}
            self.assertEqual(args, dict(kSecClass="kSecClassGenericPassword",
                                        kSecAttrService="Pictal Studio · pilot reads".encode(),
                                        kSecAttrAccount="Brioi · HappyWan Budget".encode(),
                                        kSecMatchLimit="kSecMatchLimitOne", kSecReturnData="kCFBooleanTrue"))
            self.assertEqual(cf.CFRelease.call_count, 4)
            cf.CFDataGetLength.return_value = 513
            with self.assertRaises(ValueError):
                self.mac.brioi_key()
            cf.CFGetTypeID.return_value = 8
            with self.assertRaises(ValueError):
                self.mac.brioi_key()
            self.assertEqual(cf.CFRelease.call_count, 12)
            cf.CFDataGetBytePtr.assert_called_once()

    def test_estimate_rejects_ambiguous_cached_or_different_quotes(self):
        bad = [reply(rpc(dict(ESTIMATE, **change))) for change in (
            dict(billing="fixed"), dict(tier="720p"), dict(seconds=6), dict(count=True), dict(reference_count=1),
            dict(referenceCount=1), dict(duration=7), dict(resolution="720p"),
            dict(model="another"), dict(unitUsd=True), dict(estimatedUsd=0.11), dict(success=False),
        )]
        bad += [reply(rpc(ESTIMATE), status=302), reply(rpc(ESTIMATE), Age="1"),
                reply(dict(rpc(ESTIMATE), id=True)), reply(b'{"id":1,"id":1}'), reply(b'x' * 800000),
                reply(dict(rpc(ESTIMATE), error="private")), TimeoutError("private")]
        for response in bad:
            self.https.reset_mock()
            self.https.return_value.getresponse.side_effect = [response]
            with self.assertRaisesRegex(ValueError, "^Brioi estimate unavailable$") as error:
                mac.public_estimate(https=self.https)
            self.assertIsNone(error.exception.__context__)
            self.https.return_value.request.assert_called_once()
            self.https.return_value.close.assert_called_once()
        self.library.assert_not_called()


class BudgetTests(Offline):
    def setUp(self):
        super().setUp()
        self.lookup = self.enterContext(patch.object(mac, "_copy_password", return_value=KEY))
        self.checked = mac.provider_access._now() - timedelta(seconds=20)
        self.prep = dict(state="fresh", checked_at=self.checked.isoformat())
        self.terms = dict(scope=dict(checked_at=self.prep["checked_at"]), budget_only=True, unused_cap_match=True,
                          request_sha256=mac.draft_pilot.build_pilot()["variants"][1]["request_sha256"],
                          terms="live_rate_hard_quota", price_locked=False,
                          base_usd_per_second="0.045", group_multiplier="0.49")
        self.decision = dict(console_match=True, approved_caps_usd=dict(brioi=str(CAP)))
        self.enterContext(patch.object(mac.pilot_snapshot, "report", return_value={}))
        self.enterContext(patch.object(mac.pilot_preparation, "report", return_value=self.prep))
        self.enterContext(patch.object(mac.pilot_approval, "summary", return_value=self.decision))
        self.amendment = self.enterContext(patch.object(mac.pilot_amendment, "read", return_value=True))
        self.evidence = self.enterContext(patch.object(mac.brioi_pricing, "matched", return_value=self.terms))
        self.policy = self.enterContext(patch.object(mac.brioi_policy, "check"))
        self.bindings = PaidBindings(brioi_key=self.mac.brioi_key, loopling_key=self.mac.loopling_key,
                                     budget_read=self.mac.budget_read, mcp_call=Mock(), https=self.https)
        self.models = account("happywan")
        self.catalog = catalog(perSecondUsd={"480p": 0.02205})
        self.plan = tariff()

    def responses(self, **changes):
        rows = dict(models=self.models, catalog=self.catalog, tariff=self.plan, mcp=rpc(ESTIMATE), quota=QUOTA)
        rows.update(changes)
        return [reply(data) for data in rows.values()]

    def denied(self, request=REQUEST, challenge=None):
        with self.assertRaisesRegex(ValueError, "^Budget evidence unavailable$") as err:
            self.mac.budget_read(request, str(uuid4()) if challenge is None else challenge)
        self.assertIsNone(err.exception.__context__)
        self.assertIsNone(err.exception.__cause__)

    def test_two_full_challenges_do_independent_reads_and_expose_only_the_estimate_and_cap(self):
        self.https.return_value.getresponse.side_effect = self.responses() + self.responses()
        hold = brioi_budget.inspect(REQUEST, self.bindings.budget_check, CAP)
        second = brioi_budget.inspect(REQUEST, self.bindings.budget_check, CAP, previous=hold)
        self.assertEqual(hold, second)
        self.assertEqual((hold.expected_usd, hold.usd, hold.expires),
                         (Decimal("0.11025"), CAP, self.checked + mac.provider_access.LIFETIME))
        self.assertNotIn(KEY, repr(hold))
        self.assertEqual(self.evidence.call_count, 4)
        self.assertEqual([entry.args[0] for entry in self.https.call_args_list],
                         ["vip.brioi.com", "brioi.com", "vip.brioi.com", "mcp.brioi.com", "vip.brioi.com"] * 2)
        sent = self.https.return_value.request.call_args_list
        self.assertEqual([entry.args for entry in sent], [
            ("GET", "/v1/models"), ("GET", "/en/pricing/data.json"), ("GET", "/api/pricing"),
            ("POST", "/public"), ("GET", "/api/usage/token/")] * 2)
        for entry in sent:
            headers = entry.kwargs["headers"]
            if entry.args[1] in ("/v1/models", "/api/usage/token/"):
                self.assertEqual(headers["Authorization"], "Bearer " + KEY)
            else:
                self.assertNotIn("Authorization", headers)
            if entry.args[0] == "POST":
                body = json.loads(entry.kwargs["body"])
                self.assertEqual(body["params"], dict(name="estimate_cost", arguments=dict(
                    model="happywan", resolution="480p", duration=5, count=1, reference_count=0)))
                self.assertNotIn(KEY, str(entry))
        self.assertEqual(self.https.return_value.close.call_count, 10)
        self.library.assert_not_called()

    def test_reject_untrusted_scope_before_key_or_network(self):
        self.denied(replace(REQUEST, account="other"))
        self.denied(replace(REQUEST, prompt="other"))
        self.denied(challenge="invalid")
        self.amendment.return_value = None
        self.denied()
        self.amendment.return_value = True
        self.decision["console_match"] = False
        self.denied()
        self.decision["console_match"] = True
        for evidence in [None, dict(self.terms, budget_only=False), dict(self.terms, price_locked=True),
                         dict(self.terms, terms="unknown"), dict(self.terms, request_sha256="wrong")]:
            self.evidence.return_value = evidence
            self.denied()
        self.evidence.return_value = self.terms
        self.terms["scope"]["checked_at"] = self.prep["checked_at"] = (
            self.checked - mac.provider_access.LIFETIME).isoformat()
        self.denied()
        self.lookup.assert_not_called()
        self.https.assert_not_called()

    def test_reject_wrong_model_rate_estimate_or_used_quota(self):
        for change in (dict(models=account("other")), dict(catalog=catalog()),
                       dict(tariff=dict(self.plan, group_ratio={"HappyWan": 1})),
                       dict(mcp=rpc(dict(ESTIMATE, unitUsd=0.02, estimatedUsd=0.10))),
                       dict(quota=dict(QUOTA, total_used=1))):
            self.https.return_value.getresponse.side_effect = self.responses(**change)
            self.denied()
        self.terms.update(base_usd_per_second="0.02205", group_multiplier="1")
        self.https.return_value.getresponse.side_effect = self.responses()
        self.denied()

    def test_reject_rotation_or_changed_console_during_read(self):
        self.denied(replace(REQUEST, budget_key_sha="b" * 64))
        self.https.assert_not_called()
        self.lookup.side_effect = [KEY, "sk-" + "b" * 26]
        self.https.return_value.getresponse.side_effect = self.responses()
        self.denied()
        self.assertEqual(self.https.call_count, 4)
        self.lookup.side_effect = None
        self.evidence.side_effect = [self.terms, dict(self.terms, scope=dict(self.terms["scope"], new=True))]
        self.https.return_value.getresponse.side_effect = self.responses()
        self.denied()
        self.assertEqual(self.https.call_count, 9)
