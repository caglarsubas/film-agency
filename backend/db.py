"""Local PostgreSQL only. Use a private Unix socket, never ambient connection URLs."""
from contextvars import ContextVar
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import current_thread

import psycopg
from psycopg.rows import dict_row

from m3.contract import Scope

ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((ROOT / "kurallar/kabul.json").read_text(encoding="utf-8"))["rules"]
EDITION = sha256((ROOT / "kurallar/Film_Agency_Altin_Kurallar.md").read_bytes()).hexdigest()
DATABASE = "film_agency"
USER = "film_app"
_socket_override = ContextVar("studio_db_socket", default=None)


def data_root():
    root = Path(os.getenv("FILM_DATA_DIR", "~/FilmAgencyData")).expanduser().resolve()
    if root.is_relative_to(ROOT.parent) or root == Path.home() or root == Path("/"):
        raise ValueError("Kod dizini dışında ayrı bir veri klasörü seçin.")
    return root


def socket_dir():
    override = _socket_override.get()
    if override is not None and override[0] is current_thread():
        return override[1]
    return Path(os.getenv("FILM_TEST_SOCKET") or os.getenv("FILM_SOCKET") or data_root() / "socket")


def connect(dbname=DATABASE, *, autocommit=False):
    path = socket_dir()
    if not path.is_absolute() or "," in str(path):
        raise ValueError("Yerel soket dizini gerekli.")
    return psycopg.connect(host=str(path), hostaddr="", port=5432, dbname=dbname, user=USER,
                           connect_timeout=3, row_factory=dict_row, autocommit=autocommit)


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(70425201)")
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                    version text PRIMARY KEY, digest text NOT NULL, applied_at timestamptz DEFAULT now())""")
    applied = {r["version"]: r["digest"] for r in conn.execute("SELECT * FROM schema_migrations")}
    files = sorted((ROOT / "backend/migrations").glob("[0-9][0-9][0-9]_*.sql"))
    if set(applied).difference(f.name for f in files):
        raise RuntimeError("Bu veritabanı farklı bir şema sürümünde.")
    for path in files:
        raw = path.read_bytes()
        digest = sha256(raw).hexdigest()
        if path.name in applied:
            if applied[path.name] != digest:
                raise RuntimeError(f"Uygulanmış geçiş değiştirildi: {path.name}")
            continue
        conn.execute(raw.decode("utf-8"))
        conn.execute("INSERT INTO schema_migrations(version,digest) VALUES (%s,%s)", (path.name, digest))


def seed(conn):
    """Only fictional examples. Repeated starts never replace work or decisions."""
    fixtures = [
        ("D01", "Kıyı Hattı", "S04", "İskelede bekleyiş", "Yolcu, iskeledeki sarı çizgiden ayrılmadan vapuru izler.",
         {"cast", "wear", "dynamic", "audio", "ai", "digital"}),
        ("D01", "Kıyı Hattı", "S06", "Son vapur", "Vapur iskeleden uzaklaşırken yolcu biletini katlar.",
         {"cast", "props", "wear", "dynamic", "audio", "ai", "digital"}),
        ("D02", "Kayıp Frekans", "S04", "Yayın odası", "Sunucu mikrofonu kapatır. Kayıt ışığı bir an daha yanar.",
         {"cast", "props", "voice", "audio", "ai", "digital"}),
    ]
    for project, name, scene, title, summary, flags in fixtures:
        work = f"{project}-{scene}"
        conn.execute("INSERT INTO projects VALUES (%s,%s) ON CONFLICT DO NOTHING", (project, name))
        conn.execute("INSERT INTO episodes VALUES (%s,'E01') ON CONFLICT DO NOTHING", (project,))
        added = conn.execute("""INSERT INTO works VALUES (%s,%s,'E01',%s,%s,2)
                                ON CONFLICT DO NOTHING RETURNING work_id""", (project, work, scene, title))
        # Map just the known synthetic examples. Never guess a mapping by scene.
        conn.execute("""INSERT INTO panel_mapping VALUES (%s,%s,%s)
                        ON CONFLICT (project_id,work_id) DO NOTHING""", (project, work, f"demo-{work}"))
        if not added.fetchone():
            continue
        active = [r["id"] for r in RULES if r["when"] == "*" or r["when"] in flags]
        for attempt, result, desc in [(1, "DÜZELT", f"{title} için bakış yönü ve çıkış noktası eksik."),
                                      (2, "GEÇER", summary)]:
            conn.execute("""INSERT INTO applications VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                         (project, work, attempt, f"v{attempt}", EDITION, f"demo-{work}-{attempt}",
                          result, desc, active))


def scope_for(conn, project_id, work_id, attempt, plan="P01", take="T01"):
    row = conn.execute("""SELECT w.episode_id, p.name, w.scene, a.revision, a.edition, a.epoch
        FROM works w JOIN projects p USING (project_id)
        JOIN applications a USING (project_id,work_id)
        WHERE w.project_id=%s AND w.work_id=%s AND w.current_attempt=a.attempt AND a.attempt=%s
        FOR SHARE OF w, a""", (project_id, work_id, attempt)).fetchone()
    if not row:
        raise ValueError("Güncel çalışma ve başvuru eşleşmedi.")
    return Scope(project_id, row["episode_id"], row["name"], work_id, attempt,
                 row["revision"], row["edition"], row["epoch"], row["scene"], plan, take, "ai_video")


def initialize():
    with connect() as conn:
        migrate(conn)
        seed(conn)


if __name__ == "__main__":
    initialize()
