"""Downloads for the pipeline: retries, complete files only, and the newest charging register.

Used by src/extract.py, src/extract_traffic.py and src/refresh.py. Every request names this program (User-Agent):
the OpenStreetMap parking servers refuse requests without one (HTTP 406).
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "ev-charging-refresh/1.0 (research pipeline)"
TIMEOUT_SECONDS = 120  # without any data from the server, not for the whole download
WAIT_SECONDS = (10, 30, 90)  # pauses between attempts, so 4 attempts in total
FINAL_CODES = (400, 401, 403, 404, 405, 406, 410)  # asking again does not help

# The scheduled refresh sets this to data/processed of the release that is online (see keep_previous)
PREVIOUS_ENV = "PREVIOUS_PROCESSED"
# ... and this to a file that lists the outputs whose source was down, so the refresh can report them
UNAVAILABLE_ENV = "UNAVAILABLE_SOURCES_FILE"

REGISTER_PAGE = ("https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/"
                 "DownloadundKontakt.html")
REGISTER_LINK = re.compile(r"""href=["']([^"']*?Ladesaeulenregister[^"']*?(\d{4}-\d{2}-\d{2})\.csv)["']""", re.I)


class DownloadError(OSError):
    """A source could not be downloaded after all attempts."""


def with_retries(what: str, action):
    """Run action(); after a network problem wait and try again. A final answer such as 404 is not repeated."""
    for wait in (*WAIT_SECONDS, None):
        try:
            return action()
        except (OSError, ValueError) as error:  # URLError, timeouts, broken connections; ValueError: broken JSON
            final = isinstance(error, urllib.error.HTTPError) and error.code in FINAL_CODES
            if final or wait is None:
                raise DownloadError(f"{what} could not be downloaded: {error}") from error
            print(f"  {what}: {error}; next attempt in {wait} s", flush=True)
            time.sleep(wait)


def _open(url: str, data: bytes | None = None, timeout: float = TIMEOUT_SECONDS):
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT}),
                                  timeout=timeout)


def fetch(url: str, path: Path, check=None) -> Path:
    """Download url to path. The file appears under its name only when it is complete.

    check(file) may raise ValueError when the content is wrong (some servers send an error page with status 200).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")

    def attempt():
        with _open(url) as response, open(part, "wb") as file:
            shutil.copyfileobj(response, file, 1024 * 1024)
            expected = response.headers.get("Content-Length")
        size = part.stat().st_size
        if size == 0 or (expected and size != int(expected)):
            raise OSError(f"incomplete download ({size:,} of {expected or 'unknown'} bytes)")
        if check:
            check(part)
        os.replace(part, path)
        return path

    try:
        return with_retries(path.name, attempt)
    finally:
        part.unlink(missing_ok=True)


def post_for_json(urls: list[str], fields: dict, what: str, check=None, timeout: float = 330) -> dict:
    """Send a form to the first server that answers with usable JSON; every attempt goes through all servers."""
    body = urllib.parse.urlencode(fields).encode()

    def attempt():
        problems = []
        for url in urls:
            try:
                with _open(url, body, timeout) as response:
                    answer = json.loads(response.read())
                if check:
                    check(answer)
                return answer
            except (OSError, ValueError) as error:
                problems.append(f"{urllib.parse.urlsplit(url).netloc}: {error}")
        raise OSError("; ".join(problems))

    return with_retries(what, attempt)


def keep_previous(out: Path, error: Exception) -> None:
    """A source is down: use its file of the release that is online, or raise the error when there is none.

    Only the scheduled refresh sets PREVIOUS_PROCESSED; on a team computer a failed download still stops the run.
    """
    folder = os.environ.get(PREVIOUS_ENV, "")
    previous = Path(folder) / out.name
    if not folder or not previous.is_file():
        raise error
    shutil.copy2(previous, out)
    if record := os.environ.get(UNAVAILABLE_ENV, ""):
        with open(record, "a", encoding="utf-8") as file:
            file.write(out.name + "\n")
    print(f"WARNING: {error}. Kept {out.name} of the current release.", flush=True)


# ---------------------------------------------------------------------------
# Charging register: a new dated file name every few weeks, old files disappear
# ---------------------------------------------------------------------------


def newest_register(page: str, base: str = REGISTER_PAGE) -> tuple[str, str]:
    """(url, date) of the newest charging register CSV linked on the download page."""
    links = [(date, urllib.parse.urljoin(base, html.unescape(href))) for href, date in REGISTER_LINK.findall(page)]
    if not links:
        raise ValueError("no Ladesaeulenregister_<date>.csv link on the Bundesnetzagentur download page")
    date, url = max(links)
    return url, date


def discover_register() -> tuple[str, str]:
    def attempt():
        with _open(REGISTER_PAGE) as response:
            return response.read().decode("utf-8", errors="replace")

    return newest_register(with_retries("charging register page", attempt))


def register_file(raw: Path) -> Path:
    """The register CSV to use: CHARGERS_URL if set, else the newest one already in raw, else the newest online."""
    url = os.environ.get("CHARGERS_URL", "")
    if not url:
        local = sorted(raw.glob("Ladesaeulenregister_*.csv"), key=lambda p: re.findall(r"\d{4}-\d{2}-\d{2}", p.name))
        if local:
            return local[-1]
        url, _ = discover_register()
    path = raw / url.rsplit("/", 1)[-1]
    return path if path.exists() else fetch(url, path)
