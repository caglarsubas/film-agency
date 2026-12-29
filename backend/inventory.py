"""Rehearse synthetic metadata imports without opening, copying or storing media."""
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Iterable

from backend import db
from m3.contract import require


@dataclass(frozen=True)
class Entry:
    source_id: str
    version: str
    name: str
    size_bytes: int
    sha: str | None = None


@dataclass(frozen=True)
class Match:
    """Independent fixture binding. Never inferred from an entry's name."""
    project_id: str
    source_id: str
    version: str
    work_id: str
    attempt: int
    raw: bytes


def _index(rows):
    indexed = {}
    for row in rows:
        key = row.source_id, row.version
        require(all(isinstance(v, str) and v.strip() and '\x00' not in v for v in key),
                'Kaynak kimliği ve sürümü gerekli.')
        require(indexed.setdefault(key, row) == row, 'Listede çelişkili kaynak sürümü.')
    return indexed


def _store(conn, project, entry, match):
    key = project, entry.source_id, entry.version
    require(isinstance(entry.name, str) and entry.name.strip() and '\x00' not in entry.name
            and type(entry.size_bytes) is int and 0 <= entry.size_bytes < 2**63, 'Geçersiz dosya bilgisi.')
    require(entry.sha is None or isinstance(entry.sha, str) and re.fullmatch('[a-f0-9]{64}', entry.sha),
            'Geçersiz SHA-256.')
    if match:
        require(match.project_id == project and type(match.attempt) is int
                and isinstance(match.work_id, str), 'Farklı yapım veya başvuru.')
        db.scope_for(conn, project, match.work_id, match.attempt)
        require(isinstance(match.raw, bytes) and len(match.raw) == entry.size_bytes
                and sha256(match.raw).hexdigest() == entry.sha, 'Kaynak içeriği doğrulanamadı.')

    inserted = conn.execute('''INSERT INTO inventory_preview
        (project_id, source_id, version, name, size_bytes, sha) VALUES (%s,%s,%s,%s,%s,%s)
        ON CONFLICT DO NOTHING''', (*key, entry.name, entry.size_bytes, entry.sha)).rowcount
    old = conn.execute('''SELECT name, size_bytes, sha, work_id, attempt FROM inventory_preview
        WHERE project_id=%s AND source_id=%s AND version=%s FOR UPDATE''', key).fetchone()
    require(old['name'] == entry.name and old['size_bytes'] == entry.size_bytes
            and (old['sha'] is None or entry.sha is None or old['sha'] == entry.sha),
            'Aynı sürümde farklı kaynak bilgisi.')
    if match and old['work_id'] is not None:
        require((old['work_id'], old['attempt']) == (match.work_id, match.attempt),
                'Bu sürüm başka bir başvuruya bağlı.')
    # A later verified match may resolve a pending row. Replays never remove a binding.
    work = match.work_id if match else old['work_id']
    attempt = match.attempt if match else old['attempt']
    digest = old['sha'] or entry.sha
    if work != old['work_id'] or digest != old['sha']:
        conn.execute('''UPDATE inventory_preview SET sha=%s, work_id=%s, attempt=%s
            WHERE project_id=%s AND source_id=%s AND version=%s''', (digest, work, attempt, *key))
    return inserted, work is not None


def rehearse(conn, project_id: str, entries: Iterable[Entry], matches: Iterable[Match] = ()):
    """Atomically persist only metadata. Totals describe distinct keys in this batch."""
    rows, links = _index(entries), _index(matches)
    require(links.keys() <= rows.keys(), 'Listede bulunmayan kaynak eşleşmesi.')
    inserted = matched = 0
    with conn.transaction():
        require(conn.execute('SELECT 1 FROM projects WHERE project_id=%s FOR SHARE', (project_id,)).fetchone(),
                'Yapım bulunamadı.')
        for key in sorted(rows):
            added, bound = _store(conn, project_id, rows[key], links.get(key))
            inserted += added
            matched += bound
    return dict(total=len(rows), inserted=inserted, matched=matched, pending=len(rows) - matched)


def demo(conn):
    first = b'synthetic note A'
    second = b'synthetic note B'
    entries = [
        Entry('demo-a', '1', 'S04.txt', len(first), sha256(first).hexdigest()),
        Entry('demo-b', '1', 'S04.txt', len(second), sha256(second).hexdigest()),
        Entry('demo-c', '1', 'S06.txt', 42),
    ]
    # A misleading filename must not override an independently verified binding.
    return rehearse(conn, 'D01', entries, [Match('D01', 'demo-a', '1', 'D01-S06', 2, first)])


if __name__ == '__main__':
    with db.connect() as connection:
        result = demo(connection)
    print('Sentetik prova · {total} kayıt · {inserted} yeni · {matched} eşleşen · {pending} bekleyen'.format(**result))
