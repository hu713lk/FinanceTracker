"""Local finance tracker server. Listens on 127.0.0.1 only."""
import datetime
import json
import mimetypes
import os
import re
import sys
import tempfile
import threading
import traceback
import webbrowser
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from finance import api, backups, db, migrate, paths, recurring, report

STATIC = os.path.realpath(paths.resource_path("static"))
MAX_BODY = 5 * 1024 * 1024
MAX_UPLOAD = 200 * 1024 * 1024  # a restored backup
# Windows registry entries can mislabel these, which stops browsers running them.
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8"}


class Gate:
    """Lets requests use the database together, and a restore have it alone.

    Each request opens its own connection, so holding requests back is what closes the file.
    """

    def __init__(self):
        self._changed = threading.Condition()
        self._using = 0
        self._replacing = False

    @contextmanager
    def shared(self):
        with self._changed:
            self._changed.wait_for(lambda: not self._replacing)
            self._using += 1
        try:
            yield
        finally:
            with self._changed:
                self._using -= 1
                self._changed.notify_all()

    @contextmanager
    def exclusive(self):
        with self._changed:
            self._changed.wait_for(lambda: not self._replacing)
            self._replacing = True  # new requests now wait
            self._changed.wait_for(lambda: not self._using)
        try:
            yield
        finally:
            with self._changed:
                self._replacing = False
                self._changed.notify_all()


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

    def _send(self, status, content_type, data, filename=None, policy=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if policy:
            self.send_header("Content-Security-Policy", policy)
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
        url = urlsplit(self.path)
        uploading = self.command == "POST" and url.path == "/api/restore"
        if not 0 <= length <= (MAX_UPLOAD if uploading else MAX_BODY):
            return self._json(413, {"error": "That file is too large"})
        raw = b"" if uploading else self.rfile.read(length)

        # Refuse other host names (DNS rebinding) so web pages cannot read the data.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return self._json(403, {"error": "Open the app at http://127.0.0.1"})

        if uploading:
            return self._restore(length)
        if url.path == "/api/status" and self.command == "GET":
            return self._json(200, {"warning": self.server.warning})
        if url.path == "/report" and self.command == "GET":
            return self._report(dict(parse_qsl(url.query)))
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
        if url.path == "/api/open-in-browser" and self.command == "POST":
            return self._open_in_browser(body.get("path"))
        try:
            with self.server.gate.shared(), closing(db.connect(self.server.db_path)) as conn:
                status, result = api.dispatch(
                    conn, self.command, url.path, dict(parse_qsl(url.query)), body)
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "Something went wrong. See the server window."})
        if isinstance(result, api.Raw):
            return self._send(status, result.content_type, result.data, result.filename)
        self._json(status, result)

    def _report(self, query):
        today = datetime.date.today().isoformat()
        try:
            with self.server.gate.shared(), closing(db.connect(self.server.db_path)) as conn:
                page = report.render_html(report.from_query(conn, query, today))
        except ValueError as err:
            return self._json(400, {"error": str(err)})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "Something went wrong. See the server window."})
        self._send(200, TYPES[".html"], page.encode(),
                   policy="default-src 'none'; style-src 'unsafe-inline'")

    def _open_in_browser(self, path):
        # Only ever our own report page, so a request cannot point the browser elsewhere.
        if not isinstance(path, str) or not re.fullmatch(r"/report(\?[A-Za-z0-9_=&-]*)?", path):
            return self._json(400, {"error": "Only the report can be opened"})
        if not webbrowser.open("http://127.0.0.1:%d%s" % (self.server.server_address[1], path)):
            return self._json(400, {"error": "Could not open your browser"})
        self._json(200, {"ok": True})

    def _restore(self, length):
        # Like JSON, this type cannot be sent by another site without a CORS preflight.
        if (self.headers.get("Content-Type") or "").strip() != "application/octet-stream":
            return self._json(415, {"error": "Send the backup file"})
        db_path = self.server.db_path
        try:
            with tempfile.TemporaryDirectory(suffix=".upload", dir=os.path.dirname(db_path)) as tmp:
                upload = os.path.join(tmp, "upload.db")
                with open(upload, "wb") as handle:
                    while length:
                        chunk = self.rfile.read(min(length, 1 << 20))
                        if not chunk:
                            raise ValueError("The file did not arrive completely. Try again.")
                        handle.write(chunk)
                        length -= len(chunk)
                with self.server.gate.exclusive():
                    backups.restore(db_path, backups.folder_for(db_path), upload)
                    db.open_database(db_path).close()
        except ValueError as err:
            return self._json(400, {"error": str(err)})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "Could not restore. See the server window."})
        self.server.warning = None
        self._json(200, {"ok": True})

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


def _weekly_backup(db_path: str, warnings: list) -> None:
    try:
        backups.auto_backup_if_due(db_path, backups.folder_for(db_path), datetime.date.today().isoformat())
    except Exception:  # a backup problem must not stop the app
        traceback.print_exc()
        warnings.append("Could not make an automatic backup. Check the backups folder and disk space.")
    try:
        backups.copy_to_second(db_path)
    except Exception:
        traceback.print_exc()
        warnings.append("Could not copy the latest backup to your second folder. Check it is connected. "
                        "The app tries again each time it starts.")


def make_server(db_path: str, port: int = 8765) -> ThreadingHTTPServer:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    warnings = []
    with closing(db.open_database(db_path, warnings)) as conn:
        _weekly_backup(db_path, warnings)  # before anything is purged
        migrate.purge_deleted(conn, datetime.date.today().isoformat())
        recurring.apply_due(conn, datetime.date.today().isoformat())
    for candidate in range(port, port + 21):
        try:
            httpd = Server(("127.0.0.1", candidate), Handler)
        except OSError:
            continue
        httpd.db_path = os.path.abspath(db_path)
        httpd.gate = Gate()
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
