"""Synthetic Unix sockets and Docker identity fixtures. Never contact Docker or PostgreSQL."""
from contextvars import copy_context
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from araclar import pilot_socket as bridge
from backend import db


class TargetTests(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory(dir="/tmp"))).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(home), TEST_SECRET="private-value", clear=True))
        self.enterContext(patch.object(bridge, "sys", SimpleNamespace(platform="darwin")))
        root = home / "film-agency-dev"
        self.enterContext(patch.object(db, "ROOT", root))
        sock = home / ".docker/run/docker.sock"
        sock.parent.mkdir(parents=True)
        self.enterContext(socket.socket(socket.AF_UNIX)).bind(str(sock))
        self.endpoint = "unix://" + str(sock)
        self.container = "a" * 64
        self.ps = f"{self.container} film-agency-dev app running"
        self.labels = f"{self.container} running film-agency-dev app {root}"
        self.real_read = bridge._read
        self.read = self.enterContext(patch.object(bridge, "_read"))

    def test_only_the_pinned_running_app_receives_stdin(self):
        self.read.side_effect = [self.endpoint, self.ps, self.labels]
        cmd = bridge._target()
        self.assertEqual(cmd[:6], [bridge._DOCKER, "--host", self.endpoint, "exec", "-i", self.container])
        self.assertEqual(cmd[6:], ["python", "-I", "-B", "-S", "-c", bridge._RELAY])
        context, ps, inspect = [call.args for call in self.read.call_args_list]
        self.assertEqual(context[:2], ("context", "inspect"))
        self.assertEqual(ps[:3], ("--host", self.endpoint, "compose"))
        self.assertEqual(ps[-1], "app")
        self.assertEqual(inspect[:3], ("--host", self.endpoint, "inspect"))
        self.assertEqual(inspect[-1], self.container)
        self.assertNotIn(".Config.Env", inspect[-2])
        self.assertNotIn("TEST_SECRET", bridge._env())

    def test_remote_or_changed_context_never_reaches_compose(self):
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "COMPOSE_PROJECT_NAME",
                    "COMPOSE_FILE", "FILM_TEST_SOCKET"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "other"}), self.assertRaises(ValueError):
                bridge._target()
        self.read.assert_not_called()
        self.read.return_value = "ssh://remote"
        with self.assertRaises(ValueError):
            bridge._target()
        self.assertEqual(self.read.call_count, 1)

    def test_ambiguous_foreign_and_stopped_containers_are_rejected(self):
        for source, mutations in (
            (self.ps, ("", self.ps + "\n" + self.ps, self.ps.replace(self.container, "a" * 12),
                       self.ps.replace("app", "db"), self.ps.replace("running", "exited"),
                       self.ps.replace("film-agency-dev", "another"))),
            (self.labels, (self.labels + "-other", self.labels.replace("running", "paused"),
                           self.labels.replace(self.container, "b" * 64), self.labels.replace("app", "db")))
        ):
            for bad in mutations:
                self.read.side_effect = [self.endpoint, bad] if source == self.ps else [self.endpoint, self.ps, bad]
                with self.subTest(value=bad), self.assertRaises(ValueError):
                    bridge._target()

    def test_docker_diagnostics_are_private(self):
        with patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=1, stdout=b"secret")) as run:
            with self.assertRaisesRegex(ValueError, "^Studio Docker unavailable$"):
                self.real_read("context", "inspect")
            opts = run.call_args.kwargs
            self.assertEqual(opts["stderr"], subprocess.DEVNULL)
            self.assertEqual(opts["stdin"], subprocess.DEVNULL)
            self.assertNotIn("TEST_SECRET", opts["env"])


class SocketTests(TestCase):
    def setUp(self):
        self.initial = db.socket_dir()
        self.target = self.enterContext(patch.object(bridge, "_target"))
        if sys.platform != "darwin":
            self.enterContext(patch.object(bridge, "_same_process", return_value=True))

    def test_short_lived_binary_streams_are_independent_and_private(self):
        with TemporaryDirectory(dir="/tmp") as folder, socket.socket(socket.AF_UNIX) as fake:
            path = folder + "/synthetic"
            fake.bind(path)
            fake.listen(2)
            fake.settimeout(3)
            script = bridge._RELAY.replace("/var/run/postgresql/.s.PGSQL.5432", path)
            self.target.return_value = [sys.executable, "-I", "-B", "-S", "-c", script]
            env = dict(os.environ)
            with bridge.studio():
                location = db.socket_dir()
                self.assertEqual(location.stat().st_mode & 0o777, 0o700)
                endpoint = location / ".s.PGSQL.5432"
                self.assertTrue(endpoint.is_socket())
                self.assertEqual(endpoint.stat().st_mode & 0o777, 0o600)
                self.assertEqual(env, dict(os.environ))
                other = []
                worker = Thread(target=copy_context().run, args=(lambda: other.append(db.socket_dir()),))
                worker.start()
                worker.join()
                self.assertEqual(other, [self.initial])
                with self.assertRaises(ValueError), bridge.studio():
                    self.fail("nested socket")
                for prefix in (b"\x00", b"\xff"):
                    with socket.socket(socket.AF_UNIX) as client:
                        client.settimeout(3)
                        client.connect(str(endpoint))
                        client.sendall(prefix + b"\r\n\x00")
                        with fake.accept()[0] as server:
                            server.settimeout(3)
                            self.assertEqual(server.recv(4), prefix + b"\r\n\x00")
                            server.sendall(b"\xff\x00" + prefix)
                            self.assertEqual(client.recv(3), b"\xff\x00" + prefix)
            self.assertEqual(db.socket_dir(), self.initial)
            self.assertFalse(location.exists())
            self.assertEqual(env, dict(os.environ))

    def test_foreign_process_rejected_before_spawn(self):
        with patch.object(bridge, "_same_process", return_value=False), patch.object(subprocess, "Popen") as spawn:
            with bridge.studio(), socket.socket(socket.AF_UNIX) as client:
                client.settimeout(2)
                client.connect(str(db.socket_dir() / bridge._PG))
                self.assertEqual(client.recv(1), b"")
            spawn.assert_not_called()

    def test_exception_cleans_up_open_stream_and_resets_context(self):
        self.target.return_value = [sys.executable, "-I", "-B", "-S", "-c",
                                    "import os, time; os.write(1, b'x'); time.sleep(10)"]
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(3)
            with self.assertRaisesRegex(ValueError, "synthetic"):
                with bridge.studio():
                    location = db.socket_dir()
                    client.connect(str(location / bridge._PG))
                    self.assertEqual(client.recv(1), b"x")
                    raise ValueError("synthetic")
            self.assertEqual(client.recv(1), b"")
            self.assertFalse(location.exists())
            self.assertEqual(db.socket_dir(), self.initial)
