"""Language model of the chat: its answers are checked, and the chat works without it. The model itself is not needed here."""
import json
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import assistant

ROOT = Path(__file__).resolve().parents[1]


def page(tmp_path, text, answer):
    case = {"places": ["Ulm", "Stuttgart", "Aalen"], "kreise": [{"name": "Ostalbkreis", "type": "Landkreis"}], "cases": [[text, answer]]}
    (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
    run = subprocess.run(["node", "tests/js/run_assistant.mjs", str(tmp_path / "case.json")], capture_output=True, cwd=ROOT, check=True)
    return json.loads(run.stdout.decode("utf-8"))[0]


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")


@needs_node
@pytest.mark.parametrize("text, answer, expected", [
    ("something speedy near ulm", {"action": "search", "place": "ulm", "charger": "dc"}, {"place": "Ulm", "charger": "dc"}),
    ("something in ulm", {"action": "search", "place": "ulm", "budget_eur": 3000000, "radius_km": 7, "count": 4}, {"place": "Ulm"}),  # invented numbers
    ("something in ulm", {"action": "search", "place": "Berlin"}, {"place": "Ulm"}),  # the rules win, and Berlin does not exist here
    ("400 grand in aalen", {"action": "search", "place": "aalen", "budget_eur": 400000}, {"place": "Aalen", "budget_eur": 400000}),
    ("11 kw boxes in aalen", {"action": "search", "place": "aalen", "budget_eur": 11000}, {"place": "Aalen"}),  # a power is no budget
    ("a dozen in ulm", {"action": "search", "place": "ulm", "count": 12}, {"place": "Ulm", "count": 12}),
])
def test_answer_of_the_model_is_checked(tmp_path, text, answer, expected):
    assert page(tmp_path, text, answer)["out"] == {"action": "search", **expected}


@needs_node
def test_what_only_the_model_found_is_shown(tmp_path):
    shown = page(tmp_path, "speedy ones for 400 grand in aalen", {"action": "search", "place": "aalen", "charger": "ac", "budget_eur": 400000})["shown"]
    assert "normal charging (AC)" in shown and "€400,000" in shown
    assert page(tmp_path, "speedy DC in aalen", {"action": "search", "place": "aalen", "charger": "dc"})["shown"] == ""  # the rules knew it


@needs_node
def test_other_topics_and_damaged_answers(tmp_path):
    assert page(tmp_path, "can you recommend a restaurant in ulm", {"action": "other"})["out"] == {"action": "other"}
    assert page(tmp_path, "DC in ulm, 1 million", {"action": "other"})["out"]["place"] == "Ulm"  # clear for the rules
    for damaged in (None, [], {"action": "search", "place": 5, "kreise": "x", "budget_eur": "much"}):
        page(tmp_path, "something in ulm", damaged)


@needs_node
@pytest.mark.parametrize("text, expected", [("top 5 DC 5 km around Ulm, 2 million", False), ("schnelllader um stutgart", False), ("something quick near ulm", True)])
def test_only_unclear_messages_need_the_model(tmp_path, text, expected):
    assert page(tmp_path, text, {"action": "other"})["unclear"] is expected


@pytest.fixture
def model(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        content = json.dumps({"action": "search", "place": "ulm"})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"choices": [{"message": {"content": self.content}}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(assistant, "URL", f"http://127.0.0.1:{server.server_port}")
    yield Handler
    server.shutdown()


def test_message_is_read(model):
    assert assistant.read_message(b'{"text": "in ulm"}') == {"action": "search", "place": "ulm"}
    model.content = "no JSON"
    assert assistant.read_message(b'{"text": "in ulm"}') is None


@pytest.mark.parametrize("body", [b"", b"[]", b'{"text": 5}', b'{"text": ""}', json.dumps({"text": "x" * 301}).encode()])
def test_wrong_requests_are_refused(model, body):
    assert assistant.read_message(body) is None


def test_busy_or_switched_off(model, monkeypatch):
    with assistant._one_at_a_time:
        assert assistant.read_message(b'{"text": "in ulm"}') is None
    monkeypatch.setattr(assistant, "URL", "")
    assert assistant.read_message(b'{"text": "in ulm"}') is None and not assistant.is_on()


def test_instructions_are_those_of_the_training():
    notebook = json.loads((ROOT / "ai/train_assistant.ipynb").read_text(encoding="utf-8")) if (ROOT / "ai").is_dir() else pytest.skip("not in the server image")
    source = next(s for s in ("".join(c["source"]) for c in notebook["cells"]) if 'SYSTEM = """' in s)
    assert re.search('SYSTEM = """(.*?)"""', source, re.S)[1] == assistant.SYSTEM
