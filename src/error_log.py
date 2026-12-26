"""Central error log: every backend and frontend error is appended to logs/error.log with a timestamp.

Importing this module installs a hook that logs uncaught exceptions of any pipeline script.
Use log_error() for errors that are caught but should still be recorded.
The browser app reports its errors through src/serve.py or, on the server, src/api.py (POST /log-error).
Anyone can send such reports, so their number and length are limited, and the log never grows beyond about
(OLD_LOGS + 1) * MAX_LOG_BYTES: a full error.log becomes error.log.1, and the oldest one is deleted.
"""
from collections import deque
from datetime import datetime
from pathlib import Path
import json
import os
import sys
import threading
import time
import traceback

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "error.log"
MAX_LOG_BYTES, OLD_LOGS = 5_000_000, 3
MAX_REPORTS_PER_MINUTE = 30  # per process; more reports of web pages are dropped
MAX_STACK_LINES = 30
_lock = threading.Lock()
_report_times = deque()  # when the reports of the last minute arrived


def _start_new_log_if_full():
    try:
        if LOG_PATH.stat().st_size < MAX_LOG_BYTES:
            return
        names = [LOG_PATH] + [LOG_PATH.with_name(f"{LOG_PATH.name}.{n}") for n in range(1, OLD_LOGS + 1)]
        for newer, older in reversed(list(zip(names, names[1:]))):
            if newer.exists():
                os.replace(newer, older)
    except OSError:  # no log yet, or another program has it open (Windows): logging itself must go on
        pass


def _too_many_reports():
    now = time.monotonic()
    with _lock:
        while _report_times and now - _report_times[0] > 60:
            _report_times.popleft()
        if len(_report_times) >= MAX_REPORTS_PER_MINUTE:
            return True
        _report_times.append(now)
        return False


def log_error(source, message):
    """Append one entry: ISO timestamp | source | message. Multi-line messages are indented under the first line."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    lines = str(message).strip().splitlines() or [""]
    entry = f"{stamp} | {source} | {lines[0]}\n" + "".join(f"    {line}\n" for line in lines[1:])
    with _lock:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        _start_new_log_if_full()
        with open(LOG_PATH, "a", encoding="utf-8") as file:
            file.write(entry)


def log_frontend_report(body: bytes) -> bool:
    """Log an error report of a web page (JSON with message, stack and url); False when it cannot be read."""
    if _too_many_reports():
        return True  # the page cannot do anything about it
    try:
        report = json.loads(body or b"{}")
        where = f" @ {str(report['url'])[:500]}" if report.get("url") else ""
        message = " ".join(str(report.get("message", ""))[:2000].splitlines())
        stack = "\n".join(str(report.get("stack", ""))[:4000].splitlines()[:MAX_STACK_LINES])
        log_error("frontend", f"{message}{where}\n{stack}")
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
