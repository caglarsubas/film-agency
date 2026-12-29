"""Three providers with small synthetic MP4 sources on a temporary volume."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import warnings

from araclar import take_archive
from backend import library
from backend.tests.test_library_browser import make_library


class TakeArchiveTests(TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        make_library(self.root, "mpeg4")
        self.source = self.root / "p01/s04-v1.mp4"
        self.fields = dict(project="p01", work="s04", revision="v2", provider="brioi",
                           plan="P01", take="T01", model="Example 1.2")

    def run_cli(self, **changes):
        payload = dict(self.fields, file=str(self.source)) | changes
        out = StringIO()
        with patch("sys.stdin", StringIO(json.dumps(payload))), redirect_stdout(out), \
                patch("sys.argv", ["take_archive", "--root", str(self.root)]):
            code = take_archive.main()
        self.assertNotIn(str(self.root), out.getvalue())
        return code, json.loads(out.getvalue())["result"]

    def interactive(self, answers, tty=True):
        out, err, stdin = StringIO(), StringIO(), StringIO()
        with patch("sys.stdin", stdin), patch.object(stdin, "isatty", return_value=tty), \
                patch("sys.argv", ["take_archive", "--interactive", "--root", str(self.root)]), \
                patch.object(take_archive.getpass, "getpass", side_effect=answers) as hidden, \
                redirect_stderr(err), redirect_stdout(out):
            code = take_archive.main()
        for private in (str(self.root), self.fields["model"], "private-sentinel", "Private clip"):
            self.assertNotIn(private, out.getvalue() + err.getvalue())
        return code, json.loads(out.getvalue())["result"], hidden.call_count, err.getvalue()

    def test_interactive_paste_and_finder_paths_are_private_and_idempotent(self):
        path = self.source.with_name("Private clip (2).mp4")
        path.write_bytes(self.source.read_bytes())
        payload = json.dumps(self.fields, separators=(",", ":"))
        escaped = str(path).replace(" ", r"\ ").replace("(", r"\(").replace(")", r"\)")
        for index, text in enumerate((str(path), f"'{path}' ", f'"{path}"', escaped + " ")):
            code, result, prompts, message = self.interactive([payload, text])
            self.assertEqual((code, result, prompts), (0, "archived" if index == 0 else "verified", 2))
            self.assertIn("Refresh and link", message)
            self.assertIn("Yenile ve bağla", message)
        receipt, = (self.root / "takes").glob("*.json")
        self.assertNotIn(str(self.root), receipt.read_text())
        self.assertNotIn(path.name, receipt.read_text())
        self.assertEqual(path.read_bytes(), self.source.read_bytes())

    def test_interactive_validates_labels_before_requesting_a_path(self):
        payload = json.dumps(self.fields)
        invalid = ["private-sentinel", "[]", "{}", payload[:-1] + ', "work": "s04"}']
        for change in (dict(provider="other"), dict(work="missing"), dict(revision="v1"),
                       dict(project=1), dict(plan="/bad"), dict(take=None),
                       dict(model="www.invalid"), dict(file="private-sentinel")):
            invalid.append(json.dumps(self.fields | change))
        with patch.object(take_archive, "register") as register:
            for text in invalid:
                code, _, prompts, _ = self.interactive([text])
                self.assertEqual((code, prompts), (1, 1))
            register.assert_not_called()

    def test_interactive_refuses_unsafe_terminals_and_invalid_sources(self):
        def echo_fallback(prompt):
            warnings.warn("private-sentinel", take_archive.getpass.GetPassWarning)

        payload = json.dumps(self.fields)
        with patch.object(take_archive, "register") as register:
            self.assertEqual(self.interactive([], tty=False)[:3], (1, "terminal_required", 0))
            self.assertEqual(self.interactive(echo_fallback)[:3], (1, "terminal_required", 1))
            for text in ("relative.mp4", "https://private-sentinel.invalid/x.mp4",
                         f"'{self.source}' '{self.source}'", f"'{self.source}' ; echo private-sentinel",
                         str(self.root / "missing.mp4"), str(self.root / "catalog.json"),
                         KeyboardInterrupt(), EOFError()):
                code, _, prompts, _ = self.interactive([payload, text])
                self.assertEqual((code, prompts), (1, 2))
            register.assert_not_called()

    def test_labels_are_scoped_and_sources_are_immutable(self):
        for provider in ("higgsfield", "brioi", "loopling"):
            self.assertEqual(self.run_cli(provider=provider), (0, "archived"))
            self.assertEqual(self.run_cli(provider=provider), (0, "verified"))
        _, projects = library.snapshot()
        self.assertEqual([[len(w.clips) for w in p.works] for p in projects], [[5, 1], [1]])
        clips = projects[0].works[0].clips[2:]
        self.assertEqual({c.provider for c in clips}, {"brioi", "loopling", "higgsfield"})
        self.assertEqual(len({c.id for c in clips}), 3)
        self.assertEqual(self.run_cli(file=str(self.root / "p02/s04-v1.mp4")), (1, "conflict"))
        self.assertFalse(projects[0].works[0].clips[0].model_dump()["local_import"])
        for c in clips:
            self.assertTrue(c.model_dump()["local_import"])
            self.assertNotIn("source", c.model_dump())
            self.assertEqual((self.root / c.source.path).read_bytes(), self.source.read_bytes())
            self.assertEqual((c.plan, c.take, c.model), ("P01", "T01", "Example 1.2"))

    def test_invalid_scope_input_and_untrusted_source(self):
        for change in (dict(provider="other"), dict(work="s05"), dict(revision="v3"),
                       dict(plan="../abc"), dict(model="https://example.org"),
                       dict(file="https://example.org/file.mp4"), dict(prompt="unexpected")):
            self.assertEqual(self.run_cli(**change)[0], 1)
        alias = self.root / "alias.mp4"
        alias.symlink_to(self.source)
        self.assertEqual(self.run_cli(file=str(alias))[0], 1)
        self.source.write_bytes(b"broken")
        self.assertEqual(self.run_cli()[0], 1)
        self.assertFalse(list((self.root / "takes").glob("*")))

    def test_recovery_and_moved_catalog_do_not_relabel_takes(self):
        self.assertEqual(self.run_cli(), (0, "archived"))
        dest = next((self.root / "takes").glob("*.mp4"))
        dest.unlink()
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 2)
        self.assertEqual(self.run_cli(), (0, "archived"))
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 3)
        catalog = self.root / "catalog.json"
        catalog.write_text(catalog.read_text().replace('"v2"', '"v3"'))
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 2)
        self.assertTrue(dest.is_file())
