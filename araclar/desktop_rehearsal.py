"""Optional Mac acceptance rehearsal, independent of the normal offline suite.

Both installed runtimes talk to the actual Pictal MCP adapter and FastAPI.
Each uses its own temporary PostgreSQL cluster and ephemeral loopback port.
No existing Studio, chat, account, provider or model is part of this test.
"""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
import socket
import sys
from unittest.mock import patch
from uuid import uuid4

from araclar.desktop_host_check import POLICY, READ, SERVER, WRITE, _host, require
from backend import db, local, pilot_queue, pilot_scope
from backend.tests.test_browser import server


def _refused(host, body, code):
    result = host.request("mcpServer/tool/call", threadId=host.thread, server=SERVER, tool=WRITE, arguments=body)
    require(result["isError"] is True and result["structuredContent"] == {"error": code, "allowed": False})


def _state():
    with db.connect() as conn:
        pilot_queue._temporary_only(conn)
        require(not conn.execute("SELECT 1 FROM queue_jobs").fetchone()
                and not conn.execute("SELECT 1 FROM queue_trials").fetchone()
                and not conn.execute("SELECT 1 FROM output_receipts").fetchone())
        return [conn.execute("SELECT * FROM " + table + " ORDER BY 1,2,3").fetchall()
                for table in ("works", "applications", "drafts", "mutations")]


def _advance():
    """Only the fixture owner can switch revisions. No such tool exists in MCP."""
    with db.connect() as conn:
        pilot_queue._temporary_only(conn)
        conn.execute("""INSERT INTO applications
            (project_id,work_id,attempt,revision,edition,epoch,result,summary,active)
            VALUES ('D01','D01-S04',3,'v3',%s,%s,'GEÇER','Synthetic test only',%s)""",
                     (db.EDITION, "fixture-" + str(uuid4()), sorted(pilot_scope.ACTIVE)))
        updated = conn.execute("""UPDATE works SET current_attempt=3 WHERE project_id='D01'
                                  AND work_id='D01-S04' AND current_attempt=2""")
        require(updated.rowcount == 1)


def _disconnected(port):
    # No MCP host is running. Studio must continue serving its own rules.
    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
        conn.request("GET", "/api/rules", headers={"X-Session-Id": str(uuid4())})
        response = conn.getresponse()
        require(response.status == 200 and json.loads(response.read(2**20)) == db.RULES)


def _run(client):
    with local.temporary_cluster() as root, socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        require(port >= 10000 and db.data_root() == root and db.socket_dir() == root / "socket")
        before = _state()
        with server(listener):
            with _host(client, port, proposals=True) as first:
                view = first.call(READ)
                require(view["revision"] == "v2" and not view["proposals"] and view["proposals_enabled"] is True)
                body = dict(request_id=str(uuid4()), context_id=view["context_id"], revision="v2",
                            base_version=0, correction="show_shoes")
                receipt = first.call(WRITE, **body)
                require(receipt["status"] == "pending" and receipt["version"] == 1
                        and receipt["request_id"] == body["request_id"] and first.call(WRITE, **body) == receipt)
                _refused(first, dict(body, correction="hold_line"), "CONFLICT")
            _disconnected(port)
            require(_state() == before)

        # Restart FastAPI with the allowance unavailable. Even a writer still
        # advertising the tool cannot record a second correction here.
        pending = [dict(version=1, status="pending", correction="show_shoes")]
        with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"), server(listener):
            with _host(client, port, proposals=True) as paused:
                recovered = paused.call(READ)
                require(recovered["proposals"] == pending and recovered["proposals_enabled"] is False
                        and recovered["context_id"] == body["context_id"])
                _refused(paused, dict(body, request_id=str(uuid4()), base_version=1,
                                      correction="hold_line"), "WRITE_DISABLED")
            _disconnected(port)
            require(_state() == before)

        with server(listener):
            with _host(client, port, proposals=True) as fresh:
                require(fresh.call(READ)["proposals"] == pending)
                _advance()
                advanced = _state()
                updated = fresh.call(READ)
                require(updated["revision"] == "v3" and updated["context_id"] != body["context_id"]
                        and updated["proposals"] == [])
                _refused(fresh, body, "CONFLICT")
                _refused(fresh, dict(body, request_id=str(uuid4())), "CONFLICT")
                _refused(fresh, dict(body, revision="v3", context_id=updated["context_id"]), "CONFLICT")
            with _host(client, port) as readonly:
                final = readonly.call(READ)
                require(final["proposals_enabled"] is False and final["context_id"] == updated["context_id"]
                        and not final["proposals"])
            require(_state() == advanced)
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            rows = conn.execute("SELECT revision,version,correction FROM desktop_proposals").fetchall()
            require(rows == [dict(revision="v2", version=1, correction="show_shoes")])
    require(not root.exists())
    return dict(client=client, ephemeral_threads=4, replay_safe=True, recovered=True,
                pause_enforced=True, stale_rejected=True, unchanged_authority=True, trials=0)


def main():
    # Suppress PostgreSQL tool output containing the account and temporary directories.
    report = dict(**POLICY, synthetic=True, model_turns=0, ui_verified=False, clients=[])
    try:
        require(len(sys.argv) == 1 and sys.platform == "darwin")
        env = dict(PATH=os.environ["PATH"], PGPASSFILE=os.devnull, PYTHONDONTWRITEBYTECODE="1",
                   PICTAL_DESKTOP_PROPOSALS="1", PICTAL_DESKTOP_PAUSED="0")
        with patch.dict(os.environ, env, clear=True), open(os.devnull, "wb") as quiet, \
                os.fdopen(os.dup(1), "wb") as out, os.fdopen(os.dup(2), "wb") as err:
            try:
                os.dup2(quiet.fileno(), 1)
                os.dup2(quiet.fileno(), 2)
                for client in ("chatgpt", "codex"):
                    report["clients"].append(_run(client))
            finally:
                os.dup2(out.fileno(), 1)
                os.dup2(err.fileno(), 2)
    except Exception:
        print(json.dumps(dict(report, state="unverified")))
        return 1
    print(json.dumps(dict(report, state="passed")))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
