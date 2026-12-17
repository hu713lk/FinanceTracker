import os
import sys
import tempfile
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import desktop
import server

PORT = 28765


class Stub(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    def log_message(self, *args):
        pass


def fake_webview(calls, fail=False):
    def start(**kwargs):
        if fail:
            raise RuntimeError("no window")
        calls.append("start")

    return types.SimpleNamespace(
        settings={"ALLOW_DOWNLOADS": False},
        create_window=lambda *args, **kwargs: calls.append((args, kwargs)), start=start)


class DesktopCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        env = mock.patch.dict(os.environ, {"FINANCE_DATA_DIR": self.data})
        env.start()
        self.addCleanup(env.stop)

    def serve(self, httpd):
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return "http://127.0.0.1:%d" % httpd.server_address[1]

    def app(self, port=PORT):
        return self.serve(server.make_server(os.path.join(self.data, "finance.db"), port))


class InstanceTests(DesktopCase):
    def test_nothing_listening(self):
        self.assertIsNone(desktop.find_running_instance(PORT + 100, 3))

    def test_finds_a_running_app_past_another_server(self):
        self.serve(ThreadingHTTPServer(("127.0.0.1", PORT + 40), Stub))
        self.assertIsNone(desktop.find_running_instance(PORT + 40, 0))
        url = self.app(PORT + 41)
        self.assertEqual(desktop.find_running_instance(PORT + 40, 5), url)

    def test_ignores_an_app_using_a_different_data_folder(self):
        self.app(PORT + 60)
        with tempfile.TemporaryDirectory() as other, \
                mock.patch.dict(os.environ, {"FINANCE_DATA_DIR": other}):
            self.assertIsNone(desktop.find_running_instance(PORT + 60, 0))

    def test_wait_until_healthy(self):
        self.assertTrue(desktop.wait_until_healthy(self.app(PORT + 80), 3))
        self.assertFalse(desktop.wait_until_healthy("http://127.0.0.1:%d" % (PORT + 90), 0.3))

    def test_start_server_thread(self):
        servers = []
        real = server.make_server

        def keep(*args, **kwargs):
            servers.append(real(*args, **kwargs))
            return servers[-1]

        with mock.patch.object(server, "make_server", keep):
            url = desktop.start_server_thread()
        self.addCleanup(servers[0].server_close)
        self.addCleanup(servers[0].shutdown)
        self.assertTrue(desktop.wait_until_healthy(url, 3))
        self.assertTrue(os.path.exists(os.path.join(self.data, "finance.db")))

    def test_second_window_takes_over_when_the_first_closes(self):
        first = server.make_server(os.path.join(self.data, "finance.db"), PORT + 120)
        threading.Thread(target=first.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d" % first.server_address[1]
        self.assertIsNone(desktop.take_over_if_gone(url))
        first.shutdown()
        first.server_close()
        second = desktop.take_over_if_gone(url)
        self.addCleanup(second.server_close)
        self.addCleanup(second.shutdown)
        self.assertTrue(desktop.wait_until_healthy(url, 3))


class WindowTests(unittest.TestCase):
    def open(self, module, modern=True):
        with mock.patch.dict(sys.modules, {"webview": module}), \
                mock.patch.object(desktop, "_has_modern_engine", return_value=modern):
            with mock.patch("builtins.print"):
                return desktop.open_window("http://127.0.0.1:1")

    def test_opens_a_sized_window_that_can_download(self):
        calls = []
        module = fake_webview(calls)
        self.assertTrue(self.open(module))
        self.assertEqual(calls, [(("Finance Tracker", "http://127.0.0.1:1"),
                                  {"width": 1100, "height": 800}), "start"])
        self.assertTrue(module.settings["ALLOW_DOWNLOADS"])

    def test_false_when_webview_is_missing(self):
        self.assertFalse(self.open(None))

    def test_false_when_the_window_fails(self):
        self.assertFalse(self.open(fake_webview([], fail=True)))

    def test_false_with_only_the_old_internet_explorer_engine(self):
        calls = []
        self.assertFalse(self.open(fake_webview(calls), modern=False))
        self.assertEqual(calls, [])


class MainTests(unittest.TestCase):
    def run_main(self, running, window):
        with mock.patch.object(desktop, "find_running_instance", return_value=running), \
                mock.patch.object(desktop, "start_server_thread", return_value="http://new") as start, \
                mock.patch.object(desktop, "wait_until_healthy", return_value=True), \
                mock.patch.object(desktop, "open_window", return_value=window) as opened, \
                mock.patch.object(desktop, "_watch") as watch, \
                mock.patch.object(desktop, "_wait_for_quit") as wait, \
                mock.patch("webbrowser.open") as browser, mock.patch("builtins.print"):
            self.assertEqual(desktop.main([]), 0)
        return start, opened, watch, wait, browser

    def test_starts_a_server_and_opens_a_window(self):
        start, opened, watch, wait, browser = self.run_main(None, True)
        start.assert_called_once()
        opened.assert_called_once_with("http://new")
        watch.assert_not_called()
        wait.assert_not_called()
        browser.assert_not_called()

    def test_second_launch_reuses_the_first(self):
        start, opened, watch, wait, browser = self.run_main("http://old", True)
        start.assert_not_called()
        opened.assert_called_once_with("http://old")
        watch.assert_called_once_with("http://old")

    def test_browser_fallback_waits_only_if_it_owns_the_server(self):
        _, _, _, wait, browser = self.run_main(None, False)
        browser.assert_called_once_with("http://new")
        wait.assert_called_once()
        _, _, _, wait, browser = self.run_main("http://old", False)
        browser.assert_called_once_with("http://old")
        wait.assert_not_called()


if __name__ == "__main__":
    unittest.main()
