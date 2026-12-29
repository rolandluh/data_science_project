"""Static file server for the map (replaces `python -m http.server`) that also records frontend errors.

Usage: python src/serve.py [port]    ->  http://localhost:8000/app/
The browser posts errors to /log-error; they are appended to logs/error.log.
Only this computer can open the pages, and hidden files (.env.local with the database password, .git) are never sent.
"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys

import assistant
from error_log import log_frontend_report

ROOT = Path(__file__).resolve().parent.parent
MAX_BODY = 20_000
HOST = "127.0.0.1"  # this computer only, not everyone in the same network


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # Revalidate every file: after a pipeline run or a code change the browser never mixes an old page with new data
        # (unchanged files still come from the cache via 304 Not Modified)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_head(self):  # used by GET and HEAD
        parts = Path(self.translate_path(self.path)).relative_to(self.directory).parts
        if any(part.startswith(".") or "~" in part for part in parts):  # "~": short Windows names such as ENV~1.LOC
            self.send_error(404)
            return None
        # Python answers "not changed" whenever the browser's copy is newer. With two copies of the project (another
        # branch in its own folder) on the same address, the page of the other folder stays visible. Only the same date counts.
        path = Path(self.translate_path(self.path))
        path = path / "index.html" if path.is_dir() else path
        if path.is_file() and self.headers.get("If-Modified-Since") != self.date_time_string(path.stat().st_mtime):
            del self.headers["If-Modified-Since"]
        return super().send_head()

    def send_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/assistant":
            self.send_json({"on": assistant.is_on()})
            return
        super().do_GET()

    def do_POST(self):
        if self.path == "/api/assistant":
            length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
            answer = assistant.read_message(self.rfile.read(length))
            if answer is None:
                self.send_error(503)
            else:
                self.send_json(answer)
            return
        if self.path != "/log-error":
            self.send_error(404)
            return
        length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
        if not log_frontend_report(self.rfile.read(length)):
            self.send_error(400)
            return
        self.send_response(204)
        self.end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Serving {ROOT} at http://localhost:{port}/app/  (errors -> {Path('logs/error.log')})")
    ThreadingHTTPServer((HOST, port), Handler).serve_forever()
