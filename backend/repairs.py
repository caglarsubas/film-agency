"""Transfer curated lessons between edits. No raw sessions, generation transport or approvals."""
from hashlib import sha256
import json
import os
import stat
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend import db, director, library, repair_agents, repair_corrections, repair_coverage, semantic
from backend.continuity import ReviewKey

router = APIRouter(prefix="/api/v1/repair-plans")
Route = Literal["inspect", "edit", "alternate", "regenerate"]
Frame = Annotated[int, Field(strict=True, ge=0, le=2147483647)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600, pattern=r"^[^\x00]+$")]
BASE = dict(version=1, allowed=False, network=False, submissions=0)


def _conflict():
    raise HTTPException(409, "Review evidence changed or unavailable. Reload the local plan.")


class Scope(library.Record):
    project: library.Slug
    work: library.Slug
    clip: library.Slug
    review_key: ReviewKey


class Lesson(Scope):
    id: library.Slug
    tag: library.Slug
    frame: Frame
    title: Text
    source: Text
    feedback: Text
    fix: Text
    outcome: Text
    rule: Text
    number: int | None = Field(default=None, gt=0, le=999999)
    decision_key: Annotated[str, Field(pattern=r"^[0-9a-f]{24}$")] | None = None

    @model_validator(mode="after")
    def decision(self):
        if (self.number is None) != (self.decision_key is None):
            raise ValueError("Incomplete evidence")
        return self


class Plan(library.Record):
    id: library.Slug
    marker: Frame
    start: Frame
    end_exclusive: Frame
    title: Text
    focus: Text
    route: Route
    reason: Text
    preserve: Text
    change: Text
    check: Text
    tags: list[library.Slug] = Field(min_length=1, max_length=12)
    take_plan: library.ShotCode | None
    brief_version: int = Field(gt=0)
    review_only: bool = False

    @model_validator(mode="after")
    def bounds(self):
        if not self.marker <= self.start < self.end_exclusive or len(set(self.tags)) != len(self.tags):
            raise ValueError("Invalid repair range")
        if self.review_only and self.route == 'regenerate':
            raise ValueError('Review must precede correction')
        return self


class ScriptShot(library.Record):
    code: library.ShotCode
    start: Frame
    end_exclusive: Frame
    action: Text


class Assessment(library.Record):
    result: Literal["aligned", "different", "partial", "decision"]
    expected: Text
    observed: Text
    next_step: Text
    # Always guide frames, including context on the far side of a cut.
    points: list[Frame] = Field(min_length=1, max_length=16)


class Binding(library.Record):
    id: library.Slug
    codes: list[library.ShotCode] = Field(min_length=1, max_length=100)
    assessment: Assessment | None = None


class Edition(library.Record):
    revision: Text
    attempt: int = Field(gt=0)
    source_digest: ReviewKey
    fps: float = Field(gt=0, le=1000)
    frames: int = Field(gt=0)
    shots: list[ScriptShot] = Field(min_length=1, max_length=500)
    bindings: list[Binding] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def timeline(self):
        order = {s.code: i for i, s in enumerate(self.shots)}
        if len(order) != len(self.shots):
            raise ValueError("Duplicate shot code")
        stop = 0
        for shot in self.shots:
            if shot.start != stop or shot.end_exclusive <= shot.start:
                raise ValueError("Invalid script range")
            stop = shot.end_exclusive
        if stop != self.frames:
            raise ValueError("Incomplete script clock")
        library.unique(self.bindings)
        for item in self.bindings:
            if not order.keys() >= set(item.codes) or sorted(set(item.codes), key=order.get) != item.codes:
                raise ValueError("Unknown, duplicated or unordered shot")
        return self

    def project_plan(self, binding, plan_key):
        # A shot can move, span multiple guide ranges or lack coverage altogether.
        # Only an explicit mapping identifies it. Never infer by frame ratio.
        selected = set(binding.codes)
        result = dict(revision=self.revision, attempt=self.attempt, fps=self.fps, frames=self.frames,
                      shots=[s.model_dump() for s in self.shots if s.code in selected],
                      assessment=binding.assessment.model_dump() if binding.assessment else None)
        return dict(result, key=_digest([plan_key, self.source_digest, result]))


class Work(Scope):
    plans: list[Plan] = Field(min_length=1, max_length=200)
    edition: Edition | None = None

    def bindings(self, work, clip):
        if self.edition is None:
            return {}
        links = {b.id: b for b in self.edition.bindings}
        if self.edition.revision != work.revision or links.keys() != {p.id for p in self.plans}:
            _conflict()
        for p in self.plans:
            check = links[p.id].assessment
            if check and (check.points != sorted(set(check.points)) or check.points[-1] >= clip.frames
                          or not any(p.start <= f < p.end_exclusive for f in check.points)):
                _conflict()
        return links


class Pack(library.Record):
    version: Literal[1]
    lessons: list[Lesson] = Field(min_length=1, max_length=100)
    works: list[Work] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        library.unique(self.lessons)
        if len({(w.project, w.work) for w in self.works}) != len(self.works):
            raise ValueError("Duplicate work")
        tags = {lesson.tag for lesson in self.lessons}
        for work in self.works:
            library.unique(work.plans)
            stop = 0
            for plan in work.plans:
                if plan.start < stop or not tags.issuperset(plan.tags):
                    raise ValueError("Unbound or overlapping plan")
                stop = plan.end_exclusive
        return self


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: library.Slug
    work: library.Slug
    plan: library.Slug
    key: ReviewKey
    brief_key: ReviewKey | None = None
    base_version: int = Field(strict=True, ge=0, lt=100)
    request_id: UUID
    frame: Frame
    note: Text


class Feedback(Change):
    kind: Literal["feedback"]
    route: Route


class Recheck(Change):
    kind: Literal["recheck"]
    outcome: Literal["improved", "regressed", "inconclusive"]
    take_id: library.Slug
    take_key: ReviewKey
    take_frame: Frame
    adjacent: bool = Field(strict=True)
    preserved: bool = Field(strict=True)

    @model_validator(mode="after")
    def context(self):
        if self.outcome == "improved" and not (self.adjacent and self.preserved):
            raise ValueError("Both joins and protected details need review")
        return self


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError
    return value


def _private(root, name, model):
    if not root:
        return None
    path = root / "reviews" / name
    if not path.exists() and not path.is_symlink():
        return None
    if path.resolve(strict=True) != path:
        _conflict()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fp:
        info = os.fstat(fp.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 2_000_000:
            _conflict()
        data = fp.read(2_000_001)
        if len(data) != info.st_size:
            _conflict()
    return model.model_validate(json.loads(data.decode(), object_pairs_hook=_unique))


def _scope(root, projects, item):
    project = library.select(projects, item.project)
    work = library.select(project.works, item.work)
    clip = library.select(work.clips, item.clip)
    if (clip.group not in ("cut", "mix") or len(clip.markers) < 2
            or library.review_key(project.id, work, clip) != item.review_key):
        _conflict()
    library.verified_media(root, clip.source)
    return project, work, clip


def _lessons(root, projects, pack, target, session):
    tags = {tag for p in target.plans for tag in p.tags}
    lessons = [lesson for lesson in pack.lessons if lesson.tag in tags]
    decisions = {}
    if any(lesson.number is not None for lesson in lessons):
        # Use the same media-, frame- and recommendation-bound verdicts as the director board.
        cases = director.comparisons(session)["cases"]
        signed = {(r["number"], r["id"], r["project"]) for r in cases
                  if r.get("decision", {}).get("status") == "accepted"
                  and r["decision"].get("number") == r["number"]}
        decisions = {(c.number, c.project): c.key for c in director.board_at(root / "collected").cases
                     if (c.number, c.id, c.project) in signed}
    for lesson in lessons:
        _, _, source = _scope(root, projects, lesson)
        if (lesson.frame >= source.frames or
                lesson.number is not None and decisions.get((lesson.number, lesson.project)) != lesson.decision_key):
            _conflict()
    return lessons


def _takes(root, project, work, plans, voices):
    ids = {p.take_plan for p in plans if p.take_plan}
    excluded = {c.source.sha256 for c in work.clips if c.group != "take" or c.id in voices}
    result = {}
    for c in work.clips:
        if c.group != "take" or c.plan not in ids or c.source.sha256 in excluded:
            continue
        try:
            library.verified_media(root, c.source)
        except HTTPException:
            continue
        result[c.id] = (c, library.reference_key(project.id, work, c))
    return result


def _event(row):
    item = row["payload"]
    return dict(version=row["version"], **{k: item.get(k) for k in (
        "kind", "frame", "note", "route", "outcome", "take_id", "take_frame", "adjacent", "preserved")})


def _digest(item):
    return sha256(json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _observations(analysis, plan):
    # The guide may be an older edit. Never attribute a guide conflict to a later take.
    found = []
    if analysis:
        if analysis.get("state") != "measured":
            _conflict()
        for case in analysis["cases"]:
            points = [(p["frame"], p["result"]) for p in case["points"]
                      if plan.start <= p["frame"] < plan.end_exclusive and p["result"] != "consistent"]
            if points:
                found.append((case["kind"], points))
    return found


def _plan(plan, target, lessons, takes, brief, history, analysis, binding):
    observations = _observations(analysis, plan)
    hold = plan.review_only or any(s == "version_gap" for _, points in observations for _, s in points)
    reason = plan.reason
    for kind, points in observations:
        reason += f" Guide {kind} · " + ", ".join(f"F{f} {s.replace('_', ' ')}" for f, s in points) + "."
    selected = [lesson for lesson in lessons if lesson.tag in plan.tags]
    # Scope by immutable edit, the reviewed brief, the repair policy and every used lesson.
    key = _digest([target.project, target.work, target.clip, target.review_key,
                   plan.model_dump(), observations, [lesson.model_dump() for lesson in selected]])
    rows = [r for r in history if r["plan_id"] == plan.id and r["plan_key"] == key]
    # Preserve the immutable guide history. Only its newest uninterrupted
    # run under the same script can drive the next correction or recheck.
    script = target.edition.project_plan(binding, key) if binding else None
    stamp = script["key"] if script else None
    assessment = binding.assessment if binding else None
    if assessment and assessment.result != "different":
        hold = True
    events = [_event(r) for r in rows]
    boundary = max((i for i, r in enumerate(rows, 1) if r["payload"].get("brief_key") != stamp), default=0)
    if not script and boundary:
        _conflict()
    for e in events[:boundary]:
        e["earlier"] = True
    current = events[boundary:]
    stale = not brief or brief["version"] != plan.brief_version
    reference = None
    used = set()
    if not stale and plan.take_plan and (take_id := brief["payload"].get("take_id")):
        candidate = takes.get(take_id)
        if not candidate or candidate[0].plan != plan.take_plan or library.take_pin(candidate[0]) != brief["take_pin"]:
            stale = True
        else:
            reference = take_id
            used.add(candidate[0].source.sha256)
    for i, row in enumerate(rows, 1):
        entry = row["payload"]
        if row["version"] != i:
            _conflict()
        if entry["kind"] == "recheck":
            take = takes.get(entry["take_id"])
            if not take or take[1] != entry["take_key"] or take[0].plan != plan.take_plan:
                stale = True
            else:
                used.add(take[0].source.sha256)
    options = []
    if not stale and plan.take_plan:
        for name, (clip, _) in takes.items():
            if clip.plan == plan.take_plan and clip.source.sha256 not in used:
                options.append(name)
                used.add(clip.source.sha256)
    state = "planned"
    route = plan.route
    delta = None
    if assessment:
        route = "edit" if assessment.result == "different" else "inspect"
    if current:
        last = current[-1]
        state = last["outcome"] or last["kind"]
        if state == "feedback":
            route = last["route"]
        elif state == "regressed":
            route = "alternate" if options else "inspect"
        else:
            route = "inspect"
    if stale:
        state, route, reference = "stale", "inspect", None
    if hold and route == "regenerate":
        route = "inspect"
    if state == "feedback" and route == "regenerate":
        # Target-only language. Source story, identities, raw history and media stay out.
        directives = [f"Guide frames {plan.start}–{plan.end_exclusive - 1}."]
        if script:
            directives.append(f"Script {script['revision']} at {script['fps']:g} fps.")
            directives.extend(f"{s['code']} · {s['start']}–{s['end_exclusive'] - 1} · {s['action']}"
                              for s in script["shots"])
            if assessment:
                directives.extend([assessment.expected, assessment.next_step])
        else:
            directives[0] += " " + plan.focus
            directives.extend([f"Preserve: {plan.preserve}", f"Change only: {plan.change}"])
        delta = "\n".join([*directives,
                           f"Feedback at guide frame {last['frame']}: {last['note']}",
                           *[lesson.rule for lesson in selected],
                           "Check both joins and protected details." if script else f"Recheck: {plan.check}"])
        # Keep previous failures visible in the next proposal without auto-accepting a fix.
        failed = next((e for e in reversed(current) if e["outcome"] in ("regressed", "inconclusive")), None)
        if failed:
            delta += f"\nRetest the prior candidate finding at source frame {failed['take_frame']}: {failed['note']}"
    return dict(plan.model_dump(exclude={"tags", "take_plan", "brief_version", "route", "reason", "review_only"}),
                key=key, route=route, review_only=hold, reason=reason,
                lesson_ids=[lesson.id for lesson in selected], reference=reference, candidate_ids=options,
                state=state, version=len(events), events=events, prompt_delta=delta,
                **({"brief": script} if script else {}))


def _report(conn, session, project, work, *, coverage):
    root, projects = library.snapshot(with_collection=project is not None)
    pack = _private(root, "repair-lessons.json", Pack)
    result = dict(**BASE, works=[])
    if not pack:
        if project is not None:
            _conflict()
        return result
    for target in pack.works:
        if project is not None and (target.project, target.work) != (project, work):
            continue
        production, version, clip = _scope(root, projects, target)
        bindings = target.bindings(version, clip)
        starts = [m.frame for m in clip.markers]
        end = dict(zip(starts, starts[1:] + [clip.frames], strict=True))
        if any(p.end_exclusive > end.get(p.marker, -1) for p in target.plans):
            _conflict()
        result["works"].append(dict(project=target.project, work=target.work, clip=target.clip,
                                    title=f"{production.title} · {version.title}", revision=version.revision,
                                    review_key=target.review_key, fps=clip.fps, frames=clip.frames))
        if project is None:
            continue
        lessons = _lessons(root, projects, pack, target, session)
        scope = (project, work, target.clip, target.review_key)
        rows = conn.execute("""SELECT frame, version, payload, take_pin FROM storyboard_versions
            WHERE project_id=%s AND work_id=%s AND clip_id=%s AND review_key=%s
            ORDER BY version""", scope).fetchall()
        voices = {t["take_id"] for r in rows for t in r["payload"].get("archive", {}).get("candidates", [])
                  if t["purpose"] == "voice"}
        briefs = {row["frame"]: row for row in rows}
        takes = _takes(root, production, version, target.plans, voices)
        analysis = semantic.read_semantic(root, target.review_key, clip)
        history = conn.execute("""SELECT plan_id, plan_key, version, payload FROM repair_events
            WHERE project_id=%s AND work_id=%s ORDER BY version""", (project, work)).fetchall()
        result.update(lessons=[lesson.model_dump(include={"id", "title", "source", "feedback", "fix", "outcome",
                                                     "rule", "number"}) for lesson in lessons],
                      takes=[dict(id=c.id, title=c.title.en, take_key=k, frames=c.frames, fps=c.fps)
                             for c, k in takes.values()],
                      plans=[_plan(p, target, lessons, takes, briefs.get(p.marker), history, analysis, bindings.get(p.id))
                             for p in target.plans])
        if coverage:
            # Optional archive observations never participate in a write or change a plan key.
            try:
                evidence = _private(root, "repair-coverage.json", repair_coverage.Pack)
                if evidence:
                    repair_coverage.attach(root, projects, production, version, clip, result, evidence)
            except (ValueError, KeyError, OSError, TypeError, RecursionError, RuntimeError, HTTPException):
                result["coverage_unavailable"] = True
            try:
                directions = _private(root, "repair-corrections.json", repair_corrections.Pack)
                if directions:
                    repair_corrections.attach(result, directions)
            except (ValueError, KeyError, OSError, TypeError, RecursionError, RuntimeError, HTTPException):
                result["corrections_unavailable"] = True
            try:
                agents = _private(root, "repair-agents.json", repair_agents.Pack)
                if agents:
                    repair_agents.attach(result, agents, {lesson.id: lesson.tag for lesson in lessons})
            except (ValueError, KeyError, OSError, TypeError, RecursionError, RuntimeError, HTTPException):
                result["agents_unavailable"] = True
    if project is not None and not result["works"]:
        _conflict()
    return result


def _read(conn, session, project, work, *, coverage=False):
    try:
        return _report(conn, session, project, work, coverage=coverage)
    except (ValueError, KeyError, OSError, TypeError, RecursionError, RuntimeError, HTTPException):
        _conflict()


@router.get("")
def listing(request: Request, session: library.Session, project: library.Slug | None = None,
            work: library.Slug | None = None):
    if ((project is None) != (work is None) or len(request.query_params.multi_items()) != (0 if project is None else 2)
            or "transfer-encoding" in request.headers or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "Provide only the project and work together.")
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return _read(conn, session, project, work, coverage=True)


@router.post("")
def record(request: Request, session: library.Session, body: Feedback | Recheck):
    if request.query_params:
        raise HTTPException(422, "Unexpected query.")
    payload = body.model_dump(exclude_none=True, exclude={"request_id", "base_version", "project", "work", "plan", "key"})
    scope = (body.project, body.work, body.plan, body.key)
    result = dict(allowed=False, version=body.base_version + 1, request_id=body.request_id)
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (body.key,))
        report = _read(conn, session, body.project, body.work)
        plan = next((p for p in report["plans"] if p["id"] == body.plan), None)
        if (not plan or body.key != plan["key"] or plan["state"] == "stale"
                or body.brief_key != plan.get("brief", {}).get("key")):
            _conflict()
        old = conn.execute("""SELECT * FROM repair_events WHERE request_id=%s""", (body.request_id,)).fetchone()
        if old:
            if ((old["project_id"], old["work_id"], old["plan_id"], old["plan_key"]) != scope
                    or old["version"] != result["version"] or old["payload"] != payload):
                _conflict()
            return result
        if plan["version"] != body.base_version or not plan["start"] <= body.frame < plan["end_exclusive"]:
            _conflict()
        if isinstance(body, Feedback) and body.route == "regenerate" and plan["review_only"]:
            _conflict()
        if isinstance(body, Recheck):
            take = next((t for t in report["takes"] if t["id"] == body.take_id), None)
            if (plan["state"] != "feedback" or body.take_id not in plan["candidate_ids"] or not take
                    or take["take_key"] != body.take_key or body.take_frame >= take["frames"]):
                _conflict()
        inserted = conn.execute("""INSERT INTO repair_events
            (project_id,work_id,plan_id,plan_key,version,request_id,payload)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (*scope, result["version"], body.request_id, Jsonb(payload)))
        if inserted.rowcount != 1:
            _conflict()
    return result
