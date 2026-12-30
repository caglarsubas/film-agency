"""Exercise the M1 bridge against independent synthetic replies in a disposable cluster."""
import asyncio
import json
import os
import sys

from backend import db, local, panel

# Pinned to the public reference rules. Never derive expected decisions or
# counts from the application database, the bridge or its outgoing requests.
EDITION = "8b2b6c39901f1259d886e86866117669d2468272a1fbaa7464631e397423980c"
FIXTURES = {
    "D01-S04": ("Kıyı Hattı", "S04", 68, "D02-S04"),
    "D01-S06": ("Kıyı Hattı", "S06", 72, "D01-S04"),
    "D02-S04": ("Kayıp Frekans", "S04", 72, "D01-S04"),
}
CASES = {
    "matched": ("matched", []),
    "stale_refused": ("mismatch", ["attempt", "epoch", "revision"]),
    "wrong_scope_refused": ("mismatch", ["work"]),
    "changed_decision_refused": ("changed_during_read", []),
}


def _script(work, case):
    code = "demo-" + work
    status = dict(tool="film_agency_status", arguments=dict(work=code))
    inbox = dict(tool="film_agency_inbox", arguments=dict(work=code, view="works"))
    if case == "wrong_scope_refused":
        work = FIXTURES[work][3]
    production, scene, active, _ = FIXTURES[work]
    attempt = 1 if case == "stale_refused" else 2
    counts = dict(total=85, active=active, excluded=85-active)
    fields = dict(work="demo-" + work, attempt=attempt, revision=f"v{attempt}", edition=EDITION)
    release = f"synthetic-{work}-{attempt}"
    plans = [dict(scene=scene, plan="P01")]
    if work == "D01-S04":
        plans.append(dict(scene=scene, plan="PILOT480"))
    before = dict(**fields, **counts, project="film-agency", production=production,
                  epoch=f"demo-{work}-{attempt}", status="AVAILABLE_FOR_CHECK", release=release,
                  scene=scene, plans=plans)
    record = dict(**fields, counts=counts, active_release=release, scenes=[scene], plans=len(plans))
    after = dict(before, epoch="changed") if case == "changed_decision_refused" else before
    return [(status, before), (inbox, dict(works=[record], next_works=None)), (status, after)]


def pilot_mapping(conn, scope):
    """Compare the locked local scope to the independent panel fixture and its plan list."""
    if scope.project != "D01" or scope.work != "D01-S04" or scope.episode != "E01":
        return False
    conn.execute("SELECT 1 FROM panel_mapping WHERE project_id=%s AND work_id=%s FOR SHARE",
                 (scope.project, scope.work))
    binding = panel.binding(conn, scope.project, scope.work)
    if binding is None or not binding.matches(scope) or binding.edition != db.EDITION:
        return False
    before, inbox, after = (response for _, response in _script(scope.work, "matched"))
    result = panel._compare(binding, before, inbox, after)
    return (result["state"] == "matched" and result["allowed"] is False
            and any(x["plan"] == scope.plan for x in after["plans"]))


async def _exchange(root, work, case):
    # No ambient database, catalog, account or provider configuration.
    env = dict(FILM_TEST_SOCKET=str(root / "socket"), HOME=str(root), PGPASSFILE=os.devnull,
               PGOPTIONS="-c default_transaction_read_only=on")
    child = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-m", "backend.panel_check", work, cwd=db.ROOT, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with asyncio.timeout(10):
            for request, reply in _script(work, case):
                if json.loads(await child.stdout.readline()) != request:
                    return False
                child.stdin.write(json.dumps(reply).encode() + b"\n")
                await child.stdin.drain()
            child.stdin.close()
            final = json.loads(await child.stdout.readline())
            state, different = CASES[case]
            expected = dict(result=dict(state=state, missing=[], different=different, allowed=False))
            return (final == expected and final["result"]["allowed"] is False
                    and not await child.stdout.readline()
                    and await child.wait() == (0 if state == "matched" else 2))
    except (ValueError, OSError, TimeoutError):
        return False
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()


async def _run():
    counts = dict.fromkeys(CASES, 0)
    with local.temporary_cluster() as root:
        for work in FIXTURES:
            for case in CASES:
                if await _exchange(root, work, case):
                    counts[case] += 1
    return counts


def main():
    counts = dict.fromkeys(CASES, 0)
    if len(sys.argv) == 1:
        try:
            counts = asyncio.run(_run())
        except Exception:
            # Cluster startup or cleanup errors must not expose local paths.
            pass
    failed = len(CASES) * len(FIXTURES) - sum(counts.values())
    print(json.dumps(dict(synthetic=True, allowed=False, **counts, failed=failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    os.umask(0o077)
    path = os.environ.get("PATH", os.defpath)
    os.environ.clear()
    os.environ.update(PATH=path, PGPASSFILE=os.devnull)
    # initdb and pg_ctl write directly to file descriptors, including the OS
    # username and temporary paths. Reserve a separate stream for the summary.
    with os.fdopen(os.dup(1), "w") as summary, open(os.devnull, "w") as quiet:
        os.dup2(quiet.fileno(), 1)
        os.dup2(quiet.fileno(), 2)
        sys.stdout = summary
        raise SystemExit(main())
