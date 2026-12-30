"""M3 metin pilotu için çevrimdışı REST gövdesi ve sentetik yanıt çözümleyicisi.

https://docs.brioi.com/english/2556109m0
https://docs.brioi.com/english/2552252m0
https://docs.brioi.com/english/2552260m0
https://loopling.ai/developers/docs/create-video-generation
https://loopling.ai/developers/docs/get-video-generation
https://loopling.ai/developers/docs/idempotency

Çağıran katman sentetik girdiyi seçer ve rota ile deneme bağını doğrular.
Burada hesap, gönderim, yetki, ücret veya medya aktarımı işlemi yoktur.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class _Route:
    model: str
    operation: str
    prompt_limit: int
    id_prefix: str
    object_type: str
    states: dict[str, str]


# Kimlik önekleri ve boyut sınırı yerel kabul koşullarıdır.
_ROUTES = {
    "brioi": _Route("happywan", "POST /v1/videos", 20_000, "task_", "video",
                    dict(queued="sent", in_progress="running", completed="completed", failed="failed")),
    "loopling": _Route("kling-4.5", "POST /v1/video/generations", 22_000, "vgen_", "video.generation",
                       dict(queued="sent", running="running", succeeded="completed",
                            failed="failed", cancelled="failed")),
}


def _route(provider: str) -> _Route:
    if type(provider) is not str or provider not in _ROUTES:
        raise ValueError("Sağlayıcı metin pilotu kapsamında değil.")
    return _ROUTES[provider]


def encode(provider: str, prompt: str, seconds: int) -> dict:
    """Başlıklar hariç istek taslağı. Loopling tekrar anahtarı gövdeye girmez."""
    route = _route(provider)
    if type(seconds) is not int or seconds != 5:
        raise ValueError("Pilot süresi 5 saniye olmalı.")
    if (type(prompt) is not str or len(prompt) > route.prompt_limit or not prompt.strip()
            or re.search(r"[\x00\ud800-\udfff]", prompt)):
        raise ValueError("Pilot metni geçersiz.")
    payload = dict(model=route.model, prompt=prompt, duration=seconds, resolution="480p", aspect_ratio="16:9")
    return dict(transport="rest", operation=route.operation, payload=payload)


def _valid_job(route: _Route, job) -> bool:
    return (type(job) is str and len(job) <= 128
            and re.fullmatch(route.id_prefix + r"[A-Za-z0-9][A-Za-z0-9_-]*", job) is not None)


def status_request(provider: str, job: str) -> dict:
    """Durum için yalnız kimliği bilinen tek bir işe GET taslağı hazırla."""
    route = _route(provider)
    if not _valid_job(route, job):
        raise ValueError("Geçersiz sağlayıcı işi.")
    path = "/v1/videos/" if provider == "brioi" else "/v1/video/generations/"
    return dict(transport="rest", operation="GET " + path + job, payload=None)


def _has_result(provider: str, response: dict) -> bool:
    # Yalnız bağlantı varlığını denetle. Erişim ve dosya doğrulaması ayrıdır.
    container = response.get("metadata" if provider == "brioi" else "video")
    primary = container.get("url") if type(container) is dict else None
    fallback = response.get("result_url") if provider == "brioi" else None
    return any(type(url) is str and re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/\S+", url)
               for url in (primary, fallback))


def decode(provider: str, response: dict) -> dict:
    """Tek yanıtı kuyruk durumuna çevirir. Bilinmeyen iş veya sonuç uzlaştırma gerektirir."""
    route = _route(provider)
    result = dict(provider_job=None, status="uncertain", ambiguous=True, auto_retry=False)
    if type(response) is not dict:
        return result
    job = response.get("id")
    if (not _valid_job(route, job)
            or response.get("task_id", job) != job
            or response.get("model", route.model) != route.model
            or response.get("object", route.object_type) != route.object_type):
        return result
    # Bilinen işin kimliğini, durum belirsiz kalsa da uzlaştırma için koru.
    result["provider_job"] = job
    status = response.get("status")
    event = route.states.get(status) if type(status) is str else None
    if not event or (event != "failed" and response.get("error") is not None):
        return result
    if event == "completed" and not _has_result(provider, response):
        return result
    return dict(result, status=event, ambiguous=False)
