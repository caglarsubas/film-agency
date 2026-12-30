"""Read-only evidence for one offline result. No database writes, raw events or URLs."""
from hashlib import sha256
import re
from uuid import UUID

from backend import draft_pilot, pilot_snapshot
from backend.pilot_mapping import PILOT, PLAN


def require(value):
    if not value:
        raise ValueError("Inconsistent pilot result")


def digest(value):
    return sha256(draft_pilot.request_bytes(value)).hexdigest()


def pin(value):
    require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value))
    return value


def job_key(provider, account, job):
    require(account == "fixture-" + provider and type(job) is str and 0 < len(job) <= 128)
    return digest([provider, account, job])


def binding(submission, variant, job_id, trial_id, external_key):
    """Bound before any completion is observed. Keep account and remote job private."""
    require(submission["state"] == "available" and submission["prompt"] == draft_pilot.PROMPT)
    for uid in (job_id, trial_id):
        require(type(uid) is str and str(UUID(uid)) == uid and UUID(uid).version == 4)
    require(job_id != trial_id)
    return dict(version=1, source="offline_result", allowed=False, pilot_id=draft_pilot.build_pilot()["pilot_id"],
                submission=digest(submission), project=PILOT.project, episode=PILOT.episode,
                work=PILOT.local_work, scene=PILOT.scene, revision=submission["revision"],
                attempt=2, plan=PLAN, take=f"T{variant['take']:02d}", job_id=job_id, trial_id=trial_id,
                provider=variant["provider"], model=variant["model"], model_id=variant["model_id"],
                prompt_sha256=sha256(submission["prompt"].encode("utf-8")).hexdigest(),
                request_sha256=variant["request_sha256"], payload_sha256=variant["payload_sha256"],
                external_key=pin(external_key))


def path(root, provider, phase):
    require(provider in {row[0] for row in draft_pilot.TARGETS} and phase in ("request", "completion", "archive"))
    return root / f"pilot-link-{provider}-{phase}.json"


def load(root, provider, phase):
    saved = pilot_snapshot._read(path(root, provider, phase))
    require(set(saved) == {"data", "key"} and digest(saved["data"]) == saved["key"])
    return saved["data"]


def request(root, submission, variant):
    data = load(root, variant["provider"], "request")
    expected = binding(submission, variant, data["job_id"], data["trial_id"], data["external_key"])
    require(digest(data) == digest(expected))
    return data


def evidence(root, submission, variant):
    """Recheck independent records on each playback, including the exact output reference."""
    provider = variant["provider"]
    bound = request(root, submission, variant)
    completion = load(root, provider, "completion")
    archive = load(root, provider, "archive")
    event = dict(binding=digest(bound), output_ref=pin(completion["output_ref"]))
    require(digest(completion) == digest(event))
    size = archive["bytes"]
    require(type(size) is int and 0 < size <= 1024**3)
    require(digest(archive) == digest(dict(event, bytes=size, sha256=pin(archive["sha256"]))))
    return archive


def public_link(variant):
    return dict(source="offline_result", prompt_sha256=sha256(draft_pilot.PROMPT.encode("utf-8")).hexdigest(),
                request_sha256=variant["request_sha256"])
