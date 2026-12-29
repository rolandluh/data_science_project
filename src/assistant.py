"""Asks the trained language model what a chat message means (ai/train_assistant.ipynb, Qwen2.5 1.5B, compressed).

The model runs in its own program, llama.cpp ("llama-server"). It only turns a sentence into settings such as
{"action": "search", "place": "ulm", "charger": "dc"}. app/js/assistant.js checks them, and the optimizer calculates.
Used by src/serve.py (team computer) and src/api.py (server): GET /api/assistant = is it on?, POST = read a message.
Without the model the chat works with its rules only. Start it on a team computer: python src/assistant.py
Messages are not saved or logged.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

URL = os.environ.get("ASSISTANT_URL", "http://127.0.0.1:8099")  # address of llama-server; empty = off
FOLDER = Path(os.environ.get("ASSISTANT_FOLDER", Path.home() / "ev-assistant-local"))  # program and model, not in the project
THREADS = 2          # processor cores for the model, as on a small server
MAX_CHARS = 300      # same as the input field of the chat
TIMEOUT_SECONDS = 8  # then the chat goes on with its rules

# Exactly the instructions of the training (step 3 of the notebook); other instructions make the answers worse
SYSTEM = """You turn a question about new charging stations in Baden-Württemberg into settings. Answer only with JSON.
Leave out everything the user did not mention. Copy names exactly as the user typed them.
action: "search" if the user wants charging sites, otherwise "other" (then no other field)
place: town in the centre of the search (never Baden-Württemberg)
radius_km: radius in kilometres
kreise: list of districts (Landkreis, Stadtkreis), with the word Kreis if the user typed it
charger: "ac" (normal, slow), "dc" (fast) or "both"
budget_eur: budget without a charger type; budget_ac_eur and budget_dc_eur: budgets given for AC and for DC
count: how many sites the user wants
Example: "die 3 besten Schnelllader 10 km um Ulm, 2 Mio Euro" -> {"action":"search","place":"Ulm","radius_km":10,"charger":"dc","budget_eur":2000000,"count":3}
Example: "sites in Kreis Calw" -> {"action":"search","kreise":["Kreis Calw"]}
Example: "Wie geht es dir?" -> {"action":"other"}"""
_TEXT, _NUMBER = {"type": "string"}, {"type": "number"}
SCHEMA = {
    "type": "object", "required": ["action"], "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["search", "other"]}, "place": _TEXT, "radius_km": _NUMBER,
        "kreise": {"type": "array", "items": _TEXT}, "charger": {"type": "string", "enum": ["ac", "dc", "both"]},
        "budget_eur": _NUMBER, "budget_ac_eur": _NUMBER, "budget_dc_eur": _NUMBER, "count": {"type": "integer"},
    },
}
_one_at_a_time = threading.Lock()  # a second message does not wait: the chat uses its rules


def is_on() -> bool:
    """Does the model program answer? It also answers while the model sleeps."""
    if not URL:
        return False
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=1) as reply:
            return reply.status == 200
    except (OSError, ValueError):
        return False


def read_message(body: bytes) -> dict | None:
    """Settings for the message in {"text": "..."}; None if the model is off, busy, too slow or the request is wrong."""
    try:
        text = json.loads(body)["text"]
    except (ValueError, KeyError, TypeError):
        return None
    if not URL or not isinstance(text, str) or not 0 < len(text) <= MAX_CHARS or not _one_at_a_time.acquire(blocking=False):
        return None
    try:
        question = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}], "temperature": 0, "max_tokens": 120,
                    "response_format": {"type": "json_schema", "json_schema": {"name": "settings", "schema": SCHEMA}}}
        request = urllib.request.Request(f"{URL}/v1/chat/completions", json.dumps(question).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:
            answer = json.loads(json.load(reply)["choices"][0]["message"]["content"])
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    finally:
        _one_at_a_time.release()


def main() -> int:
    """Start the model on a team computer until Ctrl+C."""
    program = next((p for p in (FOLDER / "llama").glob("llama-server*") if p.suffix in ("", ".exe")), None)
    model = next((FOLDER / "model").glob("*.gguf"), None)
    if not program or not model:
        print(f"Missing in {FOLDER}: llama/llama-server (github.com/ggml-org/llama.cpp) and model/*.gguf (for_the_server on bwJupyter)")
        return 1
    print(f"Chat assistant: {model.name} at {URL} (stop with Ctrl+C)")
    return subprocess.call([str(program), "-m", str(model), "--host", "127.0.0.1", "--port", URL.rsplit(":", 1)[-1], "-c", "2048", "-np", "1",
                            "-t", str(THREADS), "-tb", str(THREADS), "--cache-ram", "0", "--sleep-idle-seconds", "600", "--no-ui"])


if __name__ == "__main__":
    sys.exit(main())
