"""Central error log: every backend and frontend error is appended to logs/error.log with a timestamp.

Importing this module installs a hook that logs uncaught exceptions of any pipeline script.
Use log_error() for errors that are caught but should still be recorded.
The browser app reports its errors through src/serve.py or, on the server, src/api.py (POST /log-error).
"""
from datetime import datetime
from pathlib import Path
import json
import sys
import threading
import traceback

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "error.log"
_lock = threading.Lock()


def log_error(source, message):
    """Append one entry: ISO timestamp | source | message. Multi-line messages are indented under the first line."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    lines = str(message).strip().splitlines() or [""]
    entry = f"{stamp} | {source} | {lines[0]}\n" + "".join(f"    {line}\n" for line in lines[1:])
    with _lock:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as file:
            file.write(entry)


def log_frontend_report(body: bytes) -> bool:
    """Log an error report of a web page (JSON with message, stack and url); False when it cannot be read."""
    try:
        report = json.loads(body or b"{}")
        where = f" @ {str(report['url'])[:500]}" if report.get("url") else ""
        log_error("frontend", f"{str(report.get('message', ''))[:2000]}{where}\n{str(report.get('stack', ''))[:4000]}")
        return True
    except Exception as error:  # a broken report must never break the server
        log_error("backend", f"Could not read frontend error report: {error!r}")
        return False


def _excepthook(exc_type, exc, tb):
    if not issubclass(exc_type, KeyboardInterrupt):
        script = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "python"
        log_error(f"backend:{script}", "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.__excepthook__(exc_type, exc, tb)


sys.excepthook = _excepthook
