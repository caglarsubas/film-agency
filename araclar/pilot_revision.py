"""Prepare a private, unsigned v3 copy. No panel transport, decision or production authority."""
from copy import deepcopy
from html import escape
import json
import os
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile

from araclar import pilot_amendment, pilot_approval, pilot_brief, pilot_decision
from backend import db, draft_pilot, pilot_record, pilot_snapshot
from m3.contract import require


def build():
    source, _, display = pilot_decision._documents()
    pilot = draft_pilot.build_pilot()
    amendment = pilot_amendment.read(pilot, display)
    creative = pilot_approval._decision(pilot, display)
    require(amendment and amendment["creative_sha256"] == pilot_approval._digest(creative)
            and pilot_record._unsigned(source) and source["c"]["v"]["revision"] == "v2"
            and not source["c"]["queries"] and not source["c"]["sourceFile"]
            and pilot_record._same(source["t"]["checks"], {
                r["id"]: dict(answer=r["answer"], ref=r["ref"], ok=False) for r in display["decisions"]}),
            "Unverified pilot or open source questions")
    caps = creative["approved_caps_usd"]
    total = amendment["combined_cap_usd"]
    limits = (f"T01 yalnız Unlimited, sıfır kredi. T02 en çok {caps['brioi']} USD, "
              f"T03 en çok {caps['loopling']} USD. Toplam tavan {total} USD. Tavanlar arasında aktarım yok.")
    audio = ("Kling ses izi zorunludur. İzi kayda geçir, oynatmayı sessize al. "
             "Ses kullanımı ve teslimi kapsam dışı. Ses ayrıca onaylanmadan kullanılamaz.")
    routes = ("T01 Higgsfield Seedance 2.5 Unlimited MCP, T02 Brioi HappyWan Budget değişken fiyatlı REST, "
              "T03 Loopling Kling 4.5 özel anahtarlı MCP. Birer deneme. Tekrar ve rota değişimi yok.")
    # Keep the original record and its references intact. Do not import technical or delivery decisions.
    draft = deepcopy(source)
    c, t = draft["c"], draft["t"]
    c["note"] = (f"{display['work']} / {display['plan']} · v3 · Yerel inceleme taslağı. "
                 "v2 metni ve kadrajı korundu. Bütçe değişikliği incelemeye sunulacak. Eski izin taşınmaz.")
    c["v"].update(
        revision="v3", purpose="Tek sentetik metinle üç sağlayıcının görsel sürekliliğini stüdyo içinde karşılaştırmak.",
        authority="Proje sahibi bütçe sınırını kabul etti. Teknik ekip incelemeye hazırlar. Üretim ve teslim kapalı.",
        delivery="Yerel inceleme taslağı. Adayları tam boy ve 390 piksel genişliğinde karşılaştır. Yayın ve teslim yok.",
        method="Aynı İngilizce istemle ayrı ayrı beş saniyelik üç aday planlandı. Medya girdisi yok.",
        schedule=f"{limits} Üretim tarihi belirlenmedi. İnsan incelemesi, panel izni ve ayrı yönetmen kararı bekleniyor.",
        rights="Yalnız ortak sentetik metin önerildi. Kullanım koşullarını işlem öncesinde doğrula. Yayın ve teslim yok.",
        privacy="Kişisel veri, medya ve anahtar ekleme. Yerel arşivi bu Mac’te tut. Silme kararı proje sahibinde.",
        sound=audio, ai=routes)
    c["outputs"][0]["audio"] = audio
    c["reasons"]["audio"] = "Yalnız sessiz görsel karşılaştırma. Zorunlu kaynak sesinin kullanımı ve teslimi yok."
    checks = t["checks"]
    for key, answer in {
        "3.1": "v3 incelemesinde özgün istemi ve planı karşılaştır. Değişiklikleri proje sahibine bildir.",
        "10.1": audio, "12.3": routes,
        "13.1": "Proje sahibi bütçe değişikliğini kabul etti. Çekim, harcama ve teslim için ayrı kararlar bekleniyor.",
        "13.2": f"{limits} Mevcut harcama yetkisi sıfır. Her çekimden önce fiyat, kalan kota ve erişimi doğrula.",
        "14.1": "Yalnız ortak sentetik metin planlandı. Dış işleme ve kullanım koşullarını ayrıca doğrula.",
        "15.4": "Olası adayların özgün dosyasını, sürümünü ve bulgularını ayrı tut. Saklama süresini proje sahibi seçer.",
        "16.1": "v3 ortak istemi korunur. Açık soruları proje sahibine sun. Yanıt almadan kapatma.",
        "16.2": "v3 yeniden incelenmeli. Panel izni ve her işlem için güncel yönetmen kararı olmadan deneme başlatma.",
    }.items():
        checks[key]["answer"] = answer
    for row in [*checks.values(), t["plans"][0]]:
        row["ref"] = row["ref"].replace(" v2", " v3", 1)
    draft["t"] = dict(checks=checks, plans=t["plans"], reviewer="", reason="", blocks="", release=None)
    draft["out"] = dict(checks={}, items={}, who="", ref="", issue="", release=None)
    return draft


def _comparison(source, draft, digest):
    """Private reading copy with no controls or external resources."""
    old = source["t"]["checks"]
    checks = draft["t"]["checks"]
    current = draft["c"]["v"]
    titles = {r["id"]: r["title"] for r in db.RULES}
    changed = []
    kept = []
    for key, row in checks.items():
        prior = old[key]["answer"]
        if prior == row["answer"]:
            kept.append(f'<li><strong>{escape(key)}</strong><p>{escape(prior)}</p></li>')
            continue
        changed.append(f"""<section><h2>{escape(key)} · {escape(titles[key])}</h2>
<div class="grid"><article><small>v2 · Current panel</small><p lang="tr">{escape(prior)}</p></article>
<article><small class="accent">v3 · Proposed</small><p lang="tr">{escape(row['answer'])}</p>
<code>{escape(row['ref'])}</code></article></div></section>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pilot_brief._STYLE_HASH}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ferry pier · Proposed review v3</title><style>{pilot_brief._STYLE}</style></head>
<body><main><header><strong>Pictal Studio</strong><small>Private · Pre-production Review</small></header>
<h1>Ferry pier · v2 to v3</h1>
<aside><h3 class="accent">Unsigned local draft · Production on hold</h3>
<p>The budget amendment has been approved for this pilot. The panel still holds v2.
No submission, release or permission to spend. The director retains the final decision.</p>
<p lang="tr">{escape(current['schedule'])}</p></aside>
<section><small>Shared prompt · Unchanged</small><blockquote>{escape(current['source'])}</blockquote>
<p>{len(changed)} proposed answer changes · {len(kept)} answers retained.
All {len(checks)} answers require human review. Source wording is shown in Turkish.</p></section>
{''.join(changed)}
<section><details><summary>{len(kept)} unchanged answers</summary><ol lang="tr">{''.join(kept)}</ol></details></section>
<footer>Unsigned v3 JSON · SHA-256<code>{digest}</code></footer></main></body></html>""".encode("utf-8")


def _publish(path, raw):
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(raw)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
                and info.st_size == len(raw) and f.read(len(raw) + 1) == raw, "Conflicting private file")


def prepare(*, write=False):
    draft = build()
    raw = draft_pilot.request_bytes(draft)
    result = subprocess.run(["node", "kurallar/kontrol.js", "cekim", "-"], input=raw, capture_output=True,
                            cwd=db.ROOT, timeout=15)
    report = json.loads(result.stdout)
    check = report["localCheck"]
    require(result.returncode == 2 and report["revision"] == "v3" and report["allowed"] is False
            and report["code"] == "BLOCKED" and not any(check[k] for k in ("okClient", "canSign", "shoot", "done"))
            and not check["unresolved"] and set(check["active"]) == set(draft["t"]["checks"])
            and not check["missing"] and not draft["c"]["queries"]
            and {p["key"] for p in check["problems"]} == {"confirm", "reviewer", "reason",
                                                         *("r"+r for r in check["active"])}, "Review scope changed")
    digest = pilot_approval._digest(draft)
    if write:
        path = pilot_approval._folder() / (digest + ".v3.json")
        source, _, _ = pilot_decision._documents()
        require(pilot_record._same(build(), draft), "Updated draft")
        _publish(path, raw)
        _publish(path.with_suffix(".html"), _comparison(source, draft, digest))
    return dict(draft_sha256=digest, revision="v3", local_check="BLOCKED", active=len(check["active"]),
                excluded=len(check["excluded"]), questions=len(draft["c"]["queries"]), requires_director=True,
                submitted=False, allowed=False, max_live_spend_usd="0")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] in (["--check"], ["--write"]) and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1",
                "Host only")
        print(json.dumps(prepare(write=sys.argv[1] == "--write")))
    except (*pilot_snapshot.INVALID, subprocess.SubprocessError):
        raise SystemExit("Unverified local revision. No release.") from None
