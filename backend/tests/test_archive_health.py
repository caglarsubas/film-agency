"""Read-only archive checks against temporary receipts and synthetic bytes only."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import archive_health
from backend.library import ArchivedTake
from backend.main import app


BASE = "/api/archive-health/"
SOURCES = ("catalog", "drafts", "takes")
PROVIDERS = ("higgsfield", "brioi", "loopling", "other")
MEDIA = dict(frames=12, fps=24.0, width=160, height=96)


def digest(data):
    return sha256(data).hexdigest()


def snapshot(folder):
    """Detect file creation, removal, edits, replacements and changed links."""
    result = {}
    for path in folder.rglob("*"):
        info = path.lstat()
        content = os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else None
        result[path.relative_to(folder)] = (info.st_ino, info.st_mode, info.st_mtime_ns, content)
    return result


class ArchiveHealthTests(TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.temp / "private-sentinel"
        for folder in ("media", "receipts", "incoming", "takes"):
            (self.root / folder).mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        self.headers = {"X-Session-Id": str(uuid4())}
        self.secret = "private-sentinel"
        self.catalog = self.root / "catalog.json"
        self.original = self.root / "media/private-sentinel.mp4"
        self.original.write_bytes(b"original")
        text = dict(en=self.secret, tr=self.secret)
        source = dict(path="media/private-sentinel.mp4", size=8, sha256=digest(b"original"))
        cut = dict(id="secret-cut", group="cut", title=text, description=text, source=source, **MEDIA)
        self.second = self.root / "media/another.mp4"
        self.second.write_bytes(b"second")
        take = cut | dict(id="another", group="take", provider="loopling",
                          source=dict(path="media/another.mp4", size=6, sha256=digest(b"second")))
        work = dict(id="scene", title=self.secret, revision="v2", stage="review",
                    summary=text, next=text, notes=[], clips=[cut, take])
        poster = dict(path="media/poster.jpg", size=4, sha256=digest(b"art!"))
        project = dict(id="project", title=self.secret, subtitle=self.secret,
                       kind="film", works=[work], poster=poster)
        self.catalog.write_text(json.dumps(dict(version=1, projects=[project])))

    def draft(self, data):
        key = str(uuid4())
        record = dict(id=key, sha256=digest(data), bytes=len(data), created=100,
                      model=self.secret, **MEDIA)
        receipt = self.root / "receipts" / f"{key}.json"
        receipt.write_text(json.dumps(record))
        video = self.root / "incoming" / f"{key}.mp4"
        video.write_bytes(data)
        return receipt, video

    def take(self, data, provider="brioi", revision="v2"):
        row = ArchivedTake(project="project", work="scene", revision=revision, model=self.secret,
                           provider=provider, plan="P01", take="T" + uuid4().hex[:8],
                           sha256=digest(data), size=len(data), **MEDIA)
        receipt = self.root / "takes" / f"{row.key}.json"
        receipt.write_text(row.model_dump_json())
        video = receipt.with_suffix(".mp4")
        video.write_bytes(data)
        return receipt, video

    def get(self, source, status=200):
        before = snapshot(self.temp)
        response = self.client.get(BASE + source, headers=self.headers)
        self.assertEqual(snapshot(self.temp), before)
        self.assertEqual(response.status_code, status)
        self.assertNotIn(str(self.temp), response.text)
        self.assertNotIn(self.secret, response.text)
        self.assertNotRegex(response.text, r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-|[0-9a-fA-F]{32}|\.mp4|\.json")
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def report(self, source, *, invalid=0, untracked=0, **providers):
        result = self.get(source)
        self.assertIs(result["allowed"], False)
        checked = result.pop("checked_at")
        self.assertIs(type(checked), int)
        self.assertGreater(checked, 0)
        counts = {name: dict(verified=0, verified_bytes=0, missing=0, changed=0, unreadable=0)
                  for name in PROVIDERS}
        for name, values in providers.items():
            counts[name].update(values)
        for values in result["providers"].values():
            self.assertTrue(all(type(n) is int for n in values.values()))
        self.assertEqual(result, dict(source=source, allowed=False, invalid_receipts=invalid,
                                      untracked=untracked, providers=counts))

    def test_requires_a_session_and_accepts_only_known_read_scopes(self):
        for source in SOURCES:
            self.assertEqual(self.client.get(BASE + source).status_code, 422)
            response = self.client.get(BASE + source, headers={"X-Session-Id": self.secret})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(self.secret, response.text)
            self.assertEqual(self.client.post(BASE + source, headers=self.headers).status_code, 405)
        self.assertIn(self.client.get(BASE + "everything", headers=self.headers).status_code, (404, 422))

    def test_only_one_check_per_source_and_local_requests_only(self):
        for header in ({"Sec-Fetch-Site": "cross-site"}, {"Origin": "https://invalid.example"}):
            response = self.client.get(BASE + "catalog", headers=self.headers | header)
            self.assertEqual(response.status_code, 403)
        with archive_health._checks["catalog"]:
            self.get("catalog", 409)
            self.report("drafts")
        self.get("catalog", 200)

    def test_same_size_replacement_during_a_read_is_not_verified(self):
        checksum = archive_health.file_digest
        substitute = self.temp / "replacement"
        substitute.write_bytes(b"replaced")

        def replace_original(stream, algorithm):
            result = checksum(stream, algorithm)
            if substitute.exists():
                substitute.replace(self.original)
            return result

        with patch.object(archive_health, "file_digest", side_effect=replace_original):
            reply = self.client.get(BASE + "catalog", headers=self.headers)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["providers"]["other"]["changed"], 1)
        self.assertEqual(reply.json()["providers"]["other"]["verified"], 0)

    def test_base_catalog_only_and_fresh_hash_after_same_size_edit(self):
        self.take(b"imported")
        self.draft(b"original")
        self.report("catalog", other=dict(verified=1, verified_bytes=8),
                    loopling=dict(verified=1, verified_bytes=6))
        self.original.write_bytes(b"replaced")
        self.second.write_bytes(b"short")
        self.report("catalog", other=dict(changed=1), loopling=dict(changed=1))
        self.second.unlink()
        self.original.unlink()
        target = self.temp / "elsewhere.mp4"
        target.write_bytes(b"original")
        self.original.symlink_to(target)
        self.report("catalog", other=dict(unreadable=1), loopling=dict(missing=1))

    def test_drafts_require_the_incoming_copy_even_when_catalog_matches(self):
        self.draft(b"verified")
        self.draft(b"original")[1].unlink()
        self.draft(b"wrong")[1].write_bytes(b"other")
        self.draft(b"longer")[1].write_bytes(b"x")
        _, video = self.draft(b"original")
        video.unlink()
        video.symlink_to(self.original)
        (self.root / "receipts/last-check").write_text("not a receipt")
        self.report("drafts", higgsfield=dict(verified=1, verified_bytes=8, missing=1,
                                             changed=2, unreadable=1))

    def test_takes_include_old_revisions_and_keep_provider_counts_separate(self):
        self.take(b"older", "brioi", revision="v1")
        self.take(b"current", "brioi")
        self.take(b"short", "higgsfield")[1].write_bytes(b"")
        self.take(b"right", "loopling")[1].write_bytes(b"wrong")
        self.take(b"absent", "loopling")[1].unlink()
        _, video = self.take(b"original", "brioi")
        video.unlink()
        video.symlink_to(self.original)
        self.report("takes", brioi=dict(verified=2, verified_bytes=12, unreadable=1),
                    higgsfield=dict(changed=1), loopling=dict(changed=1, missing=1))

    def test_invalid_receipts_are_not_counted_again_as_untracked(self):
        for source, factory in (("drafts", self.draft), ("takes", self.take)):
            with self.subTest(source=source):
                malformed, _ = factory(b"malformed")
                malformed.write_text("{")
                wrong, _ = factory(b"wrong label")
                row = json.loads(wrong.read_text())
                if source == "drafts":
                    row["id"] = str(uuid4())
                else:
                    row["revision"] = "different"
                wrong.write_text(json.dumps(row))
                alias, _ = factory(b"aliased")
                original = self.temp / alias.name
                alias.rename(original)
                alias.symlink_to(original)
                orphan, _ = factory(b"orphan")
                orphan.unlink()
                self.report(source, invalid=3, untracked=1)

    def test_receipt_sources_stay_independent_of_catalog_and_each_other(self):
        self.take(b"A")
        self.draft(b"BC")
        self.catalog.write_text("{private-sentinel")
        self.get("catalog", 503)
        self.report("drafts", higgsfield=dict(verified=1, verified_bytes=2))
        self.report("takes", brioi=dict(verified=1, verified_bytes=1))
        (self.root / "incoming").rename(self.temp / "detached")
        self.get("drafts", 503)
        self.report("takes", brioi=dict(verified=1, verified_bytes=1))

    def test_missing_and_symlinked_roots_or_required_folders_fail_closed(self):
        alias = self.temp / "root-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        for directory in ("", "relative", str(self.temp / "absent"), str(alias)):
            with patch.dict(os.environ, PICTAL_LIBRARY=directory):
                for source in SOURCES:
                    self.get(source, 503)
        for name, source in (("receipts", "drafts"), ("incoming", "drafts"),
                             ("takes", "takes"), ("catalog.json", "catalog")):
            with self.subTest(name=name):
                path, moved = self.root / name, self.temp / name
                path.rename(moved)
                self.get(source, 503)
                path.symlink_to(moved, target_is_directory=moved.is_dir())
                self.get(source, 503)
                path.unlink()
                moved.rename(path)
