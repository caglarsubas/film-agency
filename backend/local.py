"""Run a private local PostgreSQL cluster and isolated tests without Docker."""
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from psycopg import sql

from backend import db


def _pg(command, *args):
    # No ambient PostgreSQL settings, even when another project is open.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    subprocess.run([command, *map(str, args)], env=env, check=True, cwd=db.ROOT)


def _cluster():
    root = db.data_root()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    cluster = root / "postgres"
    sock = db.socket_dir()
    if sock != root / "socket" or sock.is_symlink() or cluster.is_symlink():
        raise ValueError("Beklenmeyen veri dizini veya soket.")
    sock.mkdir(exist_ok=True, mode=0o700)
    if sock.stat().st_mode & 0o077 or sock.stat().st_uid != os.getuid():
        raise ValueError("Soket dizini bu kullanıcıya özel olmalı.")
    if len(os.fsencode(sock)) > 85 or any(c in str(sock) for c in "',\n\\"):
        raise ValueError("Kısa ve sade bir veri yolu seçin.")
    if cluster.exists() and not (root / ".film-agency-local").is_file():
        raise ValueError("Bu dizinde farklı bir PostgreSQL kurulumu var.")
    return cluster, sock


def start():
    cluster, sock = _cluster()
    if not cluster.exists():
        _pg("initdb", "-D", cluster, "-U", db.USER, "--no-instructions", "--locale=C",
            "-E", "UTF8", "--auth-local=trust", "--auth-host=reject")
        with (cluster / "postgresql.conf").open("a") as f:
            f.write(f"\nlisten_addresses = ''\nunix_socket_directories = '{sock}'\n")
            f.write("unix_socket_permissions = 0700\nlog_statement = 'none'\nlog_min_error_statement = 'panic'\n")
        (cluster.parent / ".film-agency-local").touch(mode=0o600, exist_ok=False)
    if not (cluster / "postmaster.pid").exists():
        _pg("pg_ctl", "-D", cluster, "-l", cluster / "local.log", "-w", "start")
    with db.connect("postgres", autocommit=True) as conn:
        if Path(conn.execute("SHOW data_directory").fetchone()["data_directory"]).resolve() != cluster:
            raise RuntimeError("Veritabanı dizini uyuşmuyor.")
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db.DATABASE,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db.DATABASE)))
    db.initialize()


def stop():
    cluster, _ = _cluster()
    if (cluster / "postmaster.pid").exists():
        _pg("pg_ctl", "-D", cluster, "-w", "-m", "fast", "stop")


@contextmanager
def temporary_cluster():
    with tempfile.TemporaryDirectory(prefix="film-", dir="/tmp") as temp:
        root = Path(temp).resolve()
        override = {"FILM_TEST_SOCKET": str(root / "socket"), "FILM_DATA_DIR": str(root)}
        previous = {k: os.environ.get(k) for k in override}
        os.environ.update(override)
        try:
            start()
            yield root
        finally:
            try:
                stop()
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value


def backup():
    directory = db.data_root() / "backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / datetime.now().strftime("film-%Y%m%d-%H%M%S-%f.dump")
    with path.open("xb") as out:
        subprocess.run(["pg_dump", "-h", str(db.socket_dir()), "-p", "5432", "-U", db.USER,
                        "-Fc", "-d", db.DATABASE], check=True, stdout=out,
                       env={k:v for k,v in os.environ.items() if not k.startswith("PG")})
    return path


def restore_copy(path):
    # Always create a new DB. Never clean or replace the original.
    clone = datetime.now().strftime("film_restore_%Y%m%d_%H%M%S_%f")
    with db.connect("postgres", autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(clone)))
    _pg("pg_restore", "-h", db.socket_dir(), "-p", 5432, "-U", db.USER, "-d", clone,
        "--no-owner", "--exit-on-error", "--single-transaction", Path(path).resolve(strict=True))
    return clone


def main(args):
    os.umask(0o077)
    if args == ["start"]:
        start()
    elif args == ["stop"]:
        stop()
    elif args == ["backup"]:
        print(backup())
    elif len(args) == 2 and args[0] == "restore-copy":
        print(restore_copy(args[1]))
    elif args and args[0] == "test":
        with temporary_cluster():
            tests = ["-v", *args[1:]] if args[1:] else ["discover", "-v", "-s", "backend/tests"]
            subprocess.run([sys.executable, "-B", "-m", "unittest", *tests],
                           check=True, cwd=db.ROOT)
    else:
        raise SystemExit("python -m backend.local start | stop | backup | restore-copy FILE | test [TEST]")


if __name__ == "__main__":
    main(sys.argv[1:])
