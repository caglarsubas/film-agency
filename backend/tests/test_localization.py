"""Check the read-only catalog and local branding with no external dependencies."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from araclar import marka

ROOT = Path(__file__).resolve().parents[2]


class LocalizationTests(TestCase):
    def test_translation_matches_reviewed_source_and_all_rule_ids(self):
        source = (ROOT / "kurallar/kabul.json").read_bytes()
        # A new edition can change meanings without changing IDs. Review before updating.
        self.assertEqual(sha256(source).hexdigest(),
                         "3126b93ede3144cdf4926f2b4c50177d8aa4845263efd85befad7a986c3e90f4")
        rules = json.loads(source)["rules"]
        english = json.loads((ROOT / "frontend/src/rules.en.json").read_text(encoding="utf-8"))
        self.assertEqual(len({r["id"] for r in english}), 85)
        self.assertEqual([r["id"] for r in english], [r["id"] for r in rules])
        for entry in english:
            self.assertEqual(set(entry), {"id", "title", "question", "method", "proof", "accept", "verify"})
            self.assertTrue(all(isinstance(v, str) and v.strip() for v in entry.values()))

    def test_extract_only_matching_files_and_preserve_existing_files(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        archive, target = root / "test.zip", root / "local"
        files = {"logos/example.svg": sha256(b"sample").hexdigest()}
        with ZipFile(archive, "w") as bundle:
            bundle.writestr("Pictal Brand Kit/logos/example.svg", b"sample")
            bundle.writestr("Pictal Brand Kit/extra.txt", b"excluded")
        with patch.object(marka, "FILES", dict(files, **{"extra.txt": "wrong"})):
            with self.assertRaises(ValueError):
                marka.extract(archive, target)
            self.assertFalse(target.exists())
        with patch.object(marka, "FILES", files):
            marka.extract(archive, target)
            marka.extract(archive, target)
            output = target / "example.svg"
            self.assertEqual(list(target.iterdir()), [output])
            self.assertEqual(output.read_bytes(), b"sample")
            output.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                marka.extract(archive, target)
            self.assertEqual(output.read_bytes(), b"keep")

    def test_local_build_matches_kit_or_uses_text_fallback(self):
        dist = ROOT / "frontend/dist"
        index = (dist / "index.html").read_text(encoding="utf-8")
        brand = dist / "brand"
        if not marka.TARGET.is_dir():
            self.assertFalse(brand.exists())
            self.assertNotIn("/brand/", index)
            return
        self.assertIn("/brand/pictal-symbol-ink.svg", index)
        expected = {Path(filename).name: digest for filename, digest in marka.FILES.items()}
        self.assertEqual(len(expected), 8)
        self.assertEqual({p.name: sha256(p.read_bytes()).hexdigest() for p in brand.iterdir()}, expected)
