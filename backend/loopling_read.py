"""Loopling metin pilotu için herkese açık tarife ve ayrı hesap kontrolü.

https://loopling.ai/developers/docs/get-model
https://loopling.ai/developers/docs/get-account
https://loopling.ai/developers/docs/billing
https://loopling.ai/developers/models/kling-4.5?tab=api
"""
from decimal import Decimal, ROUND_CEILING


def _read(get, path, *, authenticated):
    try:
        data = get(path, authenticated=authenticated)
    except ValueError as exc:
        # Sağlayıcıdan gelen serbest metin veya bağlantı bilgisi dışarı çıkmaz.
        code = str(exc)
        if code in ("not_configured", "unauthorized", "unavailable", "not_found"):
            return {}, code
        return {}, "invalid_response"
    if type(data) is not dict or data.get("error") is not None or data.get("success", True) is not True:
        return {}, "invalid_response"
    return data, None


def _account(get):
    data, error = _read(get, "/v1/me", authenticated=True)
    if error:
        return ("denied" if error == "unauthorized" else "unverified"), error, None
    key = data.get("key")
    if (data.get("object") != "account" or type(key) is not dict
            or not all(type(v) is str and v.strip() for v in (data.get("user_id"), key.get("id")))):
        return "unverified", "invalid_response", None
    # Bu uç yalnız hesabı ve anahtarı doğrular. Model yetkisini bildirmez.
    return "authenticated", "account_only", data.get("volume_tier")


def _pilot_supported(card):
    constraints = card.get("constraints")
    if type(constraints) is not dict:
        return False
    duration = constraints.get("duration_seconds")
    fields = ((card.get("input_modalities"), "text"), (card.get("tasks"), "generate"),
              (constraints.get("resolutions"), "480p"), (constraints.get("aspect_ratios"), "16:9"))
    return (all(type(items) is list and value in items for items, value in fields)
            and type(duration) is dict and type(duration.get("min")) is int
            and type(duration.get("max")) is int and 0 < duration["min"] <= 5 <= duration["max"])


def _price(pricing):
    # Beş saniye için yayımlanan sent tutarını referanssız saniye fiyatıyla karşılaştır.
    if type(pricing) is not dict or pricing.get("unit") != "second":
        return None
    clips = pricing.get("ink_per_5_second_clip")
    rates = pricing.get("usd_payg_per_second")
    if type(clips) is not dict or type(rates) is not dict:
        return None
    cents, rate = clips.get("480p"), rates.get("480p")
    if type(cents) is not int or cents <= 0 or type(rate) not in (int, float, Decimal):
        return None
    rate = Decimal(str(rate))
    if not rate.is_normal() or not 0 < rate <= cents:
        return None
    if (rate * 5 * 100).to_integral_value(ROUND_CEILING) != cents:
        return None
    return f"{cents // 100}.{cents % 100:02d}"


def _catalog(card, error):
    if error == "not_found":
        return "missing", None, "model_missing"
    if error:
        return "unknown", None, error
    if (card.get("id") != "kling-4.5" or card.get("object") != "model" or card.get("type") != "video"):
        return "unknown", None, "invalid_response"
    if not _pilot_supported(card):
        return "listed", None, "pilot_unsupported"
    availability = card.get("availability")
    resolutions = availability.get("resolutions") if type(availability) is dict else None
    if (type(resolutions) is not dict or type(resolutions.get("480p")) is not bool
            or type(card.get("available")) is not bool):
        return "listed", None, "invalid_response"
    price = _price(card.get("pricing"))
    if not card["available"] or not resolutions["480p"]:
        return "listed", price, "model_unavailable"
    return "listed", price, None if price else "price_unverified"


def _matches_tier(pricing, account_tier):
    # Standart tek tarife için anahtarın güncel hesap kademesini karşılaştır.
    # Katsayı zaten yayımlanan saniye ücretine yansıtılmıştır.
    tiers = pricing.get("volume_tiers")
    if (type(account_tier) is not dict or account_tier.get("tier") != "standard"
            or type(tiers) is not list or len(tiers) != 1 or type(tiers[0]) is not dict):
        return False
    tier = tiers[0]
    rates = tier.get("usd_payg_per_second")
    if (tier.get("tier") != "standard" or type(tier.get("from_usd_topups_30d")) is not int
            or tier["from_usd_topups_30d"] != 0 or type(rates) is not dict):
        return False
    def number(value):
        if type(value) not in (Decimal, int, float):
            return None
        decimal = Decimal(str(value))
        return decimal if decimal.is_normal() and decimal > 0 else None
    multiplier = number(tier.get("list_multiplier"))
    return (multiplier is not None and multiplier == number(account_tier.get("multiplier"))
            and number(rates.get("480p")) == number(pricing["usd_payg_per_second"]["480p"]))


def probe(get) -> dict:
    """Yalnız sabit GET yollarını kullanır. Hesap verisini ve üretim iznini taşımaz."""
    card, error = _read(get, "/v1/models/kling-4.5", authenticated=False)
    catalog, price, reason = _catalog(card, error)
    access, account_reason, tier = _account(get)
    if access == "authenticated" and price and not reason and _matches_tier(card["pricing"], tier):
        return dict(access=access, catalog=catalog, price_usd=price, price_scope="account_rate",
                    reason="account_rate", allowed=False)
    return dict(access=access, catalog=catalog, price_usd=price, price_scope="public" if price else "unknown",
                reason=reason or account_reason, allowed=False)
