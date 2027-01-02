"""A dedicated local Codex MCP client. No model turn and no submission tools."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import subprocess
from time import monotonic
import tomllib

from backend import db, draft_pilot, pilot_record, provider_access
from m3.contract import require

_CONFIG = """mcp_oauth_credentials_store = "keyring"
[analytics]
enabled = false

[mcp_servers.loopling]
url = "https://loopling.ai/mcp"
enabled_tools = ["clip_models", "clip_quote"]
scopes = ["production:read"]
startup_timeout_sec = 35
tool_timeout_sec = 30
"""
_NAMES = frozenset(("clip_models", "clip_quote"))


def profile(*, create=False):
    home = db.data_root() / "pilot" / "loopling-mcp"
    require(home.resolve() == home, "Profile must be local")
    if create:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = home / "config.toml"
    require(home.is_dir() and not home.stat().st_mode & 0o077 and home.stat().st_uid == os.getuid()
            and not path.is_symlink(), "Private profile required")
    if create and not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
            stream.write(_CONFIG)
    require(path.is_file() and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077
            and path.stat().st_size <= 4096
            and tomllib.loads(path.read_text()) == tomllib.loads(_CONFIG), "Unexpected MCP configuration")
    return home


def _parse(raw):
    return json.loads(raw, object_pairs_hook=provider_access._unique)


class _Client:
    def __init__(self, proc, home):
        self.proc, self.buffer, self.seq = proc, b"", 0
        self._send("initialize", dict(clientInfo=dict(name="pictal_quote", title="Pictal Quote", version="1.0.0"),
                                      capabilities=dict(experimentalApi=True)))
        self._send("initialized", {}, notify=True)
        self.thread = self._send("thread/start", dict(ephemeral=True, cwd=str(home), approvalPolicy="never",
                                                      sandbox="read-only", useSearchMcp=False))["thread"]["id"]
        data = self._send("mcpServerStatus/list", dict(serverName="loopling", threadId=self.thread,
                                                      detail="toolsAndAuthOnly"))
        row, = data["data"]
        require(row["name"] == "loopling" and row["authStatus"] == "oAuth" and not row.get("toolsError")
                and all(row["tools"][name]["annotations"]["readOnlyHint"] is True for name in _NAMES),
                "Read-only OAuth tools required")

    def _send(self, method, params, *, notify=False):
        request = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            self.seq += 1
            request["id"] = self.seq
        self.proc.stdin.write(draft_pilot.request_bytes(request) + b"\n")
        self.proc.stdin.flush()
        if notify:
            return
        end = monotonic() + 50
        while monotonic() < end:
            if b"\n" not in self.buffer:
                fd = self.proc.stdout.fileno()
                if not select.select([fd], [], [], max(0, end - monotonic()))[0]:
                    break
                chunk = os.read(fd, 65536)
                require(chunk and len(self.buffer) < 1048576, "Invalid MCP frame")
                self.buffer += chunk
                continue
            line, self.buffer = self.buffer.split(b"\n", 1)
            item = _parse(line)
            if "id" in item:
                require(type(item["id"]) is int and item["id"] == self.seq
                        and "error" not in item and "method" not in item, "Unexpected MCP reply")
                return item["result"]
        raise ValueError("MCP timeout")

    def read(self, name, args):
        require(name in _NAMES, "Quote tools only")
        expected = {} if name == "clip_models" else draft_pilot.build_pilot()["variants"][2]["request"]["payload"]
        require(pilot_record._same(args, expected), "Unexpected quote parameters")
        result = self._send("mcpServer/tool/call", dict(threadId=self.thread, server="loopling",
                                                         tool=name, arguments=expected))
        require("error" not in result and result.get("isError", False) is False, "MCP failure")
        if result.get("structuredContent") is not None:
            return result["structuredContent"]
        block, = result["content"]
        require(block["type"] == "text", "Unexpected MCP content")
        return _parse(block["text"])


@contextmanager
def connect():
    home = profile()
    env = dict(HOME=str(Path.home()), PATH=os.environ["PATH"], CODEX_HOME=str(home), LANG="en_US.UTF-8")
    with subprocess.Popen(["codex", "app-server", "--strict-config"], cwd=home, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            yield _Client(proc, home).read
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


@contextmanager
def dedicated():
    """The local macOS helper verifies two fixed pilot reads in one Keychain session."""
    bundle = Path.home() / "FilmAgencyData" / "Pictal Quote.app"
    exe = bundle / "Contents/MacOS/Pictal Quote"
    for path in (bundle, exe):
        st = path.stat()
        require(path.resolve() == path and st.st_uid == os.getuid() and not st.st_mode & 0o022,
                "Private price companion required")
    try:
        result = subprocess.run([str(exe), "--pilot-quote"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=180, cwd=bundle, env={"PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        raise ValueError("Price helper unavailable") from None
    require(result.returncode == 0 and len(result.stdout) <= 4098, "No pilot key quote")
    models, offer = map(_parse, result.stdout.splitlines())
    require(offer.get("quote") == "observed", "Only redacted price evidence expected")
    draft = draft_pilot.build_pilot()["variants"][2]["request"]["payload"]

    def read(name, args):
        if name == "clip_models" and args == {}:
            return models
        require(name == "clip_quote" and pilot_record._same(args, draft), "Unmatched pilot quote")
        return offer

    yield read
