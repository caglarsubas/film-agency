"""Host-only, one-operation worker. No discovery, ambient credentials, auto-dispatch or retries.

The trusted host supplies the current panel, quote, human authorization, billing
and provider clients. No report, database value or HTTP body can act as a grant.
"""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from araclar import draft_archive as archive
from araclar import brioi_budget, loopling_dispatch, loopling_result, pilot_review, submission_review
from araclar.loopling_wire import LooplingWire
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.pilot_billing import PilotBilling
from araclar.submission_gate import PanelGate
from araclar.submission_transport import Transports, _job_path
from backend import db, draft_pilot, pilot_scope, pilot_videos, queue_service as queue, submission_queue as ledger
from m3.contract import require


@dataclass(frozen=True)
class JobReceipt:
    """Only an independent, trusted account record can identify a lost acknowledgment."""
    trial_id: str
    intent: str
    provider_job: str


def _read(request):
    with db.connect() as conn:
        return ledger.locked(conn, request)


def _media(conn, trial):
    return conn.execute("SELECT * FROM submission_media WHERE trial_id=%s", (trial,)).fetchone()


class DuplicateMedia(ValueError):
    """Identical bytes do not constitute an independent take."""


def _media_lock(conn, project, sha):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (project + ":" + sha,))


def _response(request, response, known):
    """Parse one exact job. Reject contradictory metadata before accepting a result."""
    require(type(response) is dict, "Invalid response")
    provider = request.provider
    model = request.target[3]
    records = [response]
    if provider == "higgsfield" and "jobs" in response:
        records.extend(response["jobs"])
        require(known is not None, "Unbound lookup")
        response = draft_pilot._wait_response(response, model)
    if provider == "loopling" and "video_url" in response and "video" not in response:
        response = dict(response, video={"url": response["video_url"]})
    decoded = draft_pilot.decode(provider, response)
    job = decoded["provider_job"]
    require(job and (known is None or known == job), "Unbound job")
    row = response["results"][0] if provider == "higgsfield" else response
    payload = request.wire["payload"]
    expected = payload["params"] if provider == "higgsfield" else payload
    for record in (*records, row):
        require(record.get("success", True) is True and record.get("result_expired", False) is False
                and record.get("isError", False) is False and not record.get("aborted")
                and not any(record.get(k) for k in ("adjustments", "unlim_choice", "next_step"))
                and (decoded["status"] == "failed" or not record.get("error")), "Conflicting result")
        require(record.get("job_id", job) == job, "Unexpected job identity")
        if request.budget_key_sha is not None:
            for source in (record, record.get("metadata", {}), record.get("request", {}), record.get("params", {})):
                require(type(source) is dict and source.get("fallback", False) is False
                        and all(source[k] in ("HappyWan", "HappyWan | Budget")
                                for k in ("group", "routing_group") if k in source), "Changed Budget routing")
        # Check all echoed controls, including the Unlimited switches. True and 1 differ.
        for echo in (record, record.get("request", {}), record.get("params", {})):
            require(type(echo) is dict, "Invalid request echo")
            for key in expected.keys() & echo.keys():
                require(type(echo[key]) is type(expected[key]) and echo[key] == expected[key],
                        "Unexpected request setting")
        if "request" in record:
            require({"model", "prompt"} <= record["request"].keys(), "Incomplete request echo")
    if decoded["ambiguous"]:
        return job, "uncertain", None
    url = None
    if decoded["status"] == "completed":
        if provider == "higgsfield":
            url = row["results"]["rawUrl"]
            require(all(record.get("result_url", url) == url for record in (*records, row)),
                    "Conflicting output")
        else:
            container = row.get("metadata" if provider == "brioi" else "video", {})
            require(type(container) is dict and container.get("content_type", "video/mp4") == "video/mp4",
                    "Unexpected result format")
            urls = [s for s in (container.get("url"), row.get("result_url"), row.get("video_url"))
                    if s is not None]
            require(urls and type(urls[0]) is str and all(s == urls[0] for s in urls), "Ambiguous result")
            url = urls[0]
            if provider == "brioi":
                # Match the read-only collector. Never send a key to a vendor CDN.
                link = urlsplit(url)
                require(len(url) <= 8192 and link.scheme == "https" and link.hostname
                        and link.netloc == link.hostname and link.path and not link.fragment, "Invalid output")
                if link.hostname != "vip.brioi.com":
                    url = "https://vip.brioi.com" + _job_path(provider, job) + "/content"
    return job, decoded["status"], url


def _folder(request):
    root = db.data_root()
    require(not root.is_relative_to(archive.CODE), "Private storage required")
    for name in ("projects", request.scope.project, "media"):
        root = root / name
        root.mkdir(mode=0o700, exist_ok=True)
        require(root.resolve(strict=True) == root and root.is_dir(), "Invalid storage")
    return root


def _file(request, media):
    path = _folder(request) / media["sha"] / "source.mp4"
    require(path.resolve(strict=True) == path and archive.fingerprint(path) ==
            {"bytes": media["size_bytes"], "sha256": media["sha"]}, "Changed archive")
    return path


def _key_binding(request):
    return {"budget_key_sha": request.budget_key_sha} if request.budget_key_sha is not None else {}


def _capture(request, job, url, transport):
    """Publish an atomic, content-addressed verified MP4 even if final billing is pending."""
    folder = _folder(request)
    with archive.temporary(folder) as tmp:
        options = {"loopling_mcp": True} if request.loopling_mcp else {}
        transport.download(request.provider, request.account, job, url, tmp, **options, **_key_binding(request))
        info = archive.fingerprint(tmp)
        media = pilot_videos.Media(size=info["bytes"], sha256=info["sha256"], **archive.probe(tmp))
        dest = folder / media.sha256
        dest.mkdir(mode=0o700, exist_ok=True)
        require(dest.resolve(strict=True) == dest and dest.is_dir(), "Invalid media folder")
        with db.connect() as conn:
            row = ledger.locked(conn, request)
            require(row["state"] == "completed" and row["provider_job"] == job, "Job mismatch")
            _media_lock(conn, request.scope.project, media.sha256)
            saved = _media(conn, row["trial_id"])
            if saved:
                require(saved["sha"] == media.sha256, "Output conflict")
                _file(request, saved)
                return
            if not (dest/"source.mp4").exists():
                archive.publish(tmp, dest/"source.mp4")
            _file(request, dict(sha=media.sha256, size_bytes=media.size))
            conn.execute("INSERT INTO submission_media VALUES (%s,%s,%s)",
                         (row["trial_id"], media.sha256, media.size))


def _snapshot(row):
    result = ledger.snapshot(row)
    if result["action"] == "review":
        with db.connect() as conn:
            if not _media(conn, row["trial_id"]):
                return dict(result, action="reconcile_media")
    return result


def _uncertain(request):
    with db.connect() as conn:
        ledger.lock_shot(conn, request.scope)
        row = ledger.locked(conn, request)
        if row["state"] in ("claimed", "sent", "running"):
            queue._event(conn, row, "uncertain", row["provider_job"])
        row = ledger.locked(conn, request)
    return _snapshot(row)


def _save_event(request, job, event, actual=None):
    with db.connect() as conn:
        ledger.lock_shot(conn, request.scope)
        row = ledger.locked(conn, request)
        require(row and row["provider_job"] in (None, job), "Unexpected job")
        if row["state"] == "uncertain" and not row["provider_job"]:
            # A matching account receipt and a fresh single-job lookup were verified.
            queue._update(conn, "UPDATE queue_trials SET provider_job=%s WHERE trial_id=%s",
                          (job, row["trial_id"]))
            row = ledger.locked(conn, request)
        if row["state"] == "claimed":
            queue._event(conn, row, "sent", job)
            row = ledger.locked(conn, request)
        if row["state"] in ("running", "uncertain") and event == "sent":
            return
        queue._event(conn, row, event, job, actual=actual)


class Worker:
    """Invoke from a trusted host process. A correction is a proposal, never a queued send."""

    def __init__(self, *, panel_call, quote, director, settlement, transports: Transports,
                 loopling: LooplingWire | None = None, budget_check=None, higgsfield: HiggsfieldWire | None = None):
        require(all(callable(f) for f in (panel_call, quote, director, settlement))
                and isinstance(transports, Transports), "Missing trusted host bindings")
        self.gate = PanelGate(panel_call)
        self.quote = quote
        self.director = director
        self.settlement = settlement
        self.transports = transports
        require(loopling is None or isinstance(loopling, LooplingWire), "Dedicated MCP transport required")
        self.loopling = loopling
        self.budget_check = budget_check
        require(higgsfield is None or isinstance(higgsfield, HiggsfieldWire), "Expected an account-bound bridge")
        self.higgsfield = higgsfield

    def submit(self, request):
        """Only this method can create a provider job. Existing requests are never sent again."""
        existing = _read(request)
        if existing:
            return _snapshot(existing)
        pilot = ledger.check_new_pilot(request)
        gate = self.gate
        if pilot:
            pilot_review.verify_worker_scope(request)
            gate = self.gate.pin(replace(request.scope, work=request.remote_work), len(pilot_scope.ACTIVE))
        try:
            limit = loopling_dispatch.pilot_limit(request.provider) if ledger.pilot_paid(request) else None
            offer = None
            client = self.loopling
            if request.loopling_mcp:
                require(client is not None, "Dedicated Loopling MCP transport unavailable")
                offer = loopling_dispatch.prepare(request, client, limit)
            seedance = None
            if pilot and request.provider == "higgsfield":
                require(self.higgsfield is not None, "Dedicated Unlimited bridge unavailable")
                seedance = self.higgsfield.prepare(request)
                quote = seedance.quote
            elif request.budget_key_sha is not None:
                quote = brioi_budget.inspect(request, self.budget_check, limit)
                require(self.transports.verify_budget_quota(request, limit) is None, "Brioi quota unavailable")
            else:
                quote = offer.quote if offer else self.quote(request)
            ledger.validate_quote(request, quote)
            require(limit is None or quote.usd <= limit, "Pilot limit exceeded")
            grant = self.director(request, quote)
        except Exception:
            raise ValueError("Quote or director decision unavailable") from None
        trial = ledger.claim(request, quote, grant, gate, ceiling=loopling_dispatch.pilot_limit)
        try:
            ledger.verify(request, quote, grant)
            with db.connect() as conn:
                def check():
                    if pilot:
                        pilot_review.verify_worker_scope(request)
                    ledger.before_send(conn, request, trial, quote, grant, ceiling=loopling_dispatch.pilot_limit)
                    if offer:
                        require(client.verify_quota(request.account, limit) is None, "Loopling quota unavailable")
                        require(loopling_dispatch.pilot_limit(request.provider) == limit, "Changed pilot ceiling")
                        ledger.verify(request, quote, grant)
                    if request.budget_key_sha is not None:
                        refreshed = brioi_budget.inspect(request, self.budget_check, limit, previous=quote)
                        require(self.transports.verify_budget_quota(request, limit) is None, "Brioi quota unavailable")
                        # Both the grant and the second observation can expire while waiting for locks or I/O.
                        require(loopling_dispatch.pilot_limit(request.provider) == limit, "Changed pilot ceiling")
                        ledger.validate_quote(request, refreshed)
                        ledger.verify(request, quote, grant)
                    if pilot:
                        gate.recheck()
                        ledger.verify(request, quote, grant)

                if seedance:
                    response = self.higgsfield.submit(request, seedance, before_send=check)
                elif offer:
                    response = client.call(request.account, "clip_make", offer.payload(request), before_send=check)
                else:
                    response = self.transports.submit(request.provider, request.account, request.payload,
                                                      trial, before_send=check, **_key_binding(request))
        except Exception:
            # No credential, signed URL, prompt or arbitrary transport exception leaves the host.
            return _uncertain(request)
        return self._receive(request, response, None)

    def step(self, request, *, view=None):
        """Dispatch once or resume. Return the review and proposed edit, never send a revision."""
        result = self.advance(request) if _read(request) else self.submit(request)
        if result["action"] == "review":
            try:
                report = self.review(request, view=view)
            except DuplicateMedia:
                return dict(result, action="inspect", reason="duplicate_media")
            return dict(result, review=report, action=report["state"])
        return result

    def _receive(self, request, response, known):
        try:
            actual = None
            if request.loopling_mcp:
                job, event, url, actual = loopling_result.parse(response, known, _read(request)["estimate"],
                                                                request.prompt)
            else:
                job, event, url = _response(request, response, known)
            # In the connected pilot even a terminal submission reply cannot clear a hold.
            observed_charge = actual if isinstance(self.settlement, PilotBilling) else None
            _save_event(request, job, event, actual if observed_charge is None else None)
        except Exception:
            return _uncertain(request)
        if url:
            try:
                _capture(request, job, url, self.transports)
            except Exception:
                return dict(ledger.snapshot(_read(request)), action="reconcile_media")
        return self._finish(request, observed_charge=observed_charge)

    def _poll(self, request, job):
        if request.loopling_mcp:
            return self.loopling.call(request.account, "clip_get", dict(id=loopling_result.job_id(job), wait_s=0))
        _job_path(request.provider, job)
        if request.provider == "higgsfield" and pilot_scope.selected(request.scope):
            require(self.higgsfield is not None, "Dedicated Unlimited bridge unavailable")
            return self.higgsfield.call(request.account, "jobs_wait",
                                        dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0))
        return self.transports.poll(request.provider, request.account, job, **_key_binding(request))

    def reconcile(self, request, *, lookup):
        """Resolve a lost acknowledgment by exact account evidence. No prompt/time matching."""
        row = _read(request)
        require(row and row["state"] in ("claimed", "uncertain") and not row["provider_job"],
                "Only unresolved dispatches without job IDs need lookup")
        try:
            proof = lookup(request, row["trial_id"])
            require(type(proof) is JobReceipt and proof.intent == request.identity
                    and proof.trial_id == row["trial_id"], "Unbound receipt")
            response = self._poll(request, proof.provider_job)
        except Exception:
            return ledger.snapshot(row)
        return self._receive(request, response, proof.provider_job)

    def advance(self, request):
        """One read-only provider step or local recovery. Never creates another generation."""
        with db.connect() as conn:
            row = ledger.locked(conn, request)
            require(row, "Unknown submission")
            ready = row["state"] == "failed" or _media(conn, row["trial_id"])
        if ready:
            return self._finish(request)
        if not row["provider_job"]:
            return ledger.snapshot(row)
        try:
            response = self._poll(request, row["provider_job"])
        except Exception:
            return _uncertain(request)
        return self._receive(request, response, row["provider_job"])

    def _finish(self, request, *, observed_charge=None):
        row = _read(request)
        if row["state"] not in ("failed", "completed"):
            return ledger.snapshot(row)
        if row["actual_usd"] is None:
            try:
                if isinstance(self.settlement, PilotBilling):
                    bill = self.settlement(request, row["provider_job"], state=row["state"], ceiling=row["estimate"])
                else:
                    bill = self.settlement(request, row["provider_job"])
                require(isinstance(bill, ledger.Settlement) and bill.intent == request.identity
                        and bill.provider_job == row["provider_job"]
                        and (observed_charge is None or observed_charge == bill.actual_usd)
                        and ledger.money(bill.actual_usd) <= row["estimate"], "Billing mismatch")
            except Exception:
                return ledger.snapshot(row)
            with db.connect() as conn:
                saved = ledger.locked(conn, request)
                require(all(saved[k] == row[k] for k in ("trial_id", "state", "provider_job", "estimate")),
                        "Trial changed during settlement")
                queue._event(conn, saved, row["state"], row["provider_job"], actual=bill.actual_usd)
        return _snapshot(_read(request))

    def review(self, request, *, view=None):
        """Re-measure the archived bytes. A stored proposal cannot change under a different view."""
        with db.connect() as conn:
            row = ledger.locked(conn, request)
            require(row and row["state"] == "completed" and row["actual_usd"] is not None,
                    "Reconcile job and cost first")
            trial_id = row["trial_id"]
            media = _media(conn, trial_id)
            require(media, "Unverified media")
            if request.parent:
                parent = _media(conn, request.parent)
                require(parent, "Missing parent media")
                if parent["sha"] == media["sha"]:
                    raise DuplicateMedia("Reused correction source")
        report = submission_review.review(_file(request, media), media["sha"], request.prompt, view=view)
        require(report["allowed"] is False and report["requires_director"] is True
                and report["prompt_sha256"] == sha256(request.prompt.encode()).hexdigest()
                and report["sha256"] == media["sha"], "Unbound review")
        receipt = dict(**asdict(request.scope), trial=trial_id, local_job=request.job,
                       provider=request.provider, model=row["model"], provider_job=row["provider_job"],
                       actual_usd=str(row["actual_usd"]), fingerprint=row["fingerprint"],
                       sha=media["sha"], bytes=media["size_bytes"], quality="director_required",
                       allowed=False, review_sha256=report["review_sha256"])
        with db.connect() as conn:
            ledger.locked(conn, request)
            _file(request, media)
            _media_lock(conn, request.scope.project, media["sha"])
            previous = conn.execute("""SELECT 1 FROM output_receipts r JOIN queue_trials t USING(trial_id)
                    JOIN queue_jobs j USING(job_id) WHERE j.project_id=%s AND r.sha=%s
                    AND r.trial_id<>%s AND t.intent_sha IS NOT NULL LIMIT 1""",
                                    (request.scope.project, media["sha"], trial_id)).fetchone()
            if previous:
                raise DuplicateMedia("Already reviewed under another job")
            conn.execute("""INSERT INTO output_receipts(trial_id,sha,receipt) VALUES (%s,%s,%s)
                         ON CONFLICT (trial_id) DO NOTHING""", (trial_id, media["sha"], Jsonb(receipt)))
            saved = conn.execute("SELECT receipt FROM output_receipts WHERE trial_id=%s", (trial_id,)).fetchone()
            require(saved["receipt"] == receipt, "Different prior review")
            conn.execute("UPDATE queue_trials SET proposal_sha=%s WHERE trial_id=%s",
                         (report["correction_sha256"], trial_id))
        return dict(report, trial_id=trial_id)

    def correction(self, request, *, take, request_id, view=None):
        """Build the next immutable request for director review. Never submit it."""

        require(not request.loopling_mcp and request.budget_key_sha is None,
                "A new clip needs a separately scoped pilot")
        report = self.review(request, view=view)
        require(report["state"] == "revise" and report["correction"], "No corrective proposal")
        return ledger.prepare(replace(request.scope, take=take), request.provider, request.account,
                              report["correction"], request_id=request_id, parent=report["trial_id"])
