"""Downloads (src/download.py) against a small local web server that fails on purpose."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import download as D
import extract as X


@pytest.fixture
def server(monkeypatch):
    """Answers each path with its list of (status, body) in turn; the last one repeats. Records what was asked."""
    monkeypatch.setattr(D, "WAIT_SECONDS", (0, 0))
    plan, seen = {}, []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append((self.path, self.headers.get("User-Agent")))
            answers = plan[self.path]
            status, body = answers.pop(0) if len(answers) > 1 else answers[0]
            self.send_response(status)
            # "cut" stands for a connection that breaks: fewer bytes than announced
            self.send_header("Content-Length", str(len(body) + (100 if body == b"cut" else 0)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.plan, httpd.seen, httpd.url = plan, seen, f"http://127.0.0.1:{httpd.server_port}"
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_fetch_tries_again_and_names_the_program(server, tmp_path):
    server.plan["/a.csv"] = [(502, b"busy"), (200, b"cut"), (200, b"complete")]
    assert D.fetch(f"{server.url}/a.csv", tmp_path / "raw" / "a.csv").read_bytes() == b"complete"
    assert len(server.seen) == 3 and {agent for _, agent in server.seen} == {D.USER_AGENT}


def test_failed_fetch_leaves_no_file_behind(server, tmp_path):
    server.plan["/a.csv"] = [(200, b"cut")]
    with pytest.raises(D.DownloadError, match="a.csv"):
        D.fetch(f"{server.url}/a.csv", tmp_path / "a.csv")
    assert len(server.seen) == 3 and list(tmp_path.iterdir()) == []


def test_missing_page_is_not_asked_again(server, tmp_path):
    server.plan["/gone.csv"] = [(404, b"")]
    with pytest.raises(D.DownloadError, match="404"):
        D.fetch(f"{server.url}/gone.csv", tmp_path / "gone.csv")
    assert len(server.seen) == 1


def test_error_page_with_status_200_is_not_saved(server, tmp_path):
    server.plan["/park.csv"] = [(200, b"<ServiceException/>"), (200, b"FID,name,geometry\n1,a,POINT (9 48)\n")]
    path = D.fetch(f"{server.url}/park.csv", tmp_path / "park.csv", check=X._check_parking_csv)
    assert path.read_text().startswith("FID") and len(server.seen) == 2


def test_parking_query_uses_the_next_server_and_rejects_cut_off_results(server):
    server.plan["/one"] = [(504, b"")]
    server.plan["/two"] = [(200, b'{"elements": [], "remark": "runtime error: Query timed out"}'),
                           (200, b'{"elements": [{"id": 1}]}')]
    answer = D.post_for_json([f"{server.url}/one", f"{server.url}/two"], {"data": "query"}, "parking", X._check_overpass)
    assert answer["elements"] == [{"id": 1}]
    assert [path for path, _ in server.seen] == ["/one", "/two", "/one", "/two"]


def _offline(*args, **kwargs):
    raise D.DownloadError("source is down")


def test_source_down_keeps_the_file_of_the_current_release(tmp_path, monkeypatch):
    previous = tmp_path / "previous"
    previous.mkdir()
    for name in ("parkplaetze_osm_bw.geojson", "parkplaetze_bw.geojson", "strassen_osm_bw.geojson", "poi_osm_bw.geojson"):
        (previous / name).write_text(name)
    for constant, name in (("OSM_PARK_OUT", "parkplaetze_osm_bw.geojson"), ("PARK_OUT", "parkplaetze_bw.geojson"),
                           ("OSM_ROADS_OUT", "strassen_osm_bw.geojson"), ("OSM_POIS_OUT", "poi_osm_bw.geojson")):
        monkeypatch.setattr(X, constant, tmp_path / name)
    monkeypatch.setattr(X, "PARK_CSV_PATH", tmp_path / "missing.csv")
    monkeypatch.setattr(X, "OSM_PBF_PATH", tmp_path / "missing.pbf")
    monkeypatch.setattr(D, "fetch", _offline)
    monkeypatch.setattr(D, "post_for_json", _offline)
    steps = (X.save_osm_parking, X.save_parking, X.save_osm_roads, X.save_osm_pois)
    X._osm_download_error.cache_clear()
    try:
        monkeypatch.delenv(D.PREVIOUS_ENV, raising=False)
        for step in steps:  # on a team computer the run stops
            with pytest.raises(D.DownloadError):
                step()
        monkeypatch.setenv(D.PREVIOUS_ENV, str(previous))
        for step in steps:
            step()
    finally:
        X._osm_download_error.cache_clear()
    for file in previous.iterdir():
        assert (tmp_path / file.name).read_text() == file.name


def test_register_prefers_setting_then_local_file_then_newest_online(tmp_path, monkeypatch):
    fetched = []
    monkeypatch.setattr(D, "fetch", lambda url, path: fetched.append(url) or path)
    monkeypatch.setattr(D, "discover_register", lambda: ("https://x.de/Ladesaeulenregister_BNetzA_2026-12-08.csv", "2026-12-08"))
    monkeypatch.delenv("CHARGERS_URL", raising=False)
    assert D.register_file(tmp_path).name == "Ladesaeulenregister_BNetzA_2026-12-08.csv" and len(fetched) == 1
    for date in ("2026-09-01", "2026-10-06"):
        (tmp_path / f"Ladesaeulenregister_BNetzA_{date}.csv").touch()
    assert D.register_file(tmp_path).name == "Ladesaeulenregister_BNetzA_2026-10-06.csv" and len(fetched) == 1
    monkeypatch.setenv("CHARGERS_URL", "https://x.de/Ladesaeulenregister_BNetzA_2026-11-10.csv")
    assert D.register_file(tmp_path).name == "Ladesaeulenregister_BNetzA_2026-11-10.csv" and len(fetched) == 2
