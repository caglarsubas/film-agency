"""Local, versioned comparison plans. No work is submitted or enqueued."""
from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend import db, draft_pilot, library, providers
from m3 import contract as m

router = APIRouter(prefix="/api/comparisons")
SCOPE = "/{project_id}/{work_id}"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Invalid text.")
            value.encode("utf-8")
        return value


class Variant(Input):
    provider: library.Provider
    model: str = Field(min_length=1, max_length=100)
    height: int = Field(strict=True, gt=0)
    mode: str = Field(min_length=1, max_length=64)
    override: str = Field(max_length=4000)
    seed: Annotated[int, Field(strict=True, ge=0, le=2147483647)] | None
    clip_id: library.Slug | None
    note: str = Field(max_length=1000)


class Plan(Input):
    request_id: UUID
    revision: str = Field(min_length=1, max_length=2000)
    plan: library.ShotCode
    take: library.ShotCode
    prompt: str = Field(min_length=1, max_length=4000)
    seconds: int = Field(strict=True, ge=1, le=60)
    aspect: Literal["16:9", "9:16", "1:1", "4:3", "2.39:1"]
    variants: list[Variant] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_plan(self):
        if not self.prompt.strip() or len({v.provider for v in self.variants}) != len(self.variants):
            raise ValueError("Provide a prompt and unique providers.")
        return self


def _scope(project_id, work_id):
    root, projects = library.snapshot()
    project = library.select(projects, project_id)
    return root, library.select(project.works, work_id)


def _pin(root, work, variant):
    # An older take is viewing evidence only. Never use it as provider input.
    if variant.clip_id is None:
        return None
    clip = next((c for c in work.clips if c.id == variant.clip_id), None)
    if not clip or clip.group != "take" or clip.provider != variant.provider:
        return None
    source = clip.source
    path = root / source.path
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            return None
        info = path.stat()
        identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if info.st_size != source.size or library.content_hash(path, identity) != source.sha256:
            return None
    except (RuntimeError, OSError):
        return None
    return dict(sha256=source.sha256, size=source.size)


def _rehearse(root, project_id, work, plan, version):
    # These labels describe a comparison only, with no panel decision or grant.
    scope = m.Scope(project_id, "library", "local-comparison", work.id, version, work.revision,
                    db.EDITION, "offline", work.id, plan.plan, plan.take, "ai_video")
    job = m.Job(str(plan.request_id), scope)
    results = []
    for v in plan.variants:
        pin = _pin(root, work, v)
        if v.clip_id is not None and pin is None:
            raise HTTPException(409, "Local take unavailable for this comparison.")
        try:
            route = m.choose(v.model, v.height, v.mode)
            m.require(route["origin"] == "M3" and route["provider"] == v.provider, "route")
            simulation = providers.simulate(job, route, seconds=plan.seconds, aspect=plan.aspect,
                                            seed=v.seed, prompt=v.override if v.override.strip() else plan.prompt)
        except ValueError:
            raise HTTPException(409, "Route unavailable for this provider.") from None
        results.append(dict(estimate=str(simulation.estimate), reference_kind=simulation.reference_kind,
                            fingerprint=simulation.trial.fingerprint, pin=pin))
    return results


def _public(root, work, row):
    plan = Plan(request_id=row["request_id"], **row["payload"])
    result = plan.model_dump(mode="json")
    for v, item, sim in zip(plan.variants, result["variants"], row["simulations"], strict=True):
        if v.clip_id and (work.revision != plan.revision or not sim["pin"]
                          or _pin(root, work, v) != sim["pin"]):
            item["clip_id"] = None
        item.update(estimate=sim["estimate"], reference_kind=sim["reference_kind"], simulated=True)
    return dict(result, version=row["version"], created_at=row["created_at"].isoformat(), allowed=False)


def read_history(project_id, work_id, *, include_checks=False):
    root, work = _scope(project_id, work_id)
    with db.connect() as conn:
        rows = conn.execute("""SELECT * FROM comparison_plans WHERE project_id=%s AND work_id=%s
                               ORDER BY created_at DESC, version DESC""", (project_id, work_id)).fetchall()
    items = []
    for row in rows:
        item = _public(root, work, row)
        if include_checks and len(item["variants"]) == 3 and item["seconds"] == 5 and item["aspect"] == "16:9":
            try:
                checked = _checked_preview(root, project_id, work, row)
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
            else:
                # Only a successful recheck can expose the safe request summaries.
                fields = ("provider", "model", "model_id", "transport", "operation", "request_sha256", "override")
                item["text_draft"] = dict(allowed=False, network=False, submissions=0,
                                          variants=[{k: v[k] for k in fields} for v in checked["variants"]])
        items.append(item)
    return dict(items=items, allowed=False)


@router.get(SCOPE)
def history(project_id: str, work_id: str, session: library.Session):
    return read_history(project_id, work_id)


def _fingerprint(project_id, work_id, data):
    encoded = json.dumps([project_id, work_id, data], sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


def _text_variants(plan):
    by_provider = {item.provider: item for item in plan.variants}
    m.require(plan.aspect == "16:9" and plan.seconds == 5 and
              len(by_provider) == len(draft_pilot.TARGETS), "Unsupported format.")
    variants = []
    for target in draft_pilot.build_pilot()["variants"]:
        provider = target["provider"]
        item = by_provider.get(provider)
        m.require(item is not None and item.seed is None, "Unsupported variant.")
        selection = item.model_dump(include={"provider", "model", "height", "mode"})
        m.require(all(v == target[k] for k, v in selection.items()), "Unsupported route.")
        override = bool(item.override.strip())
        request = draft_pilot.text_request(selection, target["model_id"], item.override if override else plan.prompt)
        variants.append(dict(provider=provider, model=item.model, model_id=target["model_id"], override=override,
                             request_sha256=sha256(draft_pilot.request_bytes(request)).hexdigest(),
                             transport=request["transport"], operation=request["operation"], payload=request["payload"]))
    return variants


@router.get(SCOPE + "/{request_id}/draft")
def preview(project_id: str, work_id: str, request_id: UUID, session: library.Session, request: Request):
    """Rebuild only the selected version. No reference uploads, approvals or queue operations."""
    if (request.query_params or "transfer-encoding" in request.headers
            or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "A saved version takes no extra inputs.")
    root, work = _scope(project_id, work_id)
    with db.connect() as conn:
        row = conn.execute("""SELECT * FROM comparison_plans
                              WHERE project_id=%s AND work_id=%s AND request_id=%s""",
                           (project_id, work_id, request_id)).fetchone()
    if not row:
        raise HTTPException(404, "Comparison unavailable.")
    return _checked_preview(root, project_id, work, row)


def _checked_preview(root, project_id, work, row):
    work_id, request_id = work.id, row["request_id"]
    try:
        m.require(_fingerprint(project_id, work_id, row["payload"]) == row["fingerprint"], "Changed plan.")
        plan = Plan(request_id=request_id, **row["payload"])
        m.require(plan.revision == work.revision, "Changed revision.")
        m.require(_rehearse(root, project_id, work, plan, row["version"]) == row["simulations"], "Stale plan.")
        variants = _text_variants(plan)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(409, "A current three-provider text plan is required.") from None
    return dict(version=1, comparison_version=row["version"], request_id=str(request_id), plan=plan.plan,
                take=plan.take, allowed=False, network=False, submissions=0, variants=variants)


@router.post(SCOPE)
def compare(project_id: str, work_id: str, session: library.Session, body: Plan):
    root, work = _scope(project_id, work_id)
    if body.revision != work.revision:
        raise HTTPException(409, "The local revision has changed.")
    data = body.model_dump(mode="json", exclude={"request_id"})
    fingerprint = _fingerprint(project_id, work_id, data)
    with db.connect() as conn:
        # Serialize retries first, then version assignment for this shot and take.
        conn.execute("SELECT pg_advisory_xact_lock(501, hashtext(%s))", (str(body.request_id),))
        row = conn.execute("SELECT * FROM comparison_plans WHERE request_id=%s", (body.request_id,)).fetchone()
        if row:
            if row["fingerprint"] != fingerprint:
                raise HTTPException(409, "Request already used for another comparison.")
        else:
            key = (project_id, work_id, body.plan, body.take)
            conn.execute("SELECT pg_advisory_xact_lock(502, hashtext(%s))", ("/".join(key),))
            version = conn.execute("""SELECT coalesce(max(version),0)+1 AS next FROM comparison_plans
                                      WHERE project_id=%s AND work_id=%s AND plan=%s AND take=%s""",
                                   key).fetchone()["next"]
            results = _rehearse(root, project_id, work, body, version)
            row = conn.execute("""INSERT INTO comparison_plans
                (project_id, work_id, request_id, version, fingerprint, payload, simulations)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (project_id, work_id, body.request_id, version, fingerprint, Jsonb(data), Jsonb(results))).fetchone()
    return _public(root, work, row)
