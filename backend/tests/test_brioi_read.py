"""Gerçek hesaba veya ağa başvurmadan Brioi okuma sözleşmesini denetle."""

from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, call

from backend.brioi_read import probe


def account(*ids):
    return dict(object="list", data=[dict(object="model", id=name) for name in ids])


def catalog(**fields):
    row = dict(id="happywan", category="video", billing="per_second",
               minSecondsAtStartingRate=4, maxOutputSeconds=45, supportedProtocols=["openai-video"],
               perSecondUsd={"480p": 0.01237, "720p": 9},
               referenceVideoPerSecondUsd={"480p": 7}, startingRateUsd=3)
    row.update(fields)
    return dict(provider="Brioi", schemaVersion="1.1", models=[row])


class BrioiReadTests(TestCase):
    def check(self, models, prices):
        get = Mock(side_effect=[models, prices])
        result = probe(get)
        self.assertEqual(get.call_args_list, [
            call("/v1/models", authenticated=True),
            call("/en/pricing/data.json", authenticated=False),
        ])
        self.assertIs(result["allowed"], False)
        return result

    def test_text_only_public_480p_rate_with_exact_model(self):
        models = account("happywan-prime", "happywan")
        prices = catalog()
        prices["models"].insert(0, dict(id="happywan-prime", perSecondUsd={"480p": 8}))
        self.assertEqual(self.check(models, prices), dict(
            access="verified", catalog="listed", price_usd="0.06185",
            price_scope="public", reason="public_price", allowed=False,
        ))
        changed = catalog(perSecondUsd={"480p": Decimal("0.03456")})
        self.assertEqual(self.check(models, changed)["price_usd"], "0.17280")

    def test_catalog_never_proves_account_access(self):
        for models, access, reason in [
            (ValueError("not_configured"), "unverified", "not_configured"),
            (ValueError("unavailable"), "unverified", "unavailable"),
            (ValueError("unauthorized"), "denied", "unauthorized"),
            (ValueError("private detail"), "unverified", "invalid_response"),
            (account("HappyWan", "happywan-prime"), "denied", "model_missing"),
            (account(), "denied", "model_missing"),
        ]:
            with self.subTest(reason=reason):
                result = self.check(models, catalog())
                self.assertEqual((result["access"], result["reason"]), (access, reason))
                self.assertEqual((result["catalog"], result["price_scope"]), ("listed", "public"))
                self.assertNotIn("private detail", str(result))

    def test_incomplete_or_contradictory_account_data(self):
        valid = account("happywan")
        for models in [None, [], {}, dict(valid, error="private detail"), dict(valid, success=False),
                       dict(valid, object="model"), dict(valid, has_more=True), dict(valid, data=None),
                       dict(valid, data=[None]), dict(valid, data=[{"id": "happywan", "object": "job"}]),
                       account("happywan", "happywan"), account(None)]:
            result = self.check(models, catalog())
            self.assertEqual((result["access"], result["reason"]), ("unverified", "invalid_response"))
            self.assertNotIn("private detail", str(result))

    def test_account_list_does_not_imply_price(self):
        valid = catalog()
        for prices in [ValueError("private detail"), None, {}, dict(valid, provider="another"),
                       dict(valid, schemaVersion="2"), dict(valid, models=valid["models"] * 2),
                       dict(valid, models=[{}]), dict(valid, models=None), dict(valid, error="private detail")]:
            self.assertEqual(self.check(account("happywan"), prices), dict(
                access="verified", catalog="unknown", price_usd=None,
                price_scope="unknown", reason="price_unverified", allowed=False,
            ))
        missing = self.check(account("happywan"), catalog(id="happywan-prime"))
        self.assertEqual(missing["catalog"], "missing")
        self.assertIsNone(missing["price_usd"])

    def test_no_substitution_for_exact_usd_tier_or_duration(self):
        bad_rates = [True, "0.02", None, 0, -1, float("inf"), float("nan"), [], {},
                     Decimal("1E+99999999"), Decimal("1E-99999999"), Decimal("sNaN")]
        for changes in [
            dict(category="image"), dict(billing="per_call"), dict(textOnlySupported=False),
            dict(supportedProtocols=["openai-image"]), dict(supportedProtocols="openai-video"),
            dict(minSecondsAtStartingRate=6), dict(maxOutputSeconds=4),
            dict(minSecondsAtStartingRate=True), dict(maxOutputSeconds="45"),
            dict(perSecondUsd=None), dict(perSecondUsd={"720p": 1, "*": 2}),
            *(dict(perSecondUsd={"480p": rate}) for rate in bad_rates),
        ]:
            with self.subTest(changes=changes):
                result = self.check(account("happywan"), catalog(**changes))
                self.assertEqual((result["catalog"], result["price_scope"]), ("listed", "unknown"))
                self.assertIsNone(result["price_usd"])


def tariff():
    return dict(success=True, group_ratio={"HappyWan": 0.49, "HappyWan | Official": 0.64}, data=[
        dict(model_name="happywan-prime", model_price=8),
        dict(model_name="happywan", model_price=Decimal("0.045"), ordinary_pricing=True,
             enable_groups=["HappyWan", "HappyWan | Official"], supported_endpoint_types=["openai-video"]),
    ])


class BrioiGroupTests(TestCase):
    def check(self, group, prices, *, expected=None):
        get = Mock(side_effect=[account("happywan"), catalog(perSecondUsd={"480p": 0.02205}), prices])
        result = probe(get, routing_group=group)
        self.assertEqual(get.call_args_list, [
            call("/v1/models", authenticated=True),
            call("/en/pricing/data.json", authenticated=False),
            call("/api/pricing", authenticated=False),
        ])
        self.assertEqual(result, dict(access="verified", catalog="listed", price_usd=expected or "0.11025",
                                      price_scope="account_rate" if expected else "public",
                                      reason="account_rate" if expected else "public_price", allowed=False))

    def test_budget_and_official_routes_use_their_own_ratio(self):
        self.check("HappyWan", tariff(), expected="0.11025")
        self.check("HappyWan | Official", tariff(), expected="0.144")
        rates = tariff()
        rates["group_ratio"]["HappyWan | Official"] = Decimal("0.651")
        self.check("HappyWan | Official", rates, expected="0.146475")

    def test_no_group_lookup_for_automatic_routing_or_missing_access_or_price(self):
        for group in ("auto", "HappyWan | Budget", " HappyWan", "HappyWan | Official ", [], True):
            get = Mock(side_effect=[account("happywan"), catalog()])
            self.assertEqual(probe(get, routing_group=group)["price_scope"], "public")
            self.assertEqual(get.call_count, 2)
        for models, prices in [(account(), catalog()), (ValueError("unauthorized"), catalog()),
                               (account("happywan"), catalog(perSecondUsd=None))]:
            get = Mock(side_effect=[models, prices])
            self.assertNotEqual(probe(get, routing_group="HappyWan")["price_scope"], "account_rate")
            self.assertEqual(get.call_count, 2)

    def test_uncertain_data_keeps_public_tariff(self):
        valid = tariff()
        for value in [None, {}, ValueError("private"), dict(valid, success=False), dict(valid, error="private"),
                      dict(valid, has_more=True), dict(valid, data=[valid["data"][0]]),
                      dict(valid, data=valid["data"] * 2), dict(valid, group_ratio={})]:
            self.check("HappyWan", value)
        for changes in [dict(ordinary_pricing=False), dict(enable_groups=["HappyWan"]),
                        dict(supported_endpoint_types="openai-video"), dict(model_price=0.05)]:
            rates = tariff()
            rates["data"][1].update(changes)
            self.check("HappyWan | Official", rates)
        for ratio in (0, True, "0.64", None, Decimal("NaN"), Decimal("1e-88"), Decimal("1e99")):
            rates = tariff()
            rates["group_ratio"]["HappyWan | Official"] = ratio
            self.check("HappyWan | Official", rates)
