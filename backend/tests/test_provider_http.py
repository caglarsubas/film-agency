from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from backend import provider_http as http


class ReadTransportTests(TestCase):
    def setUp(self):
        self.https = self.enterContext(patch.object(http, "HTTPSConnection"))
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = "application/json; charset=utf-8"
        self.response.read.return_value = b'{"amount":0.045}'

    def test_only_account_endpoints_receive_their_own_header(self):
        for provider, public, host, account, private in [
            ("brioi", "/en/pricing/data.json", "brioi.com", "/v1/models", "vip.brioi.com"),
            ("loopling", "/v1/models/kling-4.5", "loopling.ai", "/v1/me", "loopling.ai"),
        ]:
            get = http.reader(provider, key="synthetic")
            for path, expected, auth in [(account, private, True), (public, host, False)]:
                self.assertEqual(get(path, authenticated=auth), {"amount": Decimal("0.045")})
                self.https.assert_called_with(expected, timeout=10)
                call = self.conn.request.call_args
                self.assertEqual(call.args, ("GET", path))
                self.assertEqual(set(call.kwargs), {"headers"})
                headers = call.kwargs["headers"]
                self.assertNotIn("Cookie", headers)
                self.assertEqual(headers.get("Authorization"), "Bearer synthetic" if auth else None)
                self.response.read.assert_called_with(http.MAX_BYTES + 1)

    def test_disallowed_operation_or_missing_key_never_connects(self):
        for path, auth in [("/v1/models", False), ("/en/pricing/data.json", True),
                           ("/v1/me", True), ("/v1/models?extra=x", True), ("/v1/videos", True),
                           ("https://example.invalid/v1/models", True), ("/v1/models", 1)]:
            with self.assertRaisesRegex(ValueError, "unsupported_read"):
                http.reader("brioi", key="fixture")(path, authenticated=auth)
        for key in [None, "", "a\nb", "a b", "a" * 5000]:
            with self.assertRaisesRegex(ValueError, "not_configured"):
                http.reader("brioi", key=key)("/v1/models", authenticated=True)
        self.https.assert_not_called()

    def test_fail_closed_no_redirect_no_body_on_error(self):
        get = http.reader("loopling", key="fixture")
        for code, reason in [(301, "unavailable"), (307, "unavailable"), (401, "unauthorized"),
                             (403, "unauthorized"), (404, "not_found"), (429, "unavailable"), (500, "unavailable")]:
            self.response.status = code
            self.https.reset_mock()
            with self.assertRaisesRegex(ValueError, f"^{reason}$"):
                get("/v1/me", authenticated=True)
            self.https.assert_called_once()
            self.response.read.assert_not_called()
            self.conn.close.assert_called_once()
        self.conn.getresponse.side_effect = TimeoutError("private-sentinel")
        with self.assertRaisesRegex(ValueError, "^unavailable$"):
            get("/v1/me", authenticated=True)

    def test_reject_invalid_payloads(self):
        get = http.reader("brioi")
        for body in [b'{"x":1,"x":2}', b'{"x":Infinity}', b'{"x":1e999999}', b'[]',
                     b'\xff', b" " * http.MAX_BYTES + b"{}"]:
            self.response.read.return_value = body
            with self.assertRaisesRegex(ValueError, "^invalid_response$"):
                get("/en/pricing/data.json", authenticated=False)
        self.response.getheader.return_value = "text/html"
        with self.assertRaisesRegex(ValueError, "^invalid_response$"):
            get("/en/pricing/data.json", authenticated=False)

    def test_group_price_is_public_even_on_the_authenticated_host(self):
        get = http.reader("brioi", key="fixture")
        get("/api/pricing", authenticated=False)
        self.https.assert_called_once_with("vip.brioi.com", timeout=10)
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("GET", "/api/pricing"))
        self.assertNotIn("Authorization", request.kwargs["headers"])
        self.https.reset_mock()
        for provider, auth in [("brioi", True), ("loopling", False), ("loopling", True)]:
            with self.assertRaisesRegex(ValueError, "unsupported_read"):
                http.reader(provider, key="fixture")("/api/pricing", authenticated=auth)
        self.https.assert_not_called()
