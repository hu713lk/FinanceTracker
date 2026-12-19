"""Local finance tracker server. Listens on 127.0.0.1 only."""
import datetime
import json
import mimetypes
import os
import sys
import traceback
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from finance import api, db, migrate, paths, recurring

STATIC = os.path.realpath(paths.resource_path("static"))
MAX_BODY = 5 * 1024 * 1024
# Windows registry entries can mislabel these, which stops browsers running them.
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # the default of 5 refuses connections when a page loads
    # On Windows SO_REUSEADDR lets two servers share a port, so keep it off there.
    allow_reuse_address = os.name != "nt"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle()

    do_POST = do_PUT = do_DELETE = do_GET

    def log_message(self, *args):
        pass

    def _send(self, status, content_type, data, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, "application/json", json.dumps(payload).encode())

    def _handle(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self._json(413, {"error": "That file is too large"})
        raw = self.rfile.read(length)

        # Refuse other host names (DNS rebinding) so web pages cannot read the data.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return self._json(403, {"error": "Open the app at http://127.0.0.1"})

        url = urlsplit(self.path)
        if not url.path.startswith("/api/"):
            return self._static(url.path)

        body = {}
        if self.command != "GET":
            # Other sites cannot send this content type without a CORS preflight.
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip()
            if content_type != "application/json":
                return self._json(415, {"error": "Send JSON"})
            if raw:
                try:
                    body = json.loads(raw.decode("utf-8"))
                except ValueError:
                    body = None
                if not isinstance(body, dict):
                    return self._json(400, {"error": "Invalid request body"})
        try:
            with closing(db.connect(self.server.db_path)) as conn:
                status, result = api.dispatch(
                    conn, self.command, url.path, dict(parse_qsl(url.query)), body)
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "Something went wrong. See the server window."})
        if isinstance(result, api.Raw):
            return self._send(status, result.content_type, result.data, result.filename)
        self._json(status, result)

    def _static(self, path):
        if self.command != "GET":
            return self._json(405, {"error": "Not allowed"})
        name = unquote(path).lstrip("/")
        if name.startswith("static/"):
            name = name[len("static/"):]
        full = os.path.realpath(os.path.join(STATIC, name or "index.html"))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            return self._json(404, {"error": "Not found"})
        extension = os.path.splitext(full)[1].lower()
        content_type = TYPES.get(extension) or mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as handle:
            self._send(200, content_type, handle.read())


def make_server(db_path: str, port: int = 8765) -> ThreadingHTTPServer:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    warnings = []
    with closing(db.open_database(db_path, warnings)) as conn:
        migrate.purge_deleted(conn, datetime.date.today().isoformat())
        recurring.apply_due(conn, datetime.date.today().isoformat())
    for candidate in range(port, port + 21):
        try:
            httpd = Server(("127.0.0.1", candidate), Handler)
        except OSError:
            continue
        httpd.db_path = db_path
        httpd.warning = " ".join(warnings) or None
        return httpd
    raise OSError("No free port between %d and %d" % (port, port + 20))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    httpd = make_server(str(paths.data_dir() / "finance.db"))
    url = "http://127.0.0.1:%d/" % httpd.server_address[1]
    print("Finance tracker running at", url)
    print("Close this window (or press Ctrl+C) to stop.", flush=True)
    if "--open" in argv:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
