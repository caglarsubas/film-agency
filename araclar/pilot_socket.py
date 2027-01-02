"""Temporary, process-private Mac access to Studio's existing Compose PostgreSQL socket."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread, current_thread

from backend import db
from m3.contract import require


_DOCKER = "/Applications/Docker.app/Contents/Resources/bin/docker"
_PROJECT = "film-agency-dev"
_PG = ".s.PGSQL.5432"
# One isolated stdlib process in the unprivileged app container per libpq connection.
# The only data carried on stdin/stdout is the existing PostgreSQL protocol.
_RELAY = """
import os, select, signal, socket, sys
signal.alarm(180)
with socket.socket(socket.AF_UNIX) as server:
    server.connect('/var/run/postgresql/.s.PGSQL.5432')
    while True:
        ready = select.select([0, server], [], [], 90)[0]
        if not ready:
            break
        if 0 in ready:
            data = os.read(0, 65536)
            if not data:
                break
            server.sendall(data)
        if server in ready:
            data = server.recv(65536)
            if not data:
                break
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
"""


def _env():
    return {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/local/bin", "COMPOSE_DISABLE_ENV_FILE": "1"}


def _read(*args):
    try:
        result = subprocess.run([_DOCKER, *args], cwd=db.ROOT, env=_env(), timeout=5,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        require(result.returncode == 0 and len(result.stdout) <= 4096, "Studio Docker unavailable")
        return result.stdout.decode().removesuffix("\n")
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise ValueError("Studio Docker unavailable") from None


def _target():
    require(sys.platform == "darwin" and db.ROOT.name == _PROJECT
            and not any(os.getenv(name) for name in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG",
                                                      "COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "FILM_TEST_SOCKET")),
            "Local Studio context required")
    sock = Path.home() / ".docker/run/docker.sock"
    endpoint = "unix://" + str(sock)
    require(_read("context", "inspect", "--format", "{{.Endpoints.docker.Host}}") == endpoint,
            "Local Docker Desktop required")
    info = sock.lstat()
    require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid() and sock.resolve() == sock,
            "Local Docker socket required")
    host = ("--host", endpoint)
    rows = _read(*host, "compose", "-f", "compose.yaml", "ps", "--all", "--no-trunc",
                 "--format", "{{.ID}} {{.Project}} {{.Service}} {{.State}}", "app")
    require(re.fullmatch(r"[0-9a-f]{64} " + re.escape(_PROJECT) + " app running", rows),
            "One running Studio app required")
    container = rows.split()[0]
    labels = " ".join('{{index .Config.Labels "com.docker.compose.' + key + '"}}'
                      for key in ("project", "service", "project.working_dir"))
    identity = _read(*host, "inspect", "--type", "container", "--format",
                     "{{.Id}} {{.State.Status}} " + labels, container)
    require(identity == f"{container} running {_PROJECT} app {db.ROOT}", "Unmatched Studio container")
    return [_DOCKER, *host, "exec", "-i", container, "python", "-I", "-B", "-S", "-c", _RELAY]


def _same_process(client):
    # Darwin sys/un.h SOL_LOCAL and LOCAL_PEERPID. Deny other processes, including same-user clients.
    return client.getsockopt(0, 0x002) == os.getpid()


def _serve(listener, command, stop):
    children = []
    try:
        while not stop.is_set():
            children = [child for child in children if child.poll() is None]
            try:
                client, _ = listener.accept()
            except TimeoutError:
                continue
            with client:
                try:
                    if not stop.is_set() and len(children) < 8 and _same_process(client):
                        children.append(subprocess.Popen(command, cwd=db.ROOT, env=_env(), close_fds=True,
                                                         stdin=client, stdout=client, stderr=subprocess.DEVNULL))
                except OSError:
                    # libpq receives EOF. Never log database traffic or Docker errors.
                    continue
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


@contextmanager
def studio():
    """Scope db.connect() to this worker. No service, TCP listener or environment mutation."""
    require(db._socket_override.get() is None, "Nested bridge refused")
    command = _target()
    # A short path is needed for Darwin sockaddr_un, irrespective of the user's TMPDIR.
    with TemporaryDirectory(dir="/tmp", prefix="pictal-") as folder, socket.socket(socket.AF_UNIX) as listener:
        path = Path(folder)
        path.chmod(0o700)
        listener.bind(str(path / _PG))
        (path / _PG).chmod(0o600)
        listener.listen(8)
        listener.settimeout(0.05)
        stop = Event()
        thread = Thread(target=_serve, args=(listener, command, stop), daemon=False)
        thread.start()
        token = db._socket_override.set((current_thread(), path))
        try:
            yield
        finally:
            db._socket_override.reset(token)
            stop.set()
            thread.join()
