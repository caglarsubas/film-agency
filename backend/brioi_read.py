"""T02 için salt okunur GET sorguları. Hesap erişimi ve herkese açık fiyat bağımsızdır.

https://docs.brioi.com/english/2552252m0
https://brioi.com/en/docs/happywan/
"""

from decimal import Decimal, getcontext

_MODEL = "happywan"
_SECONDS = 5
_BUDGET = "HappyWan"
_GROUPS = (_BUDGET, "HappyWan | Official")


def _find(body: dict, key: str) -> dict | None:
    """Eksik, hatalı veya çelişkili listeden erişim sonucu çıkarma."""
    if (not isinstance(body, dict) or "error" in body or body.get("success", True) is not True
            or body.get("has_more", False) is not False or not isinstance(body.get(key), list)):
        raise ValueError("invalid_response")
    match = None
    for row in body[key]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
            raise ValueError("invalid_response")
        if row["id"] == _MODEL:
            if match is not None:
                raise ValueError("invalid_response")
            match = row
    return match


def _access(get) -> tuple[str, str | None]:
    try:
        body = get("/v1/models", authenticated=True)
        model = _find(body, "data")
        if body.get("object") != "list" or any(row.get("object") != "model" for row in body["data"]):
            raise ValueError("invalid_response")
    except ValueError as exc:
        code = str(exc)
        if code == "unauthorized":
            return "denied", "unauthorized"
        if code in ("not_configured", "unavailable"):
            return "unverified", code
        return "unverified", "invalid_response"
    return ("verified", None) if model else ("denied", "model_missing")


def _price(model: dict) -> str | None:
    """Standart 480p, 16:9, yalnız metin. Referans videosu sıfır saniye.

    Genel başlangıç tarifesidir. Anahtarın yönlendirme grubu değişebilir.
    """
    low, high = model.get("minSecondsAtStartingRate"), model.get("maxOutputSeconds")
    rates = model.get("perSecondUsd")
    protocols = model.get("supportedProtocols")
    if (model.get("category") != "video" or model.get("billing") != "per_second"
            or model.get("textOnlySupported", True) is not True
            or not isinstance(protocols, list) or "openai-video" not in protocols
            or type(low) is not int or type(high) is not int or not 0 < low <= _SECONDS <= high
            or not isinstance(rates, dict)):
        return None
    rate = rates.get("480p")
    if type(rate) not in (int, float, Decimal):
        return None
    usd = Decimal(str(rate)) if type(rate) is float else Decimal(rate)
    if not usd.is_finite() or usd <= 0:
        return None
    # Çarpımda yuvarlama ve aşırı üslerden sınırsız metin oluşmasını önle.
    if max(abs(usd.adjusted()), len(usd.as_tuple().digits)) >= getcontext().prec:
        return None
    return format(usd * _SECONDS, "f")


def _catalog(get) -> tuple[str, str | None]:
    try:
        body = get("/en/pricing/data.json", authenticated=False)
        model = _find(body, "models")
        if body.get("provider") != "Brioi" or body.get("schemaVersion") != "1.1":
            return "unknown", None
    except ValueError:
        return "unknown", None
    if not model:
        return "missing", None
    return "listed", _price(model)


def _amount(value) -> Decimal:
    if type(value) not in (Decimal, int, float):
        raise ValueError
    number = Decimal(str(value))
    if (not number.is_finite() or not 0 < number <= 100
            or number.as_tuple().exponent < -10):
        raise ValueError
    return number


def _group_price(get, group: str, public: str) -> str | None:
    # Grup anahtar oluşturulurken ayrı doğrulanır. Model listesi grubu bildirmez.
    try:
        body = get("/api/pricing", authenticated=False)
        if (type(body) is not dict or body.get("success") is not True or "error" in body
                or body.get("has_more", False) is not False or type(body.get("data")) is not list
                or type(body.get("group_ratio")) is not dict):
            return None
        rows = [r for r in body["data"] if type(r) is dict and r.get("model_name") == _MODEL]
        if len(rows) != 1:
            return None
        row = rows[0]
        groups, protocols = row.get("enable_groups"), row.get("supported_endpoint_types")
        if (type(groups) is not list or groups.count(group) != 1 or groups.count(_BUDGET) != 1
                or type(protocols) is not list or "openai-video" not in protocols
                or row.get("ordinary_pricing") is not True):
            return None
        # Güncel 480p taban tutarını ayrı genel katalogla çapraz doğrula.
        # Sağlayıcıdan gelen fiyat ifadeleri hiçbir zaman çalıştırılmaz.
        base = _amount(row["model_price"]) * _SECONDS
        ratios = body["group_ratio"]
        if base * _amount(ratios[_BUDGET]) != Decimal(public):
            return None
        total = (base * _amount(ratios[group])).normalize()
        if total.as_tuple().exponent < -12:
            return None
        return format(total, "f")
    except (ValueError, ArithmeticError, KeyError):
        return None


def probe(get, *, routing_group=None) -> dict:
    """Yalnız sabit sorguları kullan. Üretim ve harcama yetkisi verme."""
    access, reason = _access(get)
    catalog, price = _catalog(get)
    if access == "verified" and price and type(routing_group) is str and routing_group in _GROUPS:
        rate = _group_price(get, routing_group, price)
        if rate:
            return dict(access=access, catalog=catalog, price_usd=rate,
                        price_scope="account_rate", reason="account_rate", allowed=False)
    return dict(access=access, catalog=catalog, price_usd=price,
                price_scope="public" if price else "unknown",
                reason=reason or ("public_price" if price else "price_unverified"),
                allowed=False)
