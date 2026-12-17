import os
import socket
import unittest

import server
from helpers import ServerCase


class ServerTests(ServerCase):
    def test_health(self):
        self.assertEqual(self.json("/api/health"), (200, {"ok": True, "app": "finance-tracker"}))

    def test_bound_to_localhost_only(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_creates_database_file(self):
        self.assertTrue(os.path.exists(self.db_path))

    def test_busy_port_moves_to_a_later_one(self):
        first = self.httpd.server_address[1]
        second = server.make_server(self.db_path, port=first)
        self.addCleanup(second.server_close)
        self.assertGreater(second.server_address[1], first)

    def test_serves_the_app_and_vendored_chart_library(self):
        status, headers, raw = self.request("/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn(b"app.js", raw)
        for path in ("/static/vendor/chart.umd.js", "/app.js", "/style.css"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 200)

    def test_a_burst_of_requests_is_queued_not_refused(self):
        # The dashboard asks for many things at once. Nothing is accepting here, so
        # every connection has to fit in the listen queue.
        busy = server.make_server(self.db_path, port=self.httpd.server_address[1] + 40)
        self.addCleanup(busy.server_close)
        for _ in range(30):
            connection = socket.create_connection(busy.server_address, timeout=1)
            self.addCleanup(connection.close)

    def test_unknown_api_route_is_404_json(self):
        status, body = self.json("/api/nope")
        self.assertEqual(status, 404)
        self.assertIn("error", body)

    def test_invalid_json_body_is_400(self):
        status, body = self.json("/api/health", "POST", b"{not json")
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_foreign_host_header_is_refused(self):
        status, _ = self.json("/api/health", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_cross_site_style_write_is_refused(self):
        status, _ = self.json("/api/health", "POST", b"{}", {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)

    def test_static_cannot_escape_the_static_folder(self):
        for path in ["/../server.py", "/%2e%2e/server.py", "/static/..%5cserver.py"]:
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 404)


if __name__ == "__main__":
    unittest.main()
