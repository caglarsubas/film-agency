"""Submission identity. The historical PILOT rehearsal never supplies a production epoch."""
import re

from backend import db, draft_pilot, pilot_record
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import require


ATTEMPT = 3
REVISION = "v3"
ACTIVE = frozenset(r["id"] for r in db.RULES if r["when"] == "*" or r["when"] in pilot_record.FLAGS)
TAKES = {"higgsfield": "T01", "brioi": "T02", "loopling": "T03"}


def selected(scope):
    # The submitted v3 document contains a single plan. Reject attempts to rename it.
    return ((scope.project, scope.work) == (PILOT.project, PILOT.local_work)
            and (scope.plan == PLAN or scope.attempt == ATTEMPT or scope.revision == REVISION))


def application(scope, remote_work, active=None):
    scope.validate()
    require(selected(scope) and scope.plan == PLAN and remote_work == PILOT.remote_work
            and (scope.attempt, scope.revision, scope.edition, scope.scene, scope.episode, scope.production)
            == (ATTEMPT, REVISION, db.EDITION, PILOT.scene, PILOT.episode, PILOT.production)
            and scope.operation == "ai_video" and scope.epoch != "0" and not scope.epoch.startswith("demo-"),
            "Expected the submitted pilot revision and a current epoch")
    if active is not None:
        require(len(active) == len(ACTIVE) == 70 and set(active) == ACTIVE, "Pilot rules changed")


def route(request):
    """Reject changes to the fixed take, key route, prompt or mode before any provider read."""
    application(request.scope, request.remote_work)
    name = request.provider
    require(name in TAKES and request.scope.take == TAKES[name] and request.parent is None
            and request.prompt == draft_pilot.PROMPT and request.loopling_mcp is (name == "loopling"),
            "Different pilot take or route")
    require((request.account == "loopling-pilot") == (name == "loopling")
            and (request.account == "brioi-budget-pilot") == (name == "brioi"), "Wrong pilot account")
    if name == "brioi":
        require(type(request.budget_key_sha) is str and re.fullmatch("[a-f0-9]{64}", request.budget_key_sha),
                "Dedicated Budget key required")
    else:
        require(request.budget_key_sha is None, "Unexpected Budget key")
