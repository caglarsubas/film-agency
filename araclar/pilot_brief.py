"""Self-contained, read-only projection of the validated local pilot snapshot."""
from base64 import b64encode
from decimal import Decimal
from hashlib import sha256
from html import escape


_STYLE = """
:root{color-scheme:dark;--gold:#d5ad6a;--line:#494f51;--muted:#bdc4c4}
*{box-sizing:border-box}
body{margin:0;background:#141618;color:#fbf8f7;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1120px;padding:0 clamp(18px,5vw,64px) 48px;margin:auto}
header,.bar{display:flex;gap:12px;align-items:baseline;justify-content:space-between;flex-wrap:wrap}
header{padding:22px 0;border-bottom:1px solid var(--line)}
header strong{font-size:20px;letter-spacing:-.04em}
small,code,dt{font:13px/1.6 ui-monospace,monospace;color:var(--muted)}
small,dt{font-size:12px;text-transform:uppercase;letter-spacing:.075em}
h1{font:normal clamp(39px,6vw,70px)/1.08 Georgia,serif;letter-spacing:-.045em;margin:28px 0 12px}
h2,h3{font-weight:550;letter-spacing:-.025em;margin:0 0 10px;line-height:1.25}
h2{font-size:24px}h3{font-size:19px;margin-top:4px}
section,footer{border-top:1px solid var(--line);margin-top:26px;padding-top:24px}
p,dd{margin:6px 0 12px}p,li{max-width:78ch}ul{padding-left:1.15em}li{margin:8px 0}
a,summary,.accent,header strong{color:var(--gold)}
a{display:inline-block;text-underline-offset:4px}summary{cursor:pointer;padding:9px 0}
:focus-visible{outline:2px solid var(--gold);outline-offset:3px}
.grid{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(min(100%,255px),1fr))}
.grid>*{min-width:0}article,aside{background:#1e2123;padding:18px;border-radius:6px}
aside{border-left:3px solid var(--gold);margin-top:20px}
article{display:flex;flex-direction:column;font-size:15px}article details{margin-top:auto}
dl{margin:8px 0}code{display:block;overflow-wrap:anywhere}
blockquote{margin:12px 0;font:21px/1.5 Georgia,serif;white-space:pre-wrap}
.muted,footer{color:var(--muted);font-size:14px}
.amount{font:normal 27px/1.3 ui-monospace,monospace}
li::marker{color:var(--gold)}ol{padding-left:1.8em}ol li{border-top:1px solid var(--line);padding:14px 0}
@media(max-width:640px){.grid{grid-template-columns:1fr}header{gap:4px}blockquote{font-size:19px}}
@media print{body,article,aside{background:white;color:black}*{--line:#aaa;--gold:#653f0b;--muted:#333}
article,li,aside{break-inside:avoid}a{display:none}}
"""
_STYLE_HASH = b64encode(sha256(_STYLE.encode()).digest()).decode()
_LABELS = {
    "unlimited": "Unlimited coverage", "model_list": "Account model list",
    "catalog_key": "Authenticated key and model card", "zero_credit_quote": "Zero-credit quote",
    "account_rate": "Account rate", "public_estimate": "Public estimate matched to account rate",
    "not_applicable": "Not applicable", "insufficient": "Insufficient", "unverified": "Unverified",
}
_NOTES = {
    "higgsfield": "Unlimited only. Keep credit use and fallback off. Capacity may change.",
    "brioi": "HappyWan · Budget group checked manually. This tier does not verify model origin.",
    "loopling": "Kling generates audio. Record its presence, mute playback and keep the track out of use and delivery until separately authorized.",
}


def _text(value):
    return escape(str(value), quote=True)


def _usd(value):
    return "Unverified" if value is None else "$" + _text(value)


def _take(n, item, director, packet):
    provider = item["provider"]
    price = "0 credits" if item["quote"] == "zero_credit_quote" else _usd(item["price_usd"])
    room = "Not applicable" if provider == "higgsfield" else _usd(item["required_headroom_usd"])
    label = _LABELS[item["limit"]]
    if director and provider != "higgsfield":
        cap = director["approved_caps_usd"][provider]
        amount = _usd(cap)
        status = "Verified in console" if director["console_match"] else label
        if Decimal(item["required_headroom_usd"]) > Decimal(cap):
            status = "Exceeds approved cap"
        label = f"{amount} approved · {status}"
    method = "MCP" if provider == "higgsfield" else "REST"
    evidence = _LABELS[item["quote"]]
    digest_label, digest = "Request SHA-256", item["request_sha256"]
    if provider == "loopling" and (route := packet.get("loopling_route")):
        method = "MCP"
        price = room = _usd(packet["loopling_mcp"]["price_usd"])
        evidence = "Single-clip quote · dedicated pilot key"
        digest_label, digest = "Quote settings SHA-256", route["settings_sha256"]
        if not route["within_cap"]:
            label = f"{amount} approved · Exceeds approved cap"
    return f"""<article><small>T{n:02d} · {_text(provider.capitalize())} · {method}</small>
<h3>{_text(item['model'])}</h3><div class="amount">{price}</div>
<dl><dt>Access evidence</dt><dd>{_LABELS[item['access']]}</dd>
<dt>Price evidence</dt><dd>{evidence}</dd>
<dt>Key headroom needed</dt><dd>{room}</dd>
<dt>Key cap</dt><dd class="accent">{label}</dd></dl>
<p class="muted">{_NOTES[provider]}</p>
<details><summary>{digest_label}</summary><code>{_text(digest)}</code></details></article>"""


def _brioi(packet):
    terms = packet.get("brioi_terms")
    if not terms:
        return """<strong>Brioi · Firm price pending</strong><br>
The public estimate matches the account rate. The estimate guard does not guarantee the final charge."""
    cap = _usd(packet["director"]["approved_caps_usd"]["brioi"])
    return f"""<strong>Brioi · Live rate only</strong><br>
Support confirmed there is no price lock. The current calculation is
{_usd(terms["base_usd_per_second"])}/s × {_text(terms["group_multiplier"])} × 5 seconds.
The dedicated key routes only to HappyWan Budget. Its full {cap} quota was available at the check.
Support says the key rejects charges above the remaining quota before execution.
The worker still requires a binding price. A capped route would need a separate decision."""


def _pricing(packet):
    quote = packet.get("loopling_mcp")
    extra = "</p><p>" + _brioi(packet) if packet.get("brioi_terms") else ""
    if not quote:
        return "The paid routes have no binding transaction quotes. Key limits do not authorize spending." + extra
    price = _usd(quote["price_usd"])
    end = _text(quote["expires_at"])
    if route := packet.get("loopling_route"):
        if not route["within_cap"]:
            status = "Over the approved limit. Submission blocked."
        elif not route["rate_match"]:
            status = "Quote differs from the account rate. Recheck pricing."
        elif not packet["director"]["console_match"]:
            status = "Check the key limits in both consoles again."
        else:
            status = "Matches the account rate and fits the verified key limit."
        return f"""<strong>Loopling MCP · {price} for one clip with audio</strong><br>
{status} Quoted until <time>{end}</time> or an earlier price change.
No funds were reserved. The worker needs a fresh quote and a separate director decision.
No automatic retry or REST fallback.</p>
<p>{_brioi(packet)}"""
    return f"""<strong>Loopling MCP · {price} for one clip with audio</strong><br>
Kling 4.5 · 5 s · 480p · 16:9. Quoted until <time>{end}</time> or an earlier price change.
This offer uses the Playground key. The REST key limit above does not apply.
A fresh quote is required before use. No funds were reserved.</p>
<p><strong>REST submission remains blocked</strong><br>
Loopling accepts this quote only through MCP. Brioi checks the public estimate and settles on usage.
Neither REST submission has a binding price. Key limits do not authorize spending.{extra}"""


def _policy_section(items, caps):
    checks = {
        "higgsfield": ("MCP", "Zero credits only", "Recheck Unlimited for this exact clip. Keep paid fallback off."),
        "brioi": ("REST", _usd(caps["brioi"]), "HappyWan Budget only. No price lock. Check the unused quota "
                  "and current rate for this key before approval and again before submission."),
        "loopling": ("MCP", _usd(caps["loopling"]), "Get a new one-clip quote on the dedicated key. "
                     "Keep audio muted. Do not switch to REST."),
    }
    cards = []
    for n, item in enumerate(items, 1):
        name = item["provider"]
        method, amount, detail = checks[name]
        cards.append(f"""<article><small>T{n:02d} · {_text(name.capitalize())} · {method}</small>
<h3>{_text(item["model"])}</h3><div class="amount">{amount}</div>
<p class="muted">{detail}</p></article>""")
    total = _usd(sum(Decimal(x) for x in caps.values()))
    return f"""<section><small>02 · Pricing policy only</small><h2>Approved limits · {total} combined</h2>
<p>These limits show your prior decision. Current prices, balances and access require new checks.</p>
<div class="grid">{"".join(cards)}</div>
<aside><h3>Decision pending · Brioi</h3>
<p>Keep the fixed-price requirement and hold this take, or accept a variable price up to {_usd(caps["brioi"])}
for one Budget take. Brioi may charge more than its estimate within this limit.</p>
<p>Under the proposed policy, any change in routing, rate or available quota stops the submission.
A failed or refunded take cannot trigger another attempt.</p>
<p class="accent">This choice alone cannot start a job. The panel must release the shot and the director
must approve each take against fresh evidence.</p></aside></section>"""


def _provider_section(packet):
    prep = packet["preparation"]
    director = packet.get("director")
    if packet.get("purpose") == "review_only":
        return _policy_section(prep["items"], director["approved_caps_usd"])
    route = packet.get("loopling_route")
    consistent = not route or route["rate_match"]
    total = _usd(prep["total_usd"]) if consistent else "Recheck pricing"
    headroom = _usd(prep["headroom_usd"]) if consistent else "Recheck pricing"
    takes = "".join(_take(i, item, director, packet) for i, item in enumerate(prep["items"], 1))
    return f"""<section><small>02 · Provider evidence</small><h2>Three proposed takes</h2>
<div class="grid">{takes}</div>
<aside><div class="bar"><strong>Indicative total (USD) · {total}</strong>
<strong>Combined key headroom · {headroom}</strong></div>
<p class="muted">Each paid key needs its own headroom, rounded up to the next cent before addition.</p><p>{_pricing(packet)}</p>
<p>Obtain firm prices for the selected submission methods. Recheck Unlimited, key limits and the panel release.
The director must separately authorize the three takes and the total spend.</p></aside></section>"""


def render(packet: dict) -> str:
    """Render a fixed snapshot without reading a clock, fetching resources or recording decisions."""
    prep, review = packet["preparation"], packet["review"]
    director = packet.get("director")
    heading = "Creative review pending"
    note = "Review the shot, common prompt and comparison criteria."
    if director:
        heading = "Creative brief approved"
        note = f"Recorded {_text(director['recorded_at'])}. Pre-production Review still awaits a human decision."
    providers = _provider_section(packet)
    proposals = "".join(
        f"""<li><strong>{_text(row['id'])} · {_text(row['title'])}</strong>
<p>{_text(row['answer'])}</p><code>{_text(row['ref'])}</code></li>"""
        for row in review["decisions"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; form-action 'none'; object-src 'none'">
<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ferry pier pilot · Pictal Studio</title><style>{_STYLE}</style></head>
<body><main><header><strong>Pictal Studio</strong><small>Private · Offline snapshot</small></header>
<h1>Ferry pier pilot</h1>
<div class="bar"><small>{_text(prep['work'])} / {_text(prep['plan'])} / {_text(prep['revision'])}</small>
<span>5 s · Text only · 16:9 · 480p</span></div>
<aside><div class="grid"><div><h3>{heading}</h3>
{note}
<a href="http://127.0.0.1:8777/#work=demo-D01-S04" rel="noreferrer">Open Studio review</a></div>
<div><h3 class="accent">Production on hold</h3>The panel reports no release.
No video jobs submitted. Authorized spend $0.</div></div></aside>
<p class="muted">Checked (UTC) <time>{_text(packet['checked_at'])}</time> ·
Expires (UTC) <time>{_text(packet['expires_at'])}</time><br>
This snapshot does not refresh. Recheck all evidence after expiry and before any live request.</p>
<section><div class="grid"><div><small>01 · Shared prompt</small><blockquote>{_text(review['prompt'])}</blockquote></div>
<div><h2>Compare the picture muted</h2><p>One take per provider. No retries or substitutions.</p>
<ul><li>Watch the full shot. Check a fixed wide camera, uninterrupted framing and daylight.</li>
<li>Follow the same passenger in the blue coat. Both shoes stay visible and still behind the yellow line.</li>
<li>Check that the right hand holds the red ticket through the lift and return.</li>
<li>Track the white ferry moving steadily left to right behind the passenger. Check for text or logos.</li></ul>
<p class="muted">Log frame numbers and timestamps for breaks in contact, identity, motion or continuity.</p></div></div>
<a href="http://127.0.0.1:8777/#pilot-rehearsal" rel="noreferrer">Open local timing patterns · Rehearsal only</a></section>
{providers}
<section><small>03 · Creative record</small><details>
<summary>{len(review['decisions'])} proposals for human review · {_text(review['excluded'])} criteria excluded</summary>
<p>The document passed with zero unresolved issues. These proposed answers remain unsigned. Review the declaration, decisions and sources in Pre-production Review.</p>
<ol lang="tr">{proposals}</ol></details></section>
<footer>Brief SHA-256 · Document scope only<code>{_text(packet['brief_sha256'])}</code></footer>
</main></body></html>"""
