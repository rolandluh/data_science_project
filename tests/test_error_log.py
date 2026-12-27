"""Error log (src/error_log.py) and local web server (src/serve.py): no flooding, no hidden files."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import error_log
import serve


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(error_log, "LOG_PATH", tmp_path / "logs" / "error.log")
    error_log._report_times.clear()
    yield error_log.LOG_PATH
    error_log._report_times.clear()


def test_log_never_grows_beyond_its_limit(log, monkeypatch):
    monkeypatch.setattr(error_log, "MAX_LOG_BYTES", 1000)
    for number in range(300):
        error_log.log_error("backend", f"error {number} " + "x" * 80)
    files = sorted(p.name for p in log.parent.iterdir())
    assert files == ["error.log", "error.log.1", "error.log.2", "error.log.3"]
    assert sum(p.stat().st_size for p in log.parent.iterdir()) < 5000
    assert "error 299" in log.read_text()  # the newest entry is kept


def test_flood_of_reports_is_dropped_but_backend_errors_are_logged(log, monkeypatch):
    report = json.dumps({"message": "boom", "stack": "y\n" * 2000}).encode()
    assert all(error_log.log_frontend_report(report) for _ in range(500))
    assert log.read_text().count("| frontend |") == error_log.MAX_REPORTS_PER_MINUTE
    assert log.stat().st_size < 10_000
    error_log.log_error("backend:refresh.py", "important")
    assert "important" in log.read_text()

    later = error_log.time.monotonic() + 61
    monkeypatch.setattr(error_log.time, "monotonic", lambda: later)
    error_log.log_frontend_report(report)
    assert log.read_text().count("| frontend |") == error_log.MAX_REPORTS_PER_MINUTE + 1


def test_report_cannot_fake_another_entry(log):
    report = {"message": "a\n2026-12-23 | backend | fake", "stack": "s\n2026-12-23 | backend | fake"}
    error_log.log_frontend_report(json.dumps(report).encode())
    first, *others = log.read_text().splitlines()
    assert "| frontend | a" in first and others and all(line.startswith("    ") for line in others)


def test_local_server_sends_pages_but_no_hidden_files(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "index.html").write_text("page")
    (tmp_path / ".env.local").write_text("DATABASE_URL=secret")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("secret")

    class Handler(serve.Handler):
        def __init__(self, *args, **kwargs):
            serve.SimpleHTTPRequestHandler.__init__(self, *args, directory=str(tmp_path), **kwargs)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((serve.HOST, 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    try:
        assert serve.HOST == "127.0.0.1"
        assert urllib.request.urlopen(address + "/app/").read() == b"page"
        for path in ("/.env.local", "/%2eenv.local", "/app/../.env.local", "/app/%2e%2e/.env.local", "/.git/config",
                     "/.git/", "/ENV~1.LOC"):
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(address + path)
            assert error.value.code == 404, path
    finally:
        server.shutdown()
        server.server_close()
