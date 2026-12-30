"""T02 için iki ücretsiz GET. Hesap erişimi ve herkese açık fiyat bağımsızdır.

https://docs.brioi.com/english/2552252m0
https://brioi.com/en/docs/happywan/
"""

from decimal import Decimal, getcontext

_MODEL = "happywan"
_SECONDS = 5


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


def probe(get) -> dict:
    """Yalnız sabit sorguları kullan. Üretim ve harcama yetkisi verme."""
    access, reason = _access(get)
    catalog, price = _catalog(get)
    return dict(access=access, catalog=catalog, price_usd=price,
                price_scope="public" if price else "unknown",
                reason=reason or ("public_price" if price else "price_unverified"),
                allowed=False)
