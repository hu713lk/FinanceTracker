import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

import server


class ServerCase(unittest.TestCase):
    """Runs a real server on a throwaway database."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = os.path.join(tmp.name, "data", "finance.db")
        self.httpd = server.make_server(self.db_path, port=18765)
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def request(self, path, method="GET", body=None, headers=None):
        """Returns (status, headers, bytes)."""
        data = None
        headers = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode() if not isinstance(body, bytes) else body
            headers.setdefault("Content-Type", "application/json")
        elif method in ("POST", "PUT", "DELETE"):
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.headers, err.read()

    def json(self, path, method="GET", body=None, headers=None):
        status, _, raw = self.request(path, method, body, headers)
        return status, json.loads(raw)
