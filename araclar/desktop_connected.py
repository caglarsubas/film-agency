"""Verify the running Mac app server against Studio without a model turn or UI access."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from araclar.desktop_host_check import BUNDLED, MCP, POLICY, READ, SERVER, Protocol, _verify_registration, require


class Connected(Protocol):
    """Use the installed host's Unix WebSocket. Only the synthetic read tool is allowed."""

    def request(self, method, **params):
        require(method in {"initialize", "initialized", "account/read", "thread/start",
                           "mcpServerStatus/list", "mcpServer/tool/call"})
        if method == "thread/start":
            require(params.get("ephemeral") is True and params.get("sandbox") == "read-only")
        if method == "account/read":
            require(params == {"refreshToken": False})
        if method == "mcpServer/tool/call":
            require(params == dict(server=SERVER, threadId=self.thread, tool=READ, arguments={}))
        if method == "mcpServerStatus/list":
            require(params.get("threadId") == self.thread and params.get("serverName") == SERVER)
        msg = dict(method=method, params=params)
        if method != "initialized":
            self.sequence += 1
            msg["id"] = self.sequence
        self.proc.send(json.dumps(msg))
        if method == "initialized":
            # Only test the mode of authentication. Never return account or workspace data.
            meta = self.request("account/read", refreshToken=False)
            require(meta["account"]["type"] == "chatgpt")
            return
        for _ in range(128):
            row = json.loads(self.proc.recv(timeout=10))
            if "id" not in row:
                continue
            require(row["id"] == self.sequence and "method" not in row and "error" not in row)
            return row["result"]
        raise ValueError("Host busy")


def verify(ws, home, compare):
    host = Connected(ws)
    host.start(MCP.parents[1], home, [READ])
    data = host.call(READ)
    require(data["proposals_enabled"] is False and data == compare())
    return dict(server=SERVER, tool=READ, state="connected", host_auth="chatgpt", model_turns=0,
                ephemeral_threads=1, revision=data["revision"], matches_studio=True, ui_verified=False, **POLICY)


def check():
    from websockets.sync.client import unix_connect
    require(sys.platform == "darwin")
    node = Path(shutil.which("node") or "").resolve(strict=True)
    require(node.is_file())
    _verify_registration(Path(BUNDLED), node)
    env = dict(HOME=str(Path.home()), PATH=f"{node.parent}:/usr/bin:/bin", LANG="en_US.UTF-8")

    def run(args):
        return json.loads(subprocess.check_output(args, env=env, stdin=subprocess.DEVNULL,
                                                  stderr=subprocess.DEVNULL, timeout=15))

    info = run([BUNDLED, "app-server", "daemon", "version"])
    require(info["status"] == "running")
    socket = Path(info["socketPath"])
    home = Path.home() / ".codex"
    require(socket == home / "app-server-control" / "app-server-control.sock")
    require(socket.is_socket() and socket.stat().st_uid == os.getuid())
    for folder in (socket.parent, socket.resolve().parent):
        require(folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077)
    with unix_connect(str(socket), open_timeout=4, close_timeout=1, max_size=4*1024**2) as ws:
        return verify(ws, home.resolve(), lambda: run([node, MCP.with_name("pictal.mjs"), "desktop-context"]))


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 1)
        print(json.dumps(check()))
    except Exception:
        # Neither host error text nor account metadata should end up in Studio logs.
        print(json.dumps(dict(state="unverified", ui_verified=False, **POLICY)))
        raise SystemExit(1)
