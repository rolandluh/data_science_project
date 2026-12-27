"""Small border file, ready-compressed copies (src/page_files.py) and what the browser may reuse (src/serve.py)."""
import gzip
import http.client
import json
import os
import threading
from http.server import ThreadingHTTPServer

import pytest

import page_files as PF
import refresh as RF
import serve

LEFT = [[8.0, 48.0], [9.123456, 48.0], [9.123456, 48.00001], [9.123456, 49.0], [8.0, 49.0], [8.0, 48.0]]
RIGHT = [[9.123456, 48.0], [10.0, 48.0], [10.0, 49.0], [9.123456, 49.0], [9.123456, 48.0]]


def feature(ags, ring):
    return {"type": "Feature", "properties": {"AGS": ags, "GEN": "x"}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


@pytest.fixture
def processed(tmp_path):
    folder = tmp_path / "processed"
    (folder / "app").mkdir(parents=True)
    for name, features in (("kreise_bw", [feature("08111", LEFT), feature("08115", RIGHT)]),
                           ("laender", [feature("09", RIGHT), feature("08", LEFT)])):
        (folder / f"{name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    (folder / "app" / "candidates.json").write_text('{"rows":[1,2,3]}', encoding="utf-8")
    return folder


def test_borders_keep_every_district_and_only_our_state(processed):
    data = json.loads(PF.write_borders(processed).read_text(encoding="utf-8"))
    assert [f["properties"]["AGS"] for f in data["features"]] == ["08111", "08115"]
    left, right = (f["geometry"]["coordinates"][0][0] for f in data["features"])
    assert left == [[8.0, 48.0], [9.1235, 48.0], [9.1235, 49.0], [8.0, 49.0], [8.0, 48.0]]  # rounded, no repeated point
    assert {tuple(p) for p in left} & {tuple(p) for p in right} == {(9.1235, 48.0), (9.1235, 49.0)}  # no gap between them
    assert data["state"]["coordinates"][0][0] == left


def test_compressed_copies_match_and_are_renewed(processed):
    assert not PF.complete(processed)
    assert PF.write_release(processed) == 4 and PF.complete(processed)
    source = processed / "app" / "candidates.json"
    source.write_text('{"rows":[4]}', encoding="utf-8")
    PF.write_release(processed)
    assert gzip.decompress(PF.compressed(source).read_bytes()) == source.read_bytes()
    assert not list(processed.rglob("*.new"))


def test_failure_leaves_no_outdated_copy(processed):
    PF.write_release(processed)
    (processed / "laender.geojson").write_text("broken", encoding="utf-8")
    with pytest.raises(ValueError):
        PF.write_release(processed)
    assert not list(processed.rglob("*.gz"))


def test_new_code_here_does_not_recompute_the_results():
    assert "page_files.py" not in RF.RESULT_CODE


def test_local_server_sends_a_file_again_when_it_differs_even_if_it_is_older(tmp_path, monkeypatch):
    """Two copies of the project on one address: the older page must not be hidden by the newer one in the browser."""
    monkeypatch.setattr(serve, "ROOT", tmp_path)
    page = tmp_path / "index.html"
    page.write_text("page", encoding="utf-8")
    os.utime(page, (1_700_000_000, 1_700_000_000))
    server = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def get(path, since=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        connection.request("GET", path, headers={"If-Modified-Since": since} if since else {})
        response = connection.getresponse()
        response.read()
        connection.close()
        return response

    try:
        saved = get("/").getheader("Last-Modified")
        for path in ("/", "/index.html"):
            assert get(path, saved).status == 304  # unchanged: the saved copy is used
            assert get(path, "Thu, 24 Dec 2026 12:00:00 GMT").status == 200  # saved copy is newer, but another file
    finally:
        server.shutdown()
        server.server_close()
