"""Local development API. Only the simulation entry point is exposed."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import archive_health, collected, comparisons, continuity, db, inbox, library, panel, queue_service, storyboard
from backend import desktop, native_review, pilot_board
from backend import director, draft_pilot, pilot_preparation, pilot_snapshot, pilot_videos, provider_access, providers, repairs, studio
from m3 import contract as m

app = FastAPI(title="Pictal Studio", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
Session = Annotated[UUID, Header(alias="X-Session-Id")]
BASE = "/api/projects/{project_id}/works/{work_id}"


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != f"http://{request.headers.get('host')}":
        return JSONResponse({"detail": "Yalnız yerel uygulama kullanılabilir."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
        "base-uri 'none'; object-src 'none'; form-action 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Oturum, işlem veya alan bilgileri geçersiz."}, status_code=422)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt: int = Field(strict=True, ge=1, le=2147483647)
    request_id: UUID


class Draft(Change):
    version: int = Field(strict=True, ge=0, lt=2147483647)
    text: str = Field(max_length=8000)


class Question(Change):
    text: str = Field(min_length=1, max_length=1000)


class Rehearsal(Change):
    model: str = Field(min_length=1, max_length=100)
    height: int = Field(strict=True)
    mode: str = Field(min_length=1, max_length=64)


@app.get("/api/projects")
def projects():
    with db.connect() as conn:
        rows = conn.execute("""SELECT p.project_id, p.name, w.work_id, w.episode_id, w.scene,
                               w.title, w.current_attempt FROM projects p JOIN works w USING(project_id)
                               ORDER BY p.project_id, w.episode_id, w.scene""")
        result = {}
        for row in rows:
            key, name = row.pop("project_id"), row.pop("name")
            item = result.setdefault(key, dict(project_id=key, name=name, works=[]))
            item["works"].append(row)
        return list(result.values())


@app.get("/api/rules")
def rules(session: Session):
    return db.RULES


@app.get("/api/pilot/worker")
def pilot_worker(request: Request, session: Session):
    if (request.query_params or "transfer-encoding" in request.headers
            or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "Pilot özeti ek girdi kabul etmez.")
    return pilot_board.report()


@app.get("/api/pilot/submission")
def pilot_submission(request: Request, session: Session):
    if (request.query_params or "transfer-encoding" in request.headers
            or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "Başvuru ek girdi kabul etmez.")
    return pilot_snapshot.report()


@app.get("/api/routes")
def routes(request: Request, session: Session, view: Literal["pilot", "draft", "access", "preparation"] | None = None):
    if "draft" in request.query_params.getlist("view") and len(request.query_params.multi_items()) != 1:
        raise HTTPException(422, "Taslak görünümü ek girdi kabul etmez.")
    if {"access", "preparation"}.intersection(request.query_params.getlist("view")) and (
            len(request.query_params.multi_items()) != 1 or "transfer-encoding" in request.headers
            or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "Erişim özeti ek girdi kabul etmez.")
    try:
        if view == "preparation":
            return pilot_preparation.report()
        if view == "access":
            return provider_access.report()
        if view == "draft":
            return draft_pilot.build_pilot()
        if view == "pilot":
            return providers.pilot_readiness()
        return [m.choose(r["model"], r["height"], r["mode"]) for r in m.ROUTES]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, "Çevrimdışı rota ayarları doğrulanamadı.") from None


def work_scope(conn, project_id, work_id, attempt=None):
    work = conn.execute("""SELECT * FROM works WHERE project_id=%s AND work_id=%s FOR SHARE""",
                        (project_id, work_id)).fetchone()
    if not work:
        raise HTTPException(404, "Bu yapımda çalışma bulunamadı.")
    if attempt is not None and attempt != work["current_attempt"]:
        raise HTTPException(409, "Başvuru değişti. Güncel sürümü açın.")
    return work, db.scope_for(conn, project_id, work_id, work["current_attempt"])


@app.get(BASE)
def detail(project_id: str, work_id: str, session: Session, scenario: panel.Scenario = "normal"):
    with db.connect() as conn:
        work, scope = work_scope(conn, project_id, work_id)
        key = (project_id, work_id, scope.attempt, session)
        history = conn.execute("""SELECT attempt,revision,result,summary,edition,epoch,active
                                FROM applications WHERE project_id=%s AND work_id=%s ORDER BY attempt DESC""",
                               key[:2]).fetchall()
        draft = conn.execute("""SELECT version, body AS text FROM drafts
                                WHERE project_id=%s AND work_id=%s AND attempt=%s AND session_id=%s""",
                             key).fetchone()
        questions = conn.execute("""SELECT request_id AS id, body AS text FROM mutations
            WHERE project_id=%s AND work_id=%s AND attempt=%s AND session_id=%s AND kind='question'
            ORDER BY created_at, request_id""", key).fetchall()
        return dict(work, applications=history, draft=draft or {"version": 0, "text": ""},
                    questions=questions, panel=panel.status(conn, scope, panel.FixturePanel(scenario)),
                    trials=queue_service.list_trials(conn, scope))


def edit(project_id, work_id, session, change: Draft | Question):
    is_draft = isinstance(change, Draft)
    kind = "draft" if is_draft else "question"
    if "\x00" in change.text or (not is_draft and not change.text.strip()):
        raise HTTPException(422, "Geçersiz metin.")
    with db.connect() as conn:
        work_scope(conn, project_id, work_id, change.attempt)
        key = (project_id, work_id, change.attempt, session)
        version = change.version + 1 if is_draft else None
        # The unique request key serializes retries. Failed CAS rolls back the
        # mutation as well as the draft, so an error can never become a success.
        request = (session, change.request_id)
        fields = (project_id, work_id, change.attempt, kind, version, change.text)
        added = conn.execute("""INSERT INTO mutations
            (session_id,request_id,project_id,work_id,attempt,kind,version,body)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""", request + fields)
        if not added.rowcount:
            saved = conn.execute("""SELECT project_id,work_id,attempt,kind,version,body FROM mutations
                                   WHERE session_id=%s AND request_id=%s""", request).fetchone()
            if tuple(saved.values()) != fields:
                raise HTTPException(409, "İstek kimliği farklı bir işlemde kullanıldı.")
        elif is_draft:
            if change.version == 0:
                saved = conn.execute("""INSERT INTO drafts VALUES (%s,%s,%s,%s,1,%s)
                                        ON CONFLICT DO NOTHING""", (*key, change.text))
            else:
                saved = conn.execute("""UPDATE drafts SET version=version+1, body=%s
                    WHERE project_id=%s AND work_id=%s AND attempt=%s AND session_id=%s AND version=%s""",
                                     (change.text, *key, change.version))
            if not saved.rowcount:
                raise HTTPException(409, "Taslak başka bir işlemde değişti. Güncel sürümü inceleyin.")
        if is_draft:
            return {"version": version, "text": change.text}
        return {"id": change.request_id, "text": change.text}


@app.put(BASE + "/draft")
def draft(project_id: str, work_id: str, session: Session, change: Draft):
    return edit(project_id, work_id, session, change)


@app.post(BASE + "/questions")
def question(project_id: str, work_id: str, session: Session, change: Question):
    return edit(project_id, work_id, session, change)


@app.get(BASE + "/permission")
def permission(project_id: str, work_id: str, session: Session, attempt: int):
    with db.connect() as conn:
        _, scope = work_scope(conn, project_id, work_id, attempt)
        return panel.status(conn, scope, panel.FixturePanel("normal"))


@app.get(BASE + "/outputs/{trial_id}")
def output(project_id: str, work_id: str, trial_id: UUID, session: Session, attempt: int):
    with db.connect() as conn:
        _, scope = work_scope(conn, project_id, work_id, attempt)
        row = conn.execute("""SELECT r.sha, r.receipt->>'quality' AS quality FROM output_receipts r
             JOIN queue_trials t USING (trial_id) JOIN queue_jobs j USING (job_id)
             WHERE r.trial_id=%s AND j.project_id=%s AND j.work_id=%s AND j.attempt=%s
               AND j.revision=%s AND j.edition=%s AND j.epoch=%s AND j.episode_id=%s AND j.scene=%s""",
             (str(trial_id), scope.project, scope.work, scope.attempt, scope.revision, scope.edition,
              scope.epoch, scope.episode, scope.scene)).fetchone()
        if not row:
            raise HTTPException(404, "Bu başvuruda doğrulanmış çıktı bulunamadı.")
        return dict(row, allowed=False)


@app.post(BASE + "/simulate")
def simulate(project_id: str, work_id: str, session: Session, body: Rehearsal):
    with db.connect() as conn:
        _, scope = work_scope(conn, project_id, work_id, body.attempt)
        try:
            route = m.choose(body.model, body.height, body.mode)
            return queue_service.simulate_route(conn, scope, route, str(body.request_id))
        except ValueError:
            raise HTTPException(409, "Rota kullanılamıyor veya istek kimliği farklı bir işleme ait.") from None


app.include_router(desktop.router)
app.include_router(native_review.router)
app.include_router(collected.router)
app.include_router(director.router)
app.include_router(repairs.router)
app.include_router(pilot_videos.router)
app.include_router(pilot_videos.rehearsal_router)
app.include_router(library.router)
app.include_router(inbox.router)
app.include_router(archive_health.router)
app.include_router(comparisons.router)
app.include_router(continuity.router)
app.include_router(storyboard.router)
app.include_router(studio.router)


@app.get("/api/v1/openapi.json", include_in_schema=False)
def local_schema(session: Session):
    return app.openapi()


dist = db.ROOT / "frontend/dist"
if (dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
