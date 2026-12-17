# Desktop App Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the finished finance tracker into a double-click Windows app (`FinanceTracker.exe`) that opens in its own window, needs no Python on the friend's machine, and keeps each person's data safely outside the app folder.

**Architecture:** A new `desktop.py` entry point starts the existing server in a background thread and shows it in a native window using pywebview; if the window can't open it falls back to the default browser. PyInstaller bundles Python, the code, `static/` and pywebview into a folder; a build script zips it for sharing. Running `python server.py` from source keeps working as before.

**Tech Stack:** Existing stdlib app, plus `pywebview` (window) and `pyinstaller` (packaging). Both are build-time dependencies only, listed in `requirements-build.txt`. Mac builds must be made on a Mac and are out of scope for this plan.

**Spec:** Short design below (this plan covers a small change to the project in `docs/superpowers/specs/2026-12-17-finance-tracker-design.md`).

## Design (short)

- **Intent:** Friends install nothing and just double-click an app.
- **Goals:** native-feeling window; data persists across app updates; works offline; one zip to share.
- **Non-goals:** code signing, an installer, auto-update, Mac/Linux builds.
- **Approaches:** (1) PyInstaller exe that opens the browser, (2) exe with a pywebview window, falling back to the browser. **Chosen: 2**, as the user asked for the window; fallback covers machines without the Edge WebView2 runtime.
- **My calls:** use PyInstaller `--onedir` (not `--onefile`): it starts faster and triggers fewer antivirus false positives; distribute the folder as a zip. Closing the window quits the app. A second launch reuses the running instance instead of starting another server.

## Global Constraints

- Running from source (`python server.py`) must remain stdlib-only and keep working; `webview` is imported lazily and only by `desktop.py`.
- Server stays bound to `127.0.0.1` only.
- When frozen, the database lives in a per-user folder, never beside the exe: Windows `%APPDATA%\FinanceTracker`, macOS `~/Library/Application Support/FinanceTracker`, Linux `~/.local/share/FinanceTracker`. From source it stays `./data`. Env var `FINANCE_DATA_DIR` overrides both.
- `/api/health` returns `{"ok": true, "app": "finance-tracker"}`.
- Python 3.9+ source compatibility; build and test with Python 3.12 on Windows.
- Tests run with `python -m unittest discover -s tests -v`.

## Review Focus

- Second launch while the app is already running: opens a window on the existing instance, no second server, no port clash. (Task 2)
- WebView2 runtime missing or pywebview import fails: app falls back to the browser and prints a note rather than crashing. (Task 2)
- Frozen app can find `static/` files (they live in PyInstaller's bundle folder, not the working directory). (Task 1, Task 3)
- Data folder missing, or path containing spaces or non-ASCII characters (e.g. a Windows username): created automatically and works. (Task 1)
- Closing the window ends the process, so no hidden server keeps the database file locked. (Task 2)

---

### Task 1: Data and resource paths

**Files:**
- Create: `finance/paths.py`, `tests/test_paths.py`
- Modify: `server.py` (use the new functions for the data directory and static directory), `finance/api.py` or wherever `/api/health` is defined, `tests/test_server.py` (health payload now includes `"app": "finance-tracker"`)

**Interfaces:**
- Produces:
  - `paths.is_frozen() -> bool` true when `sys.frozen` is set.
  - `paths.data_dir() -> pathlib.Path` resolves in this order: `FINANCE_DATA_DIR` env var; per-OS user folder when frozen; `./data` next to `server.py` otherwise. Creates the folder if missing.
  - `paths.resource_path(relative: str) -> pathlib.Path` returns `sys._MEIPASS/relative` when frozen, otherwise the project root joined with `relative`.

- [ ] **Step 1: Write failing tests:** with `FINANCE_DATA_DIR` set to a temp folder, `data_dir()` returns it and creates it when absent; a temp path containing a space and `é` works; with `sys.frozen` patched true and `sys.platform` patched to `win32` and `APPDATA` set, `data_dir()` ends with `FinanceTracker`; `resource_path("static")` points at an existing folder when not frozen; the health response equals `{"ok": True, "app": "finance-tracker"}`.
- [ ] **Step 2:** Run `python -m unittest discover -s tests -v`; expected FAIL.
- [ ] **Step 3: Implement** `finance/paths.py` as specified and switch `server.py` to `paths.data_dir() / "finance.db"` and `paths.resource_path("static")`.
- [ ] **Step 4:** Run the tests; expected PASS. Run `python server.py` and confirm the existing app still loads with your existing data.
- [ ] **Step 5:** `git add -A && git commit -m "per-user data dir and bundled resource paths"`.

### Task 2: Desktop launcher with window and browser fallback

**Files:**
- Create: `desktop.py`, `requirements-build.txt` (`pyinstaller`, `pywebview`), `tests/test_desktop.py`

**Interfaces:**
- Consumes: `server.make_server(db_path, port) -> ThreadingHTTPServer`, `paths.data_dir()`, `/api/health`.
- Produces:
  - `desktop.find_running_instance(port_start: int = 8765, span: int = 20) -> str | None` returns the base URL of a running finance-tracker (health response has `"app": "finance-tracker"`) or `None`.
  - `desktop.start_server_thread() -> str` starts `make_server` in a daemon thread and returns its base URL, e.g. `http://127.0.0.1:8765`.
  - `desktop.wait_until_healthy(url: str, timeout: float = 10.0) -> bool`.
  - `desktop.open_window(url: str, title: str = "Finance Tracker") -> bool` imports `webview` lazily, creates a 1100x800 window, blocks until it closes and returns `True`; returns `False` if the import or window creation fails.
  - `desktop.main(argv: list[str] | None = None) -> int`: flow is reuse a running instance, else start a server; then `open_window`; if that returns `False`, print "Opening in your browser instead" and call `webbrowser.open(url)` then block until Ctrl+C. Flag `--no-window` starts the server only and blocks (used by the build smoke test).

- [ ] **Step 1: Write failing tests:** `find_running_instance` returns `None` when nothing listens and returns the URL when a server is running (start one in the test with a temp `FINANCE_DATA_DIR`); `find_running_instance` ignores a port occupied by a non-finance-tracker server (plain `http.server` stub); `wait_until_healthy` returns `True` for a running server and `False` after a short timeout for a dead URL; `open_window` returns `False` when `webview` is not importable (patch `sys.modules["webview"] = None`); `main(["--no-window"])` is not tested directly, only exercised in Task 3.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** `desktop.py` as specified. Use `webview.create_window(title, url, width=1100, height=800)` then `webview.start()`.
- [ ] **Step 4:** Run the tests; expected PASS. Then `pip install pywebview`, run `python desktop.py` and confirm a native window opens with the app. Launch it a second time and confirm it reuses the first instance (no second server in the console). Close the window and confirm the process exits.
- [ ] **Step 5:** `git add -A && git commit -m "desktop launcher with window and browser fallback"`.

### Task 3: PyInstaller build and release zip

**Files:**
- Create: `build_exe.py`, `tests/test_build_config.py`
- Modify: `.gitignore` (add `build/`, `dist/`, `*.spec` if generated)

**Interfaces:**
- Produces: `build_exe.pyinstaller_args() -> list[str]` returns the argument list: `desktop.py`, `--name FinanceTracker`, `--onedir`, `--noconsole`, `--noconfirm`, `--add-data static;static` (use `os.pathsep`), `--collect-all webview`. `build_exe.main() -> int` runs PyInstaller then zips `dist/FinanceTracker` to `dist/FinanceTracker-windows.zip`.

- [ ] **Step 1: Write failing tests:** `pyinstaller_args()` contains `--onedir`, `--noconsole`, and an `--add-data` entry mapping `static`; it never includes `data` anywhere.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** `build_exe.py` (calls `PyInstaller.__main__.run(args)`, then `shutil.make_archive`).
- [ ] **Step 4:** Run the tests; expected PASS. Then `pip install -r requirements-build.txt` and `python build_exe.py`. Smoke-test the build by hand: run `dist\FinanceTracker\FinanceTracker.exe` from a different folder and confirm the window opens, the dashboard loads (proves `static/` was bundled), adding an account works, and a database file appears under `%APPDATA%\FinanceTracker`. Run it a second time while open and confirm it reuses the instance. Close it and confirm no `FinanceTracker.exe` remains in Task Manager.
- [ ] **Step 5:** `git add -A && git commit -m "pyinstaller build and release zip"`.

### Task 4: Friend-facing docs

**Files:**
- Modify: `README.md`

- [ ] **Step 1:** Add a "Using the app" section: unzip `FinanceTracker-windows.zip` anywhere, run `FinanceTracker.exe`; your data is kept in `%APPDATA%\FinanceTracker` so updating means replacing the app folder only; use Settings → Back up database before updating.
- [ ] **Step 2:** Add a "Windows warnings" section: SmartScreen will say "Windows protected your PC" because the app is unsigned, so click "More info" then "Run anyway"; some antivirus tools may also flag it. If the window doesn't open, the app opens in your browser instead, and installing the Microsoft Edge WebView2 Runtime fixes the window.
- [ ] **Step 3:** Add a developer section: how to rebuild (`pip install -r requirements-build.txt`, `python build_exe.py`), that source mode uses `./data` while the packaged app uses `%APPDATA%`, so the two have separate databases, and how to copy a database between them with Back up and the `FINANCE_DATA_DIR` variable.
- [ ] **Step 4:** Run all tests once more; expected PASS. `git add -A && git commit -m "document desktop app"`.

---

## Self-review notes

- Coverage: window (T2), no-Python distribution (T3), data kept outside the app (T1), second-launch behaviour (T2), SmartScreen and WebView2 caveats (T4). Code signing and Mac builds are explicitly out of scope.
- The source version and the packaged app use different databases by design, and the README says so; this avoids the packaged app silently reading development data.
