"""Herkese açık tarife ve hesap kapsamı birbirinden bağımsız sentetik yanıtlarla sınanır."""
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, call

from backend.loopling_read import probe


def card():
    return dict(
        id="kling-4.5", object="model", type="video", input_modalities=["text", "image"],
        output_modalities=["video"], tasks=["generate"], available=True,
        availability=dict(resolutions={"480p": True, "1080p": True}),
        constraints=dict(resolutions=["480p", "1080p"], aspect_ratios=["16:9", "1:1"],
                         duration_seconds=dict(min=3, max=45)),
        pricing=dict(unit="second", usd_payg_per_second={"480p": 0.0295, "1080p": 0.1398},
                     ink_per_5_second_clip={"480p": 15, "1080p": 70},
                     ink_per_5_second_clip_with_video={"480p": 32}),
    )


def account():
    return dict(object="account", user_id="örnek", key=dict(id="örnek", name="özel"),
                ink=dict(balance=1), volume_tier=dict(multiplier=0.5))


class LooplingReadTests(TestCase):
    def check(self, model, me, *, access="authenticated", catalog="listed", price="0.15", reason="account_only"):
        get = Mock(side_effect=[model, me])
        result = probe(get)
        self.assertEqual(get.call_args_list, [
            call("/v1/models/kling-4.5", authenticated=False),
            call("/v1/me", authenticated=True),
        ])
        self.assertEqual(result, dict(access=access, catalog=catalog, price_usd=price,
                                      price_scope="public" if price else "unknown", reason=reason, allowed=False))

    def test_account_does_not_grant_model_access_or_override_the_public_price(self):
        self.check(card(), dict(account(), models=["kling-4.5"], allowed=True, price_usd="0.01"))
        model = card()
        model["pricing"]["usd_payg_per_second"]["480p"] = Decimal("0.0421")
        model["pricing"]["ink_per_5_second_clip"]["480p"] = 22
        self.check(model, account(), price="0.22")

    def test_unconfigured_denied_or_unreachable_account_keeps_public_price(self):
        for code in ("not_configured", "unauthorized", "unavailable", "invalid_response"):
            with self.subTest(code=code):
                self.check(card(), ValueError(code), access="denied" if code == "unauthorized" else "unverified",
                           reason=code)

    def test_account_errors_and_missing_fields_do_not_leak(self):
        for me in (ValueError("özel yanıt"), [], {}, dict(account(), object="model"),
                   dict(account(), user_id=" "), dict(account(), key=[]), dict(account(), key=dict(id=False)),
                   dict(account(), error="özel"), dict(account(), success=False)):
            with self.subTest(me=me):
                self.check(card(), me, access="unverified", reason="invalid_response")

    def test_missing_model_is_distinct_from_inconclusive_catalog(self):
        self.check(ValueError("not_found"), account(), catalog="missing", price=None, reason="model_missing")
        self.check(ValueError("unavailable"), account(), catalog="unknown", price=None, reason="unavailable")
        for model in (ValueError("özel yanıt"), None, [], {}, dict(card(), object="list"), dict(card(), type="image"),
                      dict(card(), id="kling-4.5-preview"), dict(card(), error={"message": "özel"})):
            with self.subTest(model=model):
                self.check(model, account(), catalog="unknown", price=None, reason="invalid_response")

    def test_price_requires_support_for_exact_text_pilot(self):
        for constraints in (None, dict(resolutions=["1080p"]), dict(aspect_ratios=["9:16"]),
                            dict(aspect_ratios="16:9"), dict(duration_seconds=dict(min=6, max=7)),
                            dict(duration_seconds=dict(min=3, max=4)), dict(duration_seconds=dict(min=True, max=5))):
            model = card()
            model["constraints"] = (model["constraints"] | constraints) if constraints else constraints
            self.check(model, account(), price=None, reason="pilot_unsupported")
        for fields in (dict(input_modalities=["image"]), dict(tasks=["edit"]), dict(input_modalities="text")):
            self.check(dict(card(), **fields), account(), price=None, reason="pilot_unsupported")

    def test_480p_availability_is_independent_of_account_and_tariff(self):
        for fields in (dict(available=False), dict(availability=dict(resolutions={"480p": False, "1080p": True}))):
            self.check(dict(card(), **fields), account(), reason="model_unavailable")
        for fields in (dict(available=1), dict(availability=None), dict(availability=dict(resolutions={"480p": 1}))):
            self.check(dict(card(), **fields), account(), price=None, reason="invalid_response")

    def test_missing_invalid_or_conflicting_prices_are_unknown(self):
        for field, values in (
            ("unit", ("image", None)),
            ("ink_per_5_second_clip", (None, {}, {"1080p": 70}, {"480p": 14}, {"480p": True}, {"480p": "15"})),
            ("usd_payg_per_second", ([], {}, {"480p": -1}, {"480p": 0}, {"480p": float("inf")},
                                      {"480p": Decimal("1e9999999")}, {"480p": Decimal("1e-9999999")},
                                      {"480p": float("nan")}, {"480p": "0.0295"}, {"480p": False})),
        ):
            for value in values:
                with self.subTest(field=field, value=value):
                    model = card()
                    model["pricing"][field] = value
                    self.check(model, account(), price=None, reason="price_unverified")


def tiered_card():
    model = card()
    model["pricing"]["volume_tiers"] = [
        dict(tier="standard", from_usd_topups_30d=0, list_multiplier=0.77,
             usd_payg_per_second={"480p": Decimal("0.0295")}),
    ]
    return model


class LooplingTierTests(TestCase):
    def setUp(self):
        self.me = dict(account(), volume_tier=dict(tier="standard", multiplier=Decimal("0.77")))

    def test_account_tier_matches_and_multiplier_is_already_included(self):
        result = probe(Mock(side_effect=[tiered_card(), self.me]))
        self.assertEqual(result, dict(access="authenticated", catalog="listed", price_usd="0.15",
                                      price_scope="account_rate", reason="account_rate", allowed=False))

    def test_missing_changed_or_ambiguous_tier_keeps_public_rate(self):
        for tier in [None, {}, [], dict(tier="another", multiplier=0.77),
                     *(dict(tier="standard", multiplier=m) for m in [0.75, "0.77", True, Decimal("NaN")])]:
            self.check(tiered_card(), dict(self.me, volume_tier=tier))
        for changes in [dict(tier="another"), dict(from_usd_topups_30d=False), dict(from_usd_topups_30d=1),
                        dict(list_multiplier=0.8), dict(usd_payg_per_second=None),
                        dict(usd_payg_per_second={"480p": 0.0294})]:
            model = tiered_card()
            model["pricing"]["volume_tiers"][0].update(changes)
            self.check(model, self.me)
        model = tiered_card()
        model["pricing"]["volume_tiers"] *= 2
        self.check(model, self.me)
        self.check(dict(tiered_card(), available=False), self.me, reason="model_unavailable")

    def check(self, model, me, *, reason="account_only"):
        self.assertEqual(probe(Mock(side_effect=[model, me])),
                         dict(access="authenticated", catalog="listed", price_usd="0.15",
                              price_scope="public", reason=reason, allowed=False))
