"""Exercise the signed-in host transport against synthetic replies with no local daemon."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from araclar import desktop_connected as app


class ConnectedTests(TestCase):
    def scenario(self, authentication="chatgpt", extra_tool=False, writable=False, mismatch=False):
        server = {"name": app.SERVER, "tools": {app.READ: {}}, "runtimeStatus": "connected"}
        if extra_tool:
            server["tools"]["other"] = {}
        context = dict(project="D01", work="D01-S04", shot="PILOT480", rule_count=85,
                       revision="v3", proposals_enabled=writable, synthetic=True, context_id="b"*64,
                       proposals=[], proposal_version=0, **app.POLICY)
        self.ws = Mock()
        replies = [
            dict(codexHome="/tmp"),
            dict(account={"type": authentication, "email": "private"}),
            dict(thread={"ephemeral": True, "id": "temporary"}),
            dict(data=[server]),
            dict(structuredContent=context),
        ]
        self.ws.recv.side_effect = [json.dumps(dict(id=i+1, result=r)) for i, r in enumerate(replies)]
        return app.verify(self.ws, Path("/tmp").resolve(), lambda: {} if mismatch else context)

    def test_only_ephemeral_read_and_no_refresh(self):
        result = self.scenario()
        self.assertTrue(result["matches_studio"])
        self.assertFalse(result["ui_verified"])
        self.assertNotIn("private", json.dumps(result))
        messages = [json.loads(c.args[0]) for c in self.ws.send.call_args_list]
        self.assertEqual([m["method"] for m in messages], ["initialize", "initialized", "account/read",
                                                          "thread/start", "mcpServerStatus/list", "mcpServer/tool/call"])
        self.assertEqual(messages[2]["params"], {"refreshToken": False})
        self.assertTrue(messages[3]["params"]["ephemeral"])
        self.assertEqual(messages[-1]["params"], dict(threadId="temporary", tool=app.READ,
                                                      server=app.SERVER, arguments={}))

    def test_wrong_account_extra_tools_or_divergent_context_fail(self):
        for args in (dict(authentication="apiKey"), dict(extra_tool=True), dict(writable=True), dict(mismatch=True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.scenario(**args)

    def test_no_mutation_or_inference_transport(self):
        ws = Mock()
        host = app.Connected(ws)
        host.thread = "temporary"
        for method, params in (("turn/start", {}), ("account/read", dict(refreshToken=True)),
                               ("mcpServer/tool/call", dict(threadId=host.thread, server=app.SERVER,
                                                            tool="pictal_propose_correction", arguments={})),
                               ("thread/start", dict(ephemeral=False, sandbox="read-only"))):
            with self.assertRaises(ValueError):
                host.request(method, **params)
        ws.send.assert_not_called()
