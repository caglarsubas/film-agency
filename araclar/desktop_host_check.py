"""Probe either installed Mac host via its stdio app server, without a model turn.

Use --registered to verify the client's effective read-only registration before
replaying that exact transport in isolation. This cannot attest the signed-in UI
or subscription.
Only --rehearsal against a fresh synthetic test port can propose a correction.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from select import select
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

MCP = Path(__file__).resolve().parents[1] / "clients" / "mcp.mjs"
BUNDLED = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
READ = "pictal_desktop_context"
WRITE = "pictal_propose_correction"
SERVER = "pictal_studio"
POLICY = dict(allowed=False, requires_director=True, native_inference=False,
              paid_fallback=False, submissions=0, max_live_spend_usd="0")


def require(value):
    if not value:
        raise ValueError("Host check failed")


def _matches(data, expected):
    return type(data) is dict and all(type(data.get(k)) is type(v) and data[k] == v for k, v in expected.items())


def _verify_registration(executable, node):
    """Fail closed on an unexpected registration. Never execute fields from the CLI response."""
    home = Path.home()
    require(Path(os.getenv("CODEX_HOME", home / ".codex")).resolve() == (home / ".codex").resolve())
    env = dict(HOME=str(home), PATH=f"{node.parent}:/usr/bin:/bin", LANG="en_US.UTF-8")
    command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)(deny file-write*)",
               str(executable), "mcp", "get", SERVER, "--json"]
    raw = subprocess.check_output(command, cwd=MCP.parents[1], env=env, stdin=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=10)
    require(len(raw) <= 16384)
    transport = dict(type="stdio", command=str(node), args=[str(MCP), "--desktop"],
                     env={"PICTAL_PORT": "8777"}, env_vars=[], cwd=None)
    expected = dict(name=SERVER, enabled=True, disabled_reason=None, enabled_tools=[READ], disabled_tools=None,
                    startup_timeout_sec=None, tool_timeout_sec=None, transport=transport)
    entry = json.loads(raw)
    require(_matches(entry, expected) and entry.keys() == expected.keys())


class Protocol:
    """One local JSONL stream. No conversation turns, command approvals or credentials."""
    def __init__(self, proc):
        self.proc = proc
        self.sequence = 0
        self.buffer = b""

    def request(self, method, **params):
        require(method in {"initialize", "initialized", "thread/start", "mcpServerStatus/list", "mcpServer/tool/call"})
        self.sequence += 1
        msg = dict(method=method, params=params)
        if method != "initialized":
            msg["id"] = self.sequence
        line = json.dumps(msg).encode() + b"\n"
        require(len(line) < 4096 and self.proc.stdin.write(line) == len(line))
        if method == "initialized":
            return
        deadline = monotonic() + 20
        for _ in range(128):
            while b"\n" not in self.buffer:
                left = deadline - monotonic()
                require(left > 0 and select([self.proc.stdout], [], [], left)[0])
                part = os.read(self.proc.stdout.fileno(), 65536)
                require(part and len(self.buffer) + len(part) < 2**20)
                self.buffer += part
            raw, self.buffer = self.buffer.split(b"\n", 1)
            row = json.loads(raw)
            if "id" not in row:
                continue
            require(row["id"] == self.sequence and "method" not in row and "error" not in row)
            return row["result"]
        raise ValueError("Too many notifications")

    def start(self, cwd, home, tools):
        info = self.request("initialize", clientInfo=dict(name="pictal-check", version="1.0"),
                            capabilities=dict(experimentalApi=True))
        require(Path(info["codexHome"]).resolve() == home)
        self.request("initialized")
        start = self.request("thread/start", ephemeral=True, cwd=str(cwd), sandbox="read-only", approvalPolicy="never")
        require(start["thread"]["ephemeral"] is True)
        self.thread = start["thread"]["id"]
        catalog = self.request("mcpServerStatus/list", threadId=self.thread, serverName=SERVER, detail="toolsAndAuthOnly")
        server, = catalog["data"]
        require(server["name"] == SERVER and server["runtimeStatus"] == "connected"
                and not server.get("httpUrl") and server["tools"].keys() == set(tools))

    def call(self, tool, **args):
        require(tool in (READ, WRITE))
        response = self.request("mcpServer/tool/call", threadId=self.thread, server=SERVER, tool=tool, arguments=args)
        require(response.get("isError", False) is False and _matches(response["structuredContent"], POLICY))
        data = response["structuredContent"]
        if tool == READ:
            require(_matches(data, dict(project="D01", work="D01-S04", shot="PILOT480", synthetic=True, rule_count=85))
                    and data["revision"] in ("v2", "v3") and re.fullmatch("[0-9a-f]{64}", data["context_id"])
                    and type(data["proposal_version"]) is int and type(data["proposals"]) is list
                    and data["proposal_version"] == len(data["proposals"]) <= 5
                    and all(row["status"] == "pending" for row in data["proposals"]))
        return data


@contextmanager
def _host(client, port, *, proposals=False, registered=False):
    require(sys.platform == "darwin" and client in ("chatgpt", "codex") and MCP.is_file())
    require(1024 <= port <= 65535 and (not proposals or port >= 10000))
    require(not registered or (port == 8777 and not proposals))
    node = Path(shutil.which("node") or "").resolve(strict=True)
    executable = Path(BUNDLED if client == "chatgpt" else shutil.which("codex") or "").resolve(strict=True)
    require(node.is_file() and executable.is_file())
    if registered:
        _verify_registration(executable, node)
    tools = [READ, WRITE] if proposals else [READ]
    args = [str(MCP), "--desktop"] + (["--allow-proposals"] if proposals else [])
    with TemporaryDirectory(prefix="pictal-host-") as tmp:
        root = Path(tmp).resolve()
        home, cwd = root / "host", root / "workspace"
        home.mkdir(mode=0o700)
        cwd.mkdir(mode=0o700)
        config = f"""check_for_update_on_startup = false
cli_auth_credentials_store = "file"
mcp_oauth_credentials_store = "file"
[analytics]
enabled = false
[mcp_servers.{SERVER}]
command = {json.dumps(str(node))}
args = {json.dumps(args)}
env = {{PICTAL_PORT = "{port}"}}
enabled_tools = {json.dumps(tools)}
"""
        if not registered:
            config += "required = true\n"
        (home / "config.toml").write_text(config, encoding="utf-8")
        env = dict(HOME=str(root), CODEX_HOME=str(home), TMPDIR=str(root), LANG="en_US.UTF-8",
                   PATH=f"{node.parent}:/usr/bin:/bin")
        # Both the host and its stdio child inherit the OS network restriction.
        # No unsandboxed retry if the local sandbox is missing or unsupported.
        profile = (f'(version 1)(allow default)(deny network*)(allow network-outbound (remote tcp "localhost:{port}"))'
                   f'(deny file-read* file-write* (subpath {json.dumps(str(Path.home() / ".codex"))}))')
        command = ["/usr/bin/sandbox-exec", "-p", profile, str(executable), "app-server", "--listen", "stdio://"]
        with subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, bufsize=0, start_new_session=True) as proc:
            try:
                protocol = Protocol(proc)
                protocol.start(cwd, home, tools)
                yield protocol
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=3)


def check(client, port, *, rehearsal=False, registered=False):
    with _host(client, port, proposals=rehearsal, registered=registered) as host:
        current = host.call(READ)
        if registered:
            require(current["proposals_enabled"] is False)
        if rehearsal:
            require(_matches(current, dict(revision="v2", proposal_version=0, proposals_enabled=True)))
            scope = dict(context_id=current["context_id"], revision=current["revision"],
                         correction="show_shoes", request_id=str(uuid4()))
            reply = host.call(WRITE, **scope, base_version=0)
            require(_matches(reply, dict(**scope, version=1, status="pending")))
    if rehearsal:
        # A new process, thread, isolated home and read-only tool catalog.
        with _host(client, port) as host:
            recovered = host.call(READ)
            require(_matches(recovered, dict(context_id=scope["context_id"], revision=scope["revision"],
                                              proposal_version=1))
                    and _matches(recovered["proposals"][0], dict(version=1, status="pending", correction="show_shoes")))
    return dict(client=client, host="bundled" if client == "chatgpt" else "path", ui_verified=False,
                registration_verified=registered, isolated_runtime=True, server=SERVER, revision=current["revision"],
                ephemeral_threads=2 if rehearsal else 1, model_turns=0, context_read=True,
                proposal_recovered=rehearsal, **POLICY)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--client", choices=("chatgpt", "codex"), required=True)
    parser.add_argument("--port", type=int, default=8777)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rehearsal", action="store_true",
                      help="Write a pending proposal to a disposable v2 fixture on --port 10000..65535")
    mode.add_argument("--registered", action="store_true", help="Verify the installed read-only entry on port 8777")
    args = parser.parse_args()
    if args.registered and args.port != 8777:
        parser.error("The registered Studio port must be 8777")
    if args.rehearsal and not 10000 <= args.port <= 65535:
        parser.error("A disposable test server on --port 10000..65535 is required for rehearsal")
    try:
        print(json.dumps(check(args.client, args.port, rehearsal=args.rehearsal, registered=args.registered)))
    except (OSError, ValueError, AttributeError, KeyError, TypeError, IndexError, subprocess.SubprocessError,
            RecursionError):
        print(json.dumps(dict(client=args.client, state="unverified", ui_verified=False, **POLICY)))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
