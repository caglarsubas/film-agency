"""M1 pilotunu yetkili istemcinin üç filtreli JSON satırıyla karşılaştırır.

Kapsam değiştirilemez. Geçici PostgreSQL kümesine yalnız yerel örnekler kurulur.
Panel kayıtları saklanmaz, ağ bağlantısı kurulmaz ve eşleşme izin vermez.
"""
from datetime import datetime, timezone
import json
import os
import sys

from backend import db, draft_pilot, local, panel, panel_check


PILOT = panel.Binding(project="D01", episode="E01", local_work="D01-S04",
                      remote_work="demo-D01-S04", production="Kıyı Hattı", scene="S04",
                      attempt=2, revision="v2", edition=db.EDITION, epoch="demo-D01-S04-2",
                      active_count=68)
PLAN = "PILOT480"
VERSION = {"work", "attempt", "revision", "edition"}
COUNTS = {"total", "active", "excluded"}
STATUS = VERSION | COUNTS | {"project", "production", "scene", "epoch", "status", "reason", "release"}


def _fields(row, fields, nested=()):
    """Başka veri taşıyan veya beklenmeyen iç içe alanları reddet."""
    if not isinstance(row, dict):
        raise ConnectionError
    for key, value in row.items():
        if key not in nested and (key not in fields or (value is not None and type(value) not in (int, str))):
            raise ConnectionError


def _verify(replies, output):
    def status(code):
        row = panel_check.read(replies, output, code)
        _fields(row, STATUS, ("plans", "isError"))
        plans = row.get("plans")
        if plans is not None:
            if not isinstance(plans, list):
                raise ConnectionError
            for plan in plans:
                _fields(plan, {"scene", "plan"})
        return row

    def works(code):
        inbox = panel_check.read(replies, output, code, works=True)
        _fields(inbox, {"next_works"}, ("works", "isError"))
        if not isinstance(inbox.get("works"), list):
            raise ConnectionError
        for record in inbox["works"]:
            _fields(record, VERSION | {"active_release", "plans"}, ("scenes", "counts"))
            if record.get("counts") is not None:
                _fields(record["counts"], COUNTS)
            scenes = record.get("scenes")
            if scenes is not None and (not isinstance(scenes, list) or any(type(s) is not str for s in scenes)):
                raise ConnectionError
        return inbox

    return panel.verify_mapping(PILOT.project, PILOT.episode, PILOT.local_work, PILOT.remote_work,
                                status, works, expected=PILOT, required_plan=PLAN)


def _report(result):
    """Describe the expected synthetic scope separately from the actual panel finding."""
    pilot = draft_pilot.build_pilot()
    return dict(version=1, view="pilot_mapping", checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                pilot_id=pilot["pilot_id"], expected=dict(
                    project=PILOT.project, episode=PILOT.episode, work=PILOT.local_work, panel_code=PILOT.remote_work,
                    scene=PILOT.scene, plan=PLAN, attempt=PILOT.attempt, revision=PILOT.revision, edition=PILOT.edition,
                    active=PILOT.active_count, excluded=len(db.RULES) - PILOT.active_count,
                    takes=[dict(take=f"T{v['take']:02d}", provider=v["provider"], model=v["model_id"],
                                request_sha256=v["request_sha256"]) for v in pilot["variants"]]),
                result=result, allowed=False, max_live_spend_usd="0")


def main():
    result = panel._result("invalid_arguments")
    report = sys.argv[1:] == ["--report"]
    if len(sys.argv) == 1 or report:
        try:
            with local.temporary_cluster():
                os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
                result = _verify(sys.stdin.buffer, sys.stdout)
        except Exception:
            # Kurulum veya kapatma hatasında yerel yolları ve kayıtları gösterme.
            result = panel._result("unavailable")
    print(json.dumps(_report(result) if report else {"result": result}), flush=True)
    return 0 if result["state"] == "matched" else 2


if __name__ == "__main__":
    os.umask(0o077)
    path = os.environ.get("PATH", os.defpath)
    os.environ.clear()
    os.environ.update(PATH=path, PGPASSFILE=os.devnull)
    # initdb ve pg_ctl çıktılarını JSON akışından ve günlüklerden uzak tut.
    with os.fdopen(os.dup(1), "w") as stream, open(os.devnull, "w") as quiet:
        os.dup2(quiet.fileno(), 1)
        os.dup2(quiet.fileno(), 2)
        sys.stdout = stream
        raise SystemExit(main())
