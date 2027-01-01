"""The pilot reader can never call an MCP generation or payment tool."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import loopling_reader as reader
from backend import draft_pilot


class ReaderTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(root)))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("external client")))
        self.home = reader.profile(create=True)

    def test_profile_cannot_be_widened_or_redirected(self):
        config = self.home / "config.toml"
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        original = config.read_text()
        self.assertEqual(self.home, reader.profile(create=True))
        for before, after in (("clip_quote", "clip_make"), ("production:read", "production:run"),
                              ("loopling.ai", "example.invalid"), ("keyring", "file")):
            config.write_text(original.replace(before, after))
            with self.assertRaises(ValueError):
                reader.profile(create=True)
            self.assertEqual(config.read_text(), original.replace(before, after))
        config.write_text(original)
        config.chmod(0o644)
        with self.assertRaises(ValueError):
            reader.profile()

    def make(self, hint=True, auth="oAuth"):
        tools = {name: dict(annotations=dict(readOnlyHint=hint)) for name in ("clip_models", "clip_quote")}
        replies = [{}, None, dict(thread=dict(id="synthetic")), dict(data=[dict(
            name="loopling", authStatus=auth, tools=tools)])]
        with patch.object(reader._Client, "_send", side_effect=replies) as mock:
            client = reader._Client(None, self.home)
        self.assertEqual([c.args[0] for c in mock.call_args_list],
                         ["initialize", "initialized", "thread/start", "mcpServerStatus/list"])
        return client

    def test_session_requires_authenticated_read_tools(self):
        for kwargs in (dict(hint=False), dict(hint=1), dict(auth="notLoggedIn")):
            with self.assertRaises(ValueError):
                self.make(**kwargs)

    def test_only_unchanged_pilot_can_be_priced(self):
        client = self.make()
        original = draft_pilot.build_pilot()["variants"][2]["request"]["payload"]
        with patch.object(client, "_send") as send:
            for name, args in (("clip_make", original), ("clip_quote", dict(original, duration=6)),
                               ("clip_quote", dict(original, prompt="private")),
                               ("clip_models", original), ("attach", {})):
                with self.assertRaises(ValueError):
                    client.read(name, args)
            send.assert_not_called()
            send.return_value = dict(content=[dict(type="text", text='{"ok":true}')])
            self.assertEqual(client.read("clip_quote", original), {"ok": True})
            send.assert_called_once_with("mcpServer/tool/call", dict(threadId="synthetic", server="loopling",
                                                                   tool="clip_quote", arguments=original))

    def test_mcp_errors_and_duplicate_prices_fail_closed(self):
        client = self.make()
        for reply in (dict(isError=True, structuredContent={}), dict(error="private"),
                      dict(content=[dict(type="text", text='{"amount":1,"amount":2}')])):
            with patch.object(client, "_send", return_value=reply), self.assertRaises(ValueError):
                client.read("clip_models", {})
