"""Aynı sentetik planı tek kuyrukta üç ayrı çekim denemesiyle sınar."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg.types.json import Jsonb

from backend import db, draft_pilot, local, panel_rehearsal, providers, queue_service as queue
from m3 import contract as m

PLAN = "PILOT480"


def _temporary_only(conn):
    # Kalıcı sokette sorgu bile çalıştırma. Kümenin gerçek veri dizinini de doğrula.
    root = db.data_root()
    socket = str(root / "socket")
    m.require(root.parent == Path("/tmp").resolve() and root.name.startswith("film-")
              and os.environ.get("FILM_TEST_SOCKET") == socket == conn.info.host
              and conn.info.dbname == db.DATABASE and not conn.autocommit,
              "Geçici test kümesi gerekli.")
    directory = conn.execute("SHOW data_directory").fetchone()["data_directory"]
    m.require(Path(directory).resolve() == root / "postgres", "Test kümesi eşleşmedi.")


def _record_variant(conn, scope, comparison_id, pilot_id, variant):
    queue._validate(conn, scope)
    job = queue._job(conn, scope)
    route = m.choose(variant["model"], variant["height"], variant["mode"])
    provider = variant["provider"]
    m.require(route["provider"] == provider, "Sağlayıcı uyuşmuyor.")
    # Bu provanın üç isteği de yalnızca metin içerir. Olağan kuyruk örneklerindeki
    # video ve ilk/son kare kimliklerini ya da onların maliyetlerini devralma.
    trial = m.simulate(job, route, f"mock.{provider}.video", f"fixture-{provider}",
                       draft_pilot.request_bytes(variant["request"]))
    m.require(trial.fingerprint == variant["request_sha256"], "İstek özeti uyuşmuyor.")
    fixture = providers.Simulation(trial, variant["unit"], m.amount(variant["estimate"]),
                                   variant["reference_kind"], variant["quote_version"])
    request_id = f"{pilot_id}:{scope.take}"
    saved = queue._store(conn, job, route, request_id, fixture, pilot_comparison_id=comparison_id)
    # Tekrarda geçici UUID yerine veritabanındaki denemenin anahtarını doğrula.
    bound = replace(trial, trial_id=saved["trial_id"], state=saved["state"])
    preview = draft_pilot.preview(bound)
    request = variant["request"]
    expected = dict(transport=request["transport"], operation=request["operation"],
                    payload=request["payload"], payload_sha256=variant["payload_sha256"],
                    headers={"Idempotency-Key": saved["replay_key"]} if provider == "loopling" else {},
                    allowed=False, network=False)
    m.require(draft_pilot.request_bytes(preview) == draft_pilot.request_bytes(expected),
              "İstek önizlemesi değişti.")
    return dict(saved, request_sha256=trial.fingerprint, payload_sha256=preview["payload_sha256"])


def _comparison(conn, scope, comparison_id, pilot, trials, *, create=True):
    # Karşılaştırma sürümünün tek bir grup kodu var. Her rotanın kendi çekim
    # kodu ve kalıcı kuyruk kimlikleri aynı sürümün simülasyonunda saklanır.
    variants = [dict(provider=t["provider"], model=t["model"], height=t["height"], mode=t["mode"],
                     override="", note="", seed=None, clip_id=None) for t in trials]
    payload = dict(plan=scope.plan, take=scope.take, revision=scope.revision, prompt=pilot["prompt"],
                   seconds=pilot["seconds"], aspect=pilot["aspect"], variants=variants)
    simulations = [dict(job_id=t["job_id"], trial_id=t["trial_id"], take=t["take"], pin=None,
                        estimate=t["estimate"], reference_kind=t["reference_kind"],
                        fingerprint=t["request_sha256"], payload_sha256=t["payload_sha256"])
                   for t in trials]
    encoded = json.dumps([scope.project, scope.work, payload], sort_keys=True, separators=(",", ":"))
    fingerprint = sha256(encoded.encode()).hexdigest()
    if create:
        conn.execute("""INSERT INTO comparison_plans
            (project_id, work_id, request_id, version, fingerprint, payload, simulations)
            VALUES (%s, %s, %s, 1, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (scope.project, scope.work, comparison_id, fingerprint, Jsonb(payload), Jsonb(simulations)))
    row = conn.execute("""SELECT * FROM comparison_plans
        WHERE project_id=%s AND work_id=%s AND request_id=%s""",
        (scope.project, scope.work, comparison_id)).fetchone()
    m.require(row and row["version"] == 1 and row["fingerprint"] == fingerprint
              and row["payload"] == payload and row["simulations"] == simulations,
              "Karşılaştırma sürümü veya denemeleri değişti.")


def recorded_trial(conn, trial_id):
    """Resolve an existing frozen comparison without creating jobs or changing their state."""
    pilot = draft_pilot.build_pilot()
    comparison = uuid5(NAMESPACE_URL, f"urn:pictal:offline:{pilot['pilot_id']}")
    scope = db.scope_for(conn, "D01", "D01-S04", 2, PLAN, "GROUP")
    m.require(scope.edition == db.EDITION and scope.epoch == "demo-D01-S04-2" and scope.revision == "v2",
              "Pilot sürümü değişti.")
    rows = conn.execute(queue._JOIN + """
        WHERE t.pilot_comparison_id=%s ORDER BY j.take FOR SHARE OF t,j""", (comparison,)).fetchall()
    m.require(len(rows) == len(pilot["variants"]), "Pilot denemeleri eksik.")
    trials, selected = [], None
    for row, item in zip(rows, pilot["variants"], strict=True):
        trial = queue._trial(row)
        take = f"T{item['take']:02d}"
        route = m.choose(item["model"], item["height"], item["mode"])
        m.require(row["state"] == "dry_run" and trial.job.scope == replace(scope, take=take)
                  and row["request_id"] == f"{pilot['pilot_id']}:{take}"
                  and all(row[k] == route[k] for k in ("provider", "model_id", "model", "mode", "height"))
                  and row["reference_kind"] == item["reference_kind"]
                  and row["unit"] == item["unit"] and row["quote_version"] == item["quote_version"]
                  and row["estimate"] == m.amount(item["estimate"]), "Pilot isteği değişti.")
        preview = draft_pilot.preview(trial)
        trials.append(dict(queue._public(row), request_sha256=trial.fingerprint,
                           payload_sha256=preview["payload_sha256"]))
        if trial.trial_id == trial_id:
            selected = trial
    _comparison(conn, scope, comparison, pilot, trials, create=False)
    m.require(selected is not None, "Deneme bulunamadı.")
    return selected


def rehearse_pilot(conn, pilot: dict) -> dict:
    """Üç provayı ve üst kaydı birlikte yaz. Yalnızca sabit örneğin tekrarı kabul edilir."""
    _temporary_only(conn)
    expected = draft_pilot.build_pilot()
    m.require(draft_pilot.request_bytes(pilot) == draft_pilot.request_bytes(expected),
              "Sadece değişmemiş sentetik pilot kullanılabilir.")
    pilot_id = expected["pilot_id"]
    comparison_id = uuid5(NAMESPACE_URL, f"urn:pictal:offline:{pilot_id}")
    with conn.transaction():
        scope = db.scope_for(conn, "D01", "D01-S04", 2, PLAN, "GROUP")
        m.require(scope.epoch == "demo-D01-S04-2" and scope.edition == db.EDITION
                  and scope.revision == "v2", "Sentetik başvuru değişti.")
        m.require(panel_rehearsal.pilot_mapping(conn, scope), "Sentetik panel kapsamı eşleşmedi.")
        trials = [_record_variant(conn, replace(scope, take=f"T{v['take']:02d}"),
                                  comparison_id, pilot_id, v) for v in expected["variants"]]
        _comparison(conn, scope, comparison_id, expected, trials)
    return dict(pilot_id=pilot_id, comparison_id=str(comparison_id), version=1,
                project_id=scope.project, work_id=scope.work, attempt=scope.attempt,
                plan=scope.plan, trials=trials, allowed=False, simulated=True)


def _run():
    pilot = draft_pilot.build_pilot()
    with local.temporary_cluster():
        with db.connect() as conn:
            first = rehearse_pilot(conn, pilot)
        with db.connect() as conn:
            second = rehearse_pilot(conn, pilot)
            blocked = 0
            for t in second["trials"]:
                scope = db.scope_for(conn, second["project_id"], second["work_id"],
                                     second["attempt"], second["plan"], t["take"])
                try:
                    queue.claim(conn, scope, t["trial_id"], str(uuid4()))
                except ValueError:
                    if queue.recover(conn, scope, t["trial_id"]) == "NO_DISPATCH":
                        blocked += 1
            counts = conn.execute("""SELECT
                (SELECT count(*) FROM comparison_plans) AS comparisons,
                (SELECT count(*) FROM queue_jobs) AS jobs,
                count(*) AS trials, count(*) FILTER (WHERE state='dry_run'
                    AND pilot_comparison_id=%s AND actual_usd IS NULL) AS dry_run
                FROM queue_trials""", (first["comparison_id"],)).fetchone()
    return dict(counts, blocked_claims=blocked, idempotent=first == second)


def main():
    counts = dict(comparisons=0, jobs=0, trials=0, dry_run=0, blocked_claims=0, idempotent=False)
    if len(sys.argv) == 1:
        try:
            counts = _run()
        except Exception:
            # Hata ayrıntıları yerel yollar veya veritabanı satırları içerebilir.
            pass
    ok = counts == dict(comparisons=1, jobs=3, trials=3, dry_run=3,
                        blocked_claims=3, idempotent=True)
    print(json.dumps(dict(synthetic=True, allowed=False, network=False, max_live_spend_usd="0",
                          **counts, failed=int(not ok))))
    return 0 if ok else 1


if __name__ == "__main__":
    os.umask(0o077)
    path = os.environ.get("PATH", os.defpath)
    os.environ.clear()
    os.environ.update(PATH=path, PGPASSFILE=os.devnull)
    # initdb ve pg_ctl doğrudan dosya tanıtıcılarına yazar. Yalnız özeti göster.
    with os.fdopen(os.dup(1), "w") as summary, open(os.devnull, "w") as quiet:
        os.dup2(quiet.fileno(), 1)
        os.dup2(quiet.fileno(), 2)
        sys.stdout = summary
        raise SystemExit(main())
