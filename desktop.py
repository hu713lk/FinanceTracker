"""Desktop app: runs the server in the background and shows it in its own window."""
import hashlib
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor

import server
from finance import paths

# Never send requests for this machine through a configured web proxy.
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_json(url: str, timeout: float = 1.0) -> dict:
    try:
        with _LOCAL.open(url, timeout=timeout) as response:
            data = json.loads(response.read(10000))
    except Exception:  # anything may be listening on the port
        return {}
    return data if isinstance(data, dict) else {}


def _is_healthy(url: str) -> bool:
    return _get_json(url + "/api/health").get("app") == "finance-tracker"


def instance_id() -> str:
    """Identifies the data folder, so only a copy showing the same data is reused."""
    folder = os.path.normcase(str(paths.data_dir().resolve()))
    return hashlib.sha256(folder.encode("utf-8", "surrogatepass")).hexdigest()


def find_running_instance(port_start: int = 8765, span: int = 20):
    wanted = instance_id()
    urls = ["http://127.0.0.1:%d" % port for port in range(port_start, port_start + span + 1)]

    def matches(url):
        return _is_healthy(url) and _get_json(url + "/api/instance").get("data") == wanted

    # Together, because Windows is slow to refuse a connection to a closed port.
    with ThreadPoolExecutor(len(urls)) as pool:
        for url, found in zip(urls, pool.map(matches, urls)):
            if found:
                return url
    return None


def _serve(port: int):
    httpd = server.make_server(str(paths.data_dir() / "finance.db"), port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def start_server_thread() -> str:
    return "http://127.0.0.1:%d" % _serve(8765).server_address[1]


def wait_until_healthy(url: str, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if _is_healthy(url):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def take_over_if_gone(url: str):
    """Serves on the same port once the copy that owned it has closed."""
    if _is_healthy(url):
        return None
    port = int(url.rsplit(":", 1)[1])
    try:
        httpd = _serve(port)
    except OSError:
        return None
    if httpd.server_address[1] != port:
        httpd.shutdown()
        httpd.server_close()
        return None
    return httpd


def _watch(url: str) -> None:
    def run():
        while take_over_if_gone(url) is None:
            time.sleep(1)

    threading.Thread(target=run, daemon=True).start()


def _has_modern_engine() -> bool:
    if sys.platform != "win32":
        return True
    # Without WebView2, pywebview uses Internet Explorer, which cannot run the app.
    from webview.platforms import winforms
    return winforms.renderer == "edgechromium"


def open_window(url: str, title: str = "Finance Tracker") -> bool:
    try:
        import webview
        if not _has_modern_engine():
            return False
        webview.settings["ALLOW_DOWNLOADS"] = True  # for Back up and Export
        webview.create_window(title, url, width=1100, height=800)
        webview.start()
    except Exception as err:
        print("Could not open a window:", err)
        return False
    return True


def _wait_for_quit(url: str, has_console: bool) -> None:
    if not has_console and sys.platform == "win32":
        # No console means no Ctrl+C, so give people a way to stop the app.
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, "Finance Tracker is open in your browser at %s\n\nClick OK to quit." % url,
            "Finance Tracker", 0x40)
        return
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def main(argv: list = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    has_console = sys.stdout is not None
    if not has_console:  # a windowed exe has nowhere to print
        log = open(paths.data_dir() / "desktop.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    url = find_running_instance()
    owns_server = url is None
    if owns_server:
        url = start_server_thread()
        print("Finance tracker running at", url)
    else:
        print("Already running at", url)
    if not wait_until_healthy(url):
        print("The app did not start")
        return 1

    if "--no-window" in argv:
        _wait_for_quit(url, True)
        return 0
    if not owns_server:
        _watch(url)
    if not open_window(url):
        print("Opening in your browser instead")
        webbrowser.open(url)
        if owns_server:
            _wait_for_quit(url, has_console)
    return 0


if __name__ == "__main__":
    sys.exit(main())
