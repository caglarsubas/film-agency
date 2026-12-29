"""Local, synthetic queue output checks. No upload, panel write or acceptance."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from psycopg.types.json import Jsonb

from m3 import contract as m
from .queue_service import completed_trial

PACKAGE = Path(__file__).resolve().parents[2]
QC = PACKAGE / 'film-agency-qc'


def _paths(data_root, scope, sha):
    root = Path(data_root).resolve(strict=True)
    m.require(not root.is_relative_to(PACKAGE), 'Veri dizini kodun dışında olmalı.')
    m.require(re.fullmatch(r'[a-f0-9]{64}', sha), 'Geçersiz kaynak özeti.')
    for code in (scope.project, scope.work):
        m.require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,59}', code), 'Geçersiz kapsam.')
    project = root / 'projects' / scope.project
    video = project / 'media' / sha / 'source.mp4'
    out = project / 'qc'
    m.require(video.resolve() == video and video.is_file(), 'Yerel MP4 bulunamadı.')
    m.require((out / scope.work / str(scope.attempt)).resolve() == out / scope.work / str(scope.attempt),
              'Bağlı QC dizini kullanılamaz.')
    return video, out


def _check_bytes(video, size, sha):
    m.require(type(size) is int and size > 0 and video.stat().st_size == size, 'Dosya boyutu farklı.')
    with video.open('rb') as stream:
        m.require(file_digest(stream, 'sha256').hexdigest() == sha, 'Yerel içerik farklı.')


def _inspect(video, height):
    # Decode the actual video stream, excluding cover art. Never follow remote URLs.
    proc = subprocess.run([
        'ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov',
        '-select_streams', 'V:0', '-count_frames', '-show_entries',
        'stream=nb_frames,nb_read_frames,width,height:format=duration:format_tags=major_brand',
        '-of', 'json', str(video),
    ], capture_output=True, timeout=300)
    m.require(proc.returncode == 0 and not proc.stderr, 'Video okunamadı.')
    info = json.loads(proc.stdout)
    fmt = info['format']
    brand = fmt.get('tags', {}).get('major_brand', '')
    m.require(re.fullmatch(r'isom|iso[2-9]|mp4[12]|avc1|dash', brand) and info['streams'],
              'Video içeren MP4 bekleniyor.')
    stream = info['streams'][0]
    frames = int(stream.get('nb_read_frames', 0))
    m.require(0 < frames <= 7200 and frames == int(stream.get('nb_frames', frames))
              and 0 < float(fmt.get('duration', 0)) <= 300, 'Kareler veya süre doğrulanamadı.')
    m.require(stream['height'] == height and stream['width'] > 0, 'Çözünürlük rotayla farklı.')
    return dict(width=stream['width'], height=height, frames=frames, format='mp4')


def verify_output(conn, scope: m.Scope, trial_id: str, data_root, *,
                  provider_job: str, expected_size: int, expected_sha: str):
    """Attest an existing local fixture against an independently supplied size and digest."""
    trial, cost = completed_trial(conn, scope, trial_id)
    m.require(trial.provider_job == provider_job, "Sağlayıcı işi farklı.")
    video, _ = _paths(data_root, scope, expected_sha)
    _check_bytes(video, expected_size, expected_sha)
    height = conn.execute('SELECT height FROM queue_trials WHERE trial_id=%s', (trial_id,)).fetchone()['height']
    media = _inspect(video, height)
    record = m.receipt(trial, scope, provider_job, expected_sha, video.read_bytes(), cost)
    record.update(**media, bytes=expected_size)
    conn.execute('''INSERT INTO output_receipts(trial_id, sha, receipt) VALUES (%s, %s, %s)
                    ON CONFLICT (trial_id) DO NOTHING''', (trial_id, expected_sha, Jsonb(record)))
    saved = conn.execute('SELECT receipt FROM output_receipts WHERE trial_id=%s', (trial_id,)).fetchone()
    m.require(saved['receipt'] == record, 'Bu denemede farklı bir sonuç var.')
    return record


def _lookup(conn, scope, trial_id):
    completed_trial(conn, scope, trial_id)
    row = conn.execute('''SELECT r.receipt, l.source FROM output_receipts r
                          LEFT JOIN fixture_library_links l USING (trial_id, sha)
                          WHERE trial_id=%s FOR UPDATE OF r''', (trial_id,)).fetchone()
    m.require(row, 'Doğrulanmış çıktı yok.')
    record = row['receipt']
    take = {key: record[key] for key in ('work', 'attempt', 'scene', 'plan', 'take', 'sha')}
    take['source'] = row['source'] or ''
    return record, take


def take_payload(conn, scope: m.Scope, trial_id: str):
    """Fixture projection only. With no exact library link the take remains local."""
    _, take = _lookup(conn, scope, trial_id)
    return take if take['source'] else None


def _run_scanner(manifest, video, out):
    python = QC / '.venv' / 'bin' / 'python'
    out.mkdir(mode=0o700, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        path = Path(tmp) / 'list.json'
        path.write_bytes(manifest)
        run = subprocess.run([
            str(python) if python.exists() else sys.executable, '-B', str(QC / 'scan.py'),
            str(path), '--media', str(video.parent), '--out', str(out), '--metadata-only',
        ], capture_output=True, text=True, timeout=300)
        m.require(run.returncode == 0 and run.stdout.strip(), 'Yerel QC tamamlanamadı.')
        return Path(run.stdout.strip().splitlines()[-1])


def scan_verified(conn, scope: m.Scope, trial_id: str, data_root):
    """Run independent scan.py once per exact qc-list-1 and recheck saved results on replay."""
    record, take = _lookup(conn, scope, trial_id)
    video, out = _paths(data_root, scope, record['sha'])
    _check_bytes(video, record['bytes'], record['sha'])
    active = conn.execute('''SELECT active FROM applications
                             WHERE project_id=%s AND work_id=%s AND attempt=%s''',
                          (scope.project, scope.work, scope.attempt)).fetchone()['active']
    header = {key: record[key] for key in ('work', 'attempt', 'revision', 'edition')}
    target = {key: take[key] for key in ('scene', 'plan', 'take', 'sha', 'source')}
    manifest = json.dumps(dict(
        format='qc-list-1', **header, active=active,
        plans=[dict(id=scope.plan, scene=scope.scene)], takes=[target],
    ), sort_keys=True).encode()
    key = trial_id, sha256(manifest).hexdigest()
    cached = conn.execute('SELECT report_sha FROM qc_reports WHERE trial_id=%s AND manifest_sha=%s',
                          key).fetchone()
    destination = out / scope.work / str(scope.attempt)
    path = (destination / (cached['report_sha'][:16] + '.json') if cached
            else _run_scanner(manifest, video, out))
    m.require(path.parent == destination and path.resolve() == path and path.is_file(), 'QC raporu bulunamadı.')
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    m.require(path.name == digest[:16] + '.json' and (not cached or cached['report_sha'] == digest),
              'QC raporu değişti.')
    report = json.loads(data)
    m.require(report.get('format') == 'film-qc-1' and all(report.get(k) == v for k, v in header.items())
              and len(report.get('clips', [])) == 1, 'QC başvurusu farklı.')
    clip = report['clips'][0]
    m.require(all(clip.get(k) == v for k, v in target.items())
              and all(clip.get(k) == record[k] for k in ('frames', 'width', 'height')), 'QC kaynağı farklı.')
    if not cached:
        conn.execute('INSERT INTO qc_reports(trial_id, manifest_sha, report_sha) VALUES (%s, %s, %s)',
                     (*key, digest))
    return report
