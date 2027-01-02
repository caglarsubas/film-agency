"""Human reading aid for the exact, unsigned v3 record. No actions or external resources."""
from html import escape
import re

from backend import db, pilot_scope
from m3.contract import require


def _value(draft, ref):
    # Resolve only the explicit production fields. Never evaluate a reference as an expression.
    require(re.fullmatch(r"c\.note|(?:c\.v|c\.(?:cast|outputs|places|props|scenes)\.0|t\.plans\.0)\.[a-zA-Z]+",
                         ref), "Unexpected source field")
    value = draft
    for part in ref.split("."):
        value = value[0] if part == "0" else value[part]
    require(type(value) is str and value.strip(), "Missing source text")
    return value


def collect(original, review, draft):
    """Keep all private text inside the local reading copy, outside the JSON checklist."""
    old = {r["id"]: r["answer"] for r in original["decisions"]}
    sources, changes = {}, {}
    for row in review["decisions"]:
        key = row["id"]
        prefix, *refs = row["ref"].split(" · ")
        require(prefix == f"{review['plan']} v3" and refs and key not in sources, "Unmatched reference")
        sources[key] = [(ref, _value(draft, ref)) for ref in refs]
        if old[key] != row["answer"]:
            changes[key] = old[key]
    require(set(sources) == pilot_scope.ACTIVE, "Incomplete review")
    excluded = []
    for rule in db.RULES:
        if rule["id"] in sources:
            continue
        flag = rule["when"]
        reason = draft["c"]["reasons"][flag]
        require(draft["c"]["flags"][flag] is False and type(reason) is str and reason.strip(),
                "Missing exclusion reason")
        excluded.append(dict(id=rule["id"], title=rule["title"], reason=reason))
    require(len(excluded) == review["excluded"], "Changed exclusions")
    return dict(sources=sources, changes=changes, exclusions=excluded,
                title=draft["c"]["v"]["title"], plan=draft["t"]["plans"][0])


def directions(guide):
    plan = guide["plan"]
    return f"""<section id="guide"><small>Pre-production Review · {escape(guide['title'])}</small>
<h2>What the panel asks you to confirm</h2>
<p>Open the submitted record under <b lang="tr">Oturum başvuruları</b>. Check the work code above and
<b lang="tr">3. başvuru · v3</b>. Use the <b lang="tr">Tek seferde onay</b> section.
The separate <b lang="tr">Yerel form</b> and its progress counter belong to a local draft.</p>
<ul><li>Expand <b lang="tr">Kararları ve kaynakları incele (70)</b>. In
<b lang="tr">Proje beyanı ve planlar</b>, check <b lang="tr">Plan (1)</b> for
{escape(plan['scene'])} / {escape(plan['id'])}, the project information and the declared scope.</li>
<li>Read all 16 groups of decisions and sources, including the unchanged answers.
Check <b lang="tr">Kapsam dışı gerekçeleri (15)</b> separately.</li>
<li>Confirm that you have the authority to sign and that no risk or required permission remains open.
If anything is uncertain, leave the decision unsigned. Use <b lang="tr">Soru bırak</b> to raise a question.</li></ul>
<aside><h3>Before you sign</h3>
<p><b>14.1 · External processing.</b> The draft defers checking usage terms.
Confirm that the shared synthetic text may go to all three providers for this internal comparison.
No media or credentials are part of the prompt. Review how each service and its upstream
providers may retain or reuse the text and results. Keep training and fine-tuning outside this pilot.
If those conditions are unresolved, leave the panel unsigned.</p>
<p><b>14.3 and 15.4 · Archive.</b> The project owner decides retention and deletion at closeout.
Keep the originals, revisions and findings separate on this Mac.</p>
<p><b>10.1 · Sound.</b> Kling includes audio. Compare the picture muted. Audio use and delivery
remain outside this review.</p>
<p><b>13.2 and 16.2 · Authority.</b> The limits apply separately. The only panel action is
<b lang="tr">70 maddeyi onayla ve oturumlara aç</b>. Select it only after verifying the declaration.
It opens this work to connected sessions. It does not start a take, authorize spending or approve delivery.</p></aside>
<p><a href="#changes">Changed answers</a> · <a href="#decisions">All decisions and sources</a> ·
<a href="#exclusions">Exclusion reasons</a></p>
<details><summary>Submitted plan and timing</summary>
<div lang="tr">{''.join(f'<p><b>{label}</b> · {escape(plan[key])}</p>' for key, label in
    [('action', 'Eylem'), ('camera', 'Kamera'), ('start', 'Başlangıç'), ('delta', 'Hareket'), ('end', 'Bitiş')])}</div>
</details></section>"""


def review_sections(guide, rows):
    old, sources, exclusions = guide["changes"], guide["sources"], guide["exclusions"]
    comparisons, decisions = [], []
    for row in rows:
        key = row["id"]
        name = f'{escape(key)} · {escape(row["title"])}'
        answer = escape(row["answer"])
        if key in old:
            comparisons.append(f"""<details><summary lang="tr">{name}</summary>
<div class="grid"><div><small>v2 · Archived</small><p lang="tr">{escape(old[key])}</p></div>
<div><small>v3 · Submitted</small><p lang="tr">{answer}</p></div></div></details>""")
        fields = ''.join(f'<dt>{escape(ref)}</dt><dd>{escape(value)}</dd>' for ref, value in sources[key])
        tag = '<small lang="en">Updated in v3</small>' if key in old else ''
        decisions.append(f"""<li><strong>{name}</strong> {tag}<p>{answer}</p><code>{escape(row["ref"])}</code>
<details><summary lang="en">View source fields ({len(sources[key])})</summary><dl>{fields}</dl></details></li>""")
    reasons = "".join(f'<li><b>{escape(r["id"])} · {escape(r["title"])}</b><p>{escape(r["reason"])}</p></li>'
                      for r in exclusions)
    return f"""<section id="changes"><small>03 · Revision history</small>
<h2>{len(old)} changed answers · {len(rows)-len(old)} unchanged</h2>
<p>Compare the wording with the archive. Only v3 is under review.</p>{''.join(comparisons)}</section>
<section id="decisions"><small>04 · Pre-production Review</small>
<h2>{len(rows)} proposals for human review</h2>
<p>The document passed with zero unresolved issues. All proposed answers remain unsigned.
The {sum(map(len, sources.values()))} source references below point to populated fields.
Check each claim against its source.</p>
<ol lang="tr">{''.join(decisions)}</ol></section>
<section id="exclusions"><small>05 · Scope</small><h2>{len(exclusions)} criteria excluded</h2>
<p lang="tr">Kapsam dışı gerekçeleri</p><ul lang="tr">{reasons}</ul>
<a href="#guide">Back to the panel instructions</a></section>"""
