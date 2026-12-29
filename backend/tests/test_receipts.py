"""Real PostgreSQL and local FFmpeg over generated color frames only."""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from psycopg.errors import CheckViolation, ForeignKeyViolation

from backend import db, queue_service as queue, receipts
from m3.contract import choose


class TestReceipts(TestCase):
    def setUp(self):
        self.assertTrue(os.environ.get('FILM_TEST_SOCKET'), 'İzole test veritabanı gerekli.')
        self.conn = self.enterContext(db.connect())
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.scope = db.scope_for(self.conn, 'D01', 'D01-S04', 2, take='T-QC')
        test = queue.simulate_route(self.conn, self.scope, choose('HappyWan', 480, 'standard'), str(uuid4()))
        self.trial = test['trial_id']
        self.external = 'mock-' + self.trial
        self.args = self.conn, self.scope, self.trial
        self.media = self.root / 'projects' / self.scope.project / 'media'
        self.media.mkdir(parents=True)

    def complete(self, cost='0.15'):
        queue.claim(*self.args, str(uuid4()))
        queue.record_event(*self.args, 'sent', self.external)
        queue.record_event(*self.args, 'completed', self.external, actual=cost)

    def fixture(self, color='blue', height=480):
        path = self.root / (color + '.mp4')
        subprocess.run([
            'ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi',
            '-i', f'color=c={color}:s=640x{height}:r=24', '-frames:v', '4', '-an', '-vcodec', 'mpeg4',
            str(path),
        ], check=True, timeout=15)
        sha = sha256(path.read_bytes()).hexdigest()
        folder = self.media / sha
        folder.mkdir()
        video = path.rename(folder / 'source.mp4')
        return dict(expected_sha=sha, expected_size=video.stat().st_size, provider_job=self.external)

    def verify(self, params):
        return receipts.verify_output(*self.args, self.root, **params)

    def test_requires_completed_trial_and_known_cost(self):
        params = self.fixture()
        with self.assertRaises(ValueError):
            self.verify(params)
        self.complete(cost=None)
        with self.assertRaises(ValueError):
            self.verify(params)
        queue.record_event(*self.args, 'completed', self.external, actual='0.15')
        self.assertEqual(self.verify(params)['actual_usd'], '0.15')

    def test_wrong_job_scope_size_digest_or_video_rejected(self):
        self.complete()
        params = self.fixture()
        another = db.scope_for(self.conn, 'D02', 'D02-S04', 2, take=self.scope.take)
        for scope in (another, replace(self.scope, plan='P02'), replace(self.scope, attempt=1)):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                receipts.verify_output(self.conn, scope, self.trial, self.root, **params)
        for change in (dict(expected_size=1), dict(provider_job='mock-other')):
            with self.assertRaises(ValueError):
                self.verify({**params, **change})
        video = self.media / params['expected_sha'] / 'source.mp4'
        video.write_bytes(b'x' * params['expected_size'])
        with self.assertRaises(ValueError):
            self.verify(params)
        digest = sha256(video.read_bytes()).hexdigest()
        folder = self.media / digest
        folder.mkdir()
        video.rename(folder / 'source.mp4')
        with self.assertRaises(ValueError):
            self.verify({**params, 'expected_sha': digest})
        with self.assertRaises(ValueError):
            self.verify(self.fixture('green', height=240))
        with self.assertRaises(ValueError):
            receipts.take_payload(*self.args)

    def test_local_only_and_minimal_library_projection(self):
        self.complete()
        params = self.fixture()
        record = self.verify(params)
        self.assertEqual(record, self.verify(params))
        self.assertFalse(record['allowed'])
        self.assertEqual(record['quality'], 'not_reviewed')
        self.assertIsNone(receipts.take_payload(*self.args))
        with self.assertRaises(ValueError):
            self.verify(self.fixture('red'))
        insert = 'INSERT INTO fixture_library_links(trial_id, sha, source) VALUES (%s,%s,%s)'
        for exc, sha, source in ((CheckViolation, record['sha'], '/tmp/local'),
                                 (CheckViolation, record['sha'], 'https://example.invalid/private'),
                                 (ForeignKeyViolation, 'f' * 64, 'libfile_fixture_correct')):
            with self.assertRaises(exc), self.conn.transaction():
                self.conn.execute(insert, (self.trial, sha, source))
        self.conn.execute(insert, (self.trial, record['sha'], 'libfile_fixture_correct'))
        self.assertEqual(receipts.take_payload(*self.args), dict(
            work='D01-S04', attempt=2, scene='S04', plan='P01', take='T-QC',
            sha=record['sha'], source='libfile_fixture_correct'))
        with self.assertRaises(ValueError):
            receipts.take_payload(self.conn, db.scope_for(self.conn, 'D01', 'D01-S06', 2), self.trial)

    def test_sibling_scanner_cache_and_changed_bytes(self):
        self.complete()
        record = self.verify(self.fixture())
        report = receipts.scan_verified(*self.args, self.root)
        clip, = report['clips']
        self.assertEqual(report['format'], 'film-qc-1')
        self.assertEqual((clip['sha'], clip['source'], clip['frames']), (record['sha'], '', 4))
        self.assertTrue(all(n['state'] in {'Şüpheli', 'Doğrulanamadı'} for n in clip['notes']))
        path, = (self.media.parent / 'qc/D01-S04/2').glob('*.json')
        with patch.object(receipts, '_run_scanner', side_effect=AssertionError('Yinelenen tarama')):
            self.assertEqual(receipts.scan_verified(*self.args, self.root), report)
            path.write_bytes(b'{}')
            with self.assertRaises(ValueError):
                receipts.scan_verified(*self.args, self.root)
            (self.media / record['sha'] / 'source.mp4').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                receipts.scan_verified(*self.args, self.root)
