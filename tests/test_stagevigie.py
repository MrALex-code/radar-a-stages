"""Loopback HTTP integration and public-source safety tests; no external I/O."""
import http.client
import json
import socket
import threading
import unittest
from unittest.mock import patch, Mock

from src.stagevigie import MAX_REQUEST_BYTES, make_server, scan, public_target, public_read

SOURCE = {"name": "Fixture", "url": "https://careers.fixture-company.fr/jobs", "type": "rss"}
CONFIG = {"sources": [SOURCE], "include_keywords": ["stage"], "exclude_keywords": ["senior"]}
RSS = b"""<rss version="2.0"><channel><title>Jobs</title><link>https://careers.fixture-company.fr/</link>
<description>Jobs</description><item><title>Stage Python</title><link>/job/1</link></item>
<item><title>Stage Python</title><link>/job/1</link></item><item><title>Stage senior</title><link>/job/2</link></item>
</channel></rss>"""


class ScanTests(unittest.TestCase):
    @patch("src.stagevigie.public_read", return_value=(RSS, SOURCE["url"], None))
    @patch("src.main.send_offers")
    @patch("src.main.save_seen")
    def test_scan_reuses_matching_and_dedup_never_sends_or_marks_seen(self, save_seen, send, read):
        result = scan(CONFIG)
        self.assertEqual(len(result["offers"]), 1)
        self.assertEqual(result["offers"][0]["title"], "Stage Python")
        self.assertEqual(result["offers"][0]["url"], "https://careers.fixture-company.fr/job/1")
        self.assertEqual(result["sources"][0]["status"], "ok")
        self.assertEqual(result["sources"][0]["matched"], 1)
        read.assert_called_once_with(SOURCE["url"])
        save_seen.assert_not_called()
        send.assert_not_called()

    @patch("src.stagevigie.public_read")
    def test_partial_failure_distinct_from_valid_empty(self, read):
        empty = b'<rss version="2.0"><channel><title>Jobs</title><link>https://careers.fixture-company.fr</link><description>Empty</description></channel></rss>'
        read.side_effect = [OSError("private secret"), (empty, SOURCE["url"], None)]
        result = scan({**CONFIG, "sources": [SOURCE, {**SOURCE, "name": "Empty"}]})
        self.assertEqual([x["status"] for x in result["sources"]], ["error", "ok"])
        self.assertEqual(result["offers"], [])
        self.assertNotIn("private secret", json.dumps(result))

    @patch("src.stagevigie.public_read")
    def test_payload_validation_precedes_network(self, read):
        bad = [{}, {**CONFIG, "sources": []}, {**CONFIG, "sources": [SOURCE]*9},
               {**CONFIG, "webhook_url": "secret"}, {**CONFIG, "sources": [{**SOURCE, "type": "html"}]},
               {**CONFIG, "include_keywords": ["x"*201]}, {**CONFIG, "sources": [{**SOURCE, "name": {"x":1}}]}]
        for config in bad:
            with self.subTest(config=config), self.assertRaises(ValueError):
                scan(config)
        read.assert_not_called()


class PublicReaderTests(unittest.TestCase):
    @patch("src.stagevigie.socket.getaddrinfo")
    def test_rejects_nonpublic_and_mixed_dns(self, dns):
        for addr in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"):
            with self.subTest(addr=addr):
                dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8", 443)),
                                    (socket.AF_INET, socket.SOCK_STREAM, 0, "", (addr, 443))]
                with self.assertRaises(ValueError):
                    public_target("https://careers.fixture-company.fr/jobs")
        for url in ("file:///etc/passwd", "https://foo:bar@careers.fixture-company.fr", "http://8.8.8.8:8080/", "http://localhost/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_target(url)

    @patch("src.stagevigie.socket.getaddrinfo")
    @patch("src.stagevigie.urllib3.HTTPSConnectionPool")
    def test_reader_checks_deadline_after_each_available_chunk(self, pool, dns):
        dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8",443))]
        response = pool.return_value.request.return_value
        response.status = 200
        response.headers = {"Content-Type": "text/html; charset=utf-8"}
        response.read1.side_effect = [b"<html>", b"</html>", b""]
        response.read.side_effect = AssertionError("read() can wait to fill an entire chunk")
        self.assertEqual(public_read(SOURCE["url"]), (b"<html></html>", SOURCE["url"], "utf-8"))
        self.assertEqual(response.read1.call_count, 3)

    @patch("src.stagevigie.socket.getaddrinfo")
    @patch("src.stagevigie.urllib3.HTTPSConnectionPool")
    def test_reader_rejects_oversize_or_unexpected_compression(self, pool, dns):
        dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8",443))]
        response = pool.return_value.request.return_value
        response.status = 200
        response.headers = {"Content-Encoding": "gzip"}
        with self.assertRaises(ValueError):
            public_read(SOURCE["url"])
        response.read1.assert_not_called()
        response.headers = {}
        response.read1.return_value = b"x" * (2 * 1024 * 1024 + 1)
        with self.assertRaises(ValueError):
            public_read(SOURCE["url"])
        self.assertEqual(response.read1.call_count, 1)

    @patch("src.stagevigie.socket.getaddrinfo")
    @patch("src.stagevigie.urllib3.HTTPSConnectionPool")
    def test_pins_public_ip_and_rejects_redirect_to_private_dns(self, pool, dns):
        dns.side_effect = [[(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8",443))],
                           [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1",443))]]
        response = pool.return_value.request.return_value
        response.status = 302
        response.headers = {"Location": "https://private.fixture-company.fr/"}
        with self.assertRaises(ValueError):
            public_read(SOURCE["url"])
        pool.assert_called_once()
        self.assertEqual(pool.call_args.args[0], "8.8.8.8")
        self.assertEqual(pool.call_args.kwargs["server_hostname"], "careers.fixture-company.fr")
        self.assertEqual(pool.return_value.request.call_args.kwargs["redirect"], False)
        response.close.assert_called_once()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(port=0)
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=3)

    def call(self, method, path, body=None, headers=None):
        with_connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            with_connection.request(method, path, body=body, headers=headers or {})
            response = with_connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            with_connection.close()

    def valid_headers(self):
        status, body, _ = self.call("GET", "/api/session")
        self.assertEqual(status, 200)
        return {"Origin": self.origin, "Content-Type": "application/json",
                "X-CSRF-Token": json.loads(body)["csrf"]}

    @patch("src.stagevigie.public_read")
    def test_gets_never_scan_and_paths_are_allowlisted(self, read):
        for path in ("/", "/app.js", "/app.css", "/logo.svg", "/api/session"):
            status, _, headers = self.call("GET", path)
            self.assertEqual(status, 200)
            self.assertNotIn("Access-Control-Allow-Origin", headers)
            self.assertIn("Content-Security-Policy", headers)
        for path in ("/api/scan", "/../README.md", "/%2e%2e/README.md", "/.git/config"):
            self.assertEqual(self.call("GET", path)[0], 404)
        self.assertEqual(self.call("GET", "/api/session", headers={"Host": "evil.test"})[0], 403)
        read.assert_not_called()

    @patch("src.stagevigie.public_read", return_value=(RSS, SOURCE["url"], None))
    def test_scan_requires_host_origin_token_and_bounded_json(self, read):
        headers = self.valid_headers()
        data = json.dumps(CONFIG).encode()
        for bad in ({**headers, "Host": "evil.test"}, {**headers, "Origin": "http://evil.test"},
                    {**headers, "X-CSRF-Token": "bad"}, {k:v for k,v in headers.items() if k != "Origin"}):
            self.assertEqual(self.call("POST", "/api/scan", data, bad)[0], 403)
        self.assertEqual(self.call("POST", "/api/scan", b"x"*(MAX_REQUEST_BYTES+1), headers)[0], 413)
        self.assertEqual(self.call("POST", "/api/scan", b"[]", headers)[0], 400)
        read.assert_not_called()
        status, body, _ = self.call("POST", "/api/scan", data, headers)
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["offers"]), 1)
        read.assert_called_once()

    def test_csrf_changes_per_server(self):
        first = self.valid_headers()["X-CSRF-Token"]
        other = make_server(port=0)
        try:
            self.assertNotEqual(first, other.csrf)
        finally:
            other.server_close()


if __name__ == "__main__":
    unittest.main()
