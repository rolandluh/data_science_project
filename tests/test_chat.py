"""Chat of the recommender page: what it understands, what it asks for and which settings it fills in."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")

ROOT = Path(__file__).resolve().parents[1]
PLACES = ["Stuttgart", "Ulm", "Tübingen", "Reutlingen", "Freiburg im Breisgau", "Aalen", "Weil am Rhein", "Weil der Stadt", "Forst"]
KREISE = [{"name": "Tübingen", "type": "Landkreis"}, {"name": "Reutlingen", "type": "Landkreis"}, {"name": "Ulm", "type": "Stadtkreis"}]


def talk(tmp_path, *texts, result=None, kw=(11, 150)):
    case = {"places": PLACES, "kreise": KREISE, "standard": {"AC": 500_000, "DC": 2_000_000}, "talk": texts, "result": result, "facts": {"kw": dict(zip(("AC", "DC"), kw))},
            "explain": json.loads((ROOT / "app/explain.json").read_text(encoding="utf-8"))}
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    run = subprocess.run(["node", "tests/js/run_chat.mjs", str(path)], capture_output=True, cwd=ROOT, check=True)
    return json.loads(run.stdout.decode("utf-8"))


@pytest.mark.parametrize("text", ["top 5 DC, 5 km around Stuttgart, 2 million", "Die 5 besten Schnelllader 5 km um Stuttgart für 2 Mio"])
def test_complete_question_is_searched_at_once(tmp_path, text):
    answer, = talk(tmp_path, text)
    assert answer["type"] == "search"
    settings = answer["settings"]
    assert (settings["place"], settings["radius"], settings["charger"], settings["count"]) == ("Stuttgart", 5, "dc", 5)
    assert settings["budget"]["DC"] == 2_000_000


def test_asks_for_a_missing_budget_and_offers_the_standard_one(tmp_path):
    ask, search = talk(tmp_path, "DC 5 km around Ulm", "Use the standard budget")
    assert (ask["type"], ask["asked"]) == ("ask", "budget")
    assert "2,000,000" in ask["text"]
    assert search["type"] == "search" and search["settings"]["budget"]["DC"] == 2_000_000


def test_asks_step_by_step(tmp_path):
    answers = talk(tmp_path, "I want to build chargers", "Ulm", "10 km", "AC", "300000")
    assert [a["type"] for a in answers] == ["ask"] * 4 + ["search"]
    settings = answers[-1]["settings"]
    assert (settings["place"], settings["radius"], settings["charger"], settings["budget"]["AC"]) == ("Ulm", 10, "ac", 300_000)


def test_follow_up_keeps_the_other_settings(tmp_path):
    first, second = talk(tmp_path, "DC 5 km around Ulm, 800k", "now 20 km")
    assert second["type"] == "search"
    assert second["settings"]["radius"] == 20
    assert second["settings"]["place"] == "Ulm" and second["settings"]["budget"]["DC"] == first["settings"]["budget"]["DC"] == 800_000


def test_landkreise_need_no_radius(tmp_path):
    answer, = talk(tmp_path, "DC im Landkreis Tübingen und Landkreis Reutlingen für 1 Mio")
    assert answer["type"] == "search" and answer["settings"]["kreise"] == [0, 1]


def test_ambiguous_town_is_asked(tmp_path):
    ask, = talk(tmp_path, "DC 5 km around Weil, 1 million")
    assert ask["type"] == "ask" and {"Weil am Rhein", "Weil der Stadt"} <= set(ask["options"])


def test_unknown_town_is_never_guessed(tmp_path):
    ask, = talk(tmp_path, "DC 5 km around Berlin, 1 million")
    assert ask["type"] == "ask"


def test_other_questions(tmp_path):
    explained, poem = talk(tmp_path, "What does lifetime profit mean?", "write a poem")
    assert explained["type"] == "answer" and explained["text"].startswith("Lifetime profit: ")
    assert (poem["type"], poem["explanation"]) == ("other", None)


@pytest.mark.parametrize("text, part", [("hy", "Hello"), ("Hallo!", "Hello"), ("how are you?", "fine"), ("danke", "welcome"), ("What can you do?", "fill in"),
                                        ("bist du ein Mensch?", "not a person"), ("what is DC?", "150 kW"), ("Was ist der Unterschied zwischen AC und DC?", "150 kW"),
                                        ("is the profit before tax?", "before tax"), ("how accurate is this?", "estimates"),
                                        ("How are the sites ranked?", "How the picks are made")])
def test_simple_questions_are_answered(tmp_path, text, part):
    answer, = talk(tmp_path, text)
    assert answer["type"] == "answer" and part in answer["text"]


@pytest.mark.parametrize("text", ["hi, top 5 DC in Ulm", "what are the best DC sites in Ulm?", "Was sind gute Standorte in Aalen?", "how about Ulm with DC?"])
def test_searches_are_not_mistaken_for_small_talk(tmp_path, text):
    answer, = talk(tmp_path, text)
    assert answer["type"] == "ask"


def test_simple_question_in_between_does_not_end_the_search(tmp_path):
    _, between, search = talk(tmp_path, "DC 5 km around Ulm", "what is DC?", "800k")
    assert between["type"] == "ask" and between["asked"] == "budget" and "150 kW" in between["text"]
    assert search["type"] == "search" and search["settings"]["budget"]["DC"] == 800_000


@pytest.mark.parametrize("text", ["yes", "ok", "Ja, bitte"])
def test_yes_means_the_offered_standard_budget(tmp_path, text):
    _, search = talk(tmp_path, "DC 5 km around Ulm", text)
    assert search["type"] == "search" and search["settings"]["budget"]["DC"] == 2_000_000


def test_two_towns_are_compared(tmp_path):
    first, ask, answer = talk(tmp_path, "Tübingen und Reutlingen, DC, 10 km, 1 Mio", "compare Ulm and Aalen", "yes")
    assert (first["type"], first["settings"]["place"], first["other"]) == ("compare", "Tübingen", "Reutlingen")
    assert (ask["type"], ask["settings"]["place"], ask["other"], ask["settings"]["radius"]) == ("compare", "Ulm", "Aalen", 10)


def test_compare_with_the_current_town(tmp_path):
    _, answer = talk(tmp_path, "DC 10 km around Ulm, 1 million", "compare with Aalen")
    assert (answer["type"], answer["settings"]["place"], answer["other"]) == ("compare", "Ulm", "Aalen")


@pytest.mark.parametrize("text, budget", [("double the budget", 400_000), ("Budget halbieren", 100_000)])
def test_budget_is_doubled_or_halved(tmp_path, text, budget):
    _, answer = talk(tmp_path, "AC 5 km around Ulm, 200000", text)
    assert answer["type"] == "search" and answer["settings"]["budget"]["AC"] == budget


def test_whole_state(tmp_path):
    answer, = talk(tmp_path, "DC in ganz Baden-Württemberg, 5 Mio")
    assert answer["type"] == "search" and answer["settings"]["kreise"] == [0, 1, 2]


@pytest.mark.parametrize("text", ["make it cheaper", "remove that"])
def test_unknown_change_is_admitted(tmp_path, text):
    _, answer = talk(tmp_path, "AC 5 km around Ulm, 200000", text)
    assert answer["type"] == "answer" and "did not understand" in answer["text"]


def site(rank, npv, payback, hours, low=()):
    return {"id": 100 + rank, "rank": rank, "where": f"Town{rank}, car park", "npv": npv, "investment": 155_000, "points": 2, "payback": payback, "years": 10,
            "hours": hours, "residents": 1000 * rank, "destinations": rank, "stationKm": 0.5, "kwh": 100, "low": list(low)}


def result(type_="DC", **changes):
    return {"type": type_, "area": "within 5 km of Ulm", "budget": 1_000_000, "used": 465_000, "inArea": 50, "profitable": 13, "cheapest": 155_000,
            "skippedSpacing": 10, "skippedBudget": 0, "nearExisting": 7,
            "sites": [site(1, 310_000, 3, 4), site(2, 155_000, 4, 3, ["far from stations with usage data"]), site(3, 77_500, 5, 5)], **changes}


SEARCH = "DC 5 km around Ulm, 1 million"


@pytest.mark.parametrize("text, parts", [
    ("why is the first one so good?", ["Town1", "€2 per euro", "€1 per euro"]),
    ("Warum ist der zweite schlechter?", ["Town2", "€1 per euro", "low confidence"]),
    ("how much do they cost together?", ["all 3 sites", "€465,000", "€542,500", "3 to 5 years"]),
    ("how much do the first 2 cost", ["first 2 sites", "€310,000", "€465,000"]),
    ("compare 1 and 2", ["Town1", "Town2", "€2 against €1"]),
    ("which one is the busiest?", ["Town3", "5 hours"]),
    ("which is the cheapest?", ["cost the same"]),
    ("when do I get my money back fastest?", ["Town1", "3 years"]),
    ("how sure is the second one?", ["low confidence", "far from stations"]),
    ("which ones are risky?", ["1 site of 3", "number 2"]),
    ("tell me about the last one", ["Town3", "€77,500"]),
    ("number 9", ["only 3"]),
    ("why only 3?", ["7 candidates", "37 would not be profitable", "10 profitable ones", "not the limit", "€535,000"]),
])
def test_questions_about_the_result(tmp_path, text, parts):
    _, answer = talk(tmp_path, SEARCH, text, result=[result()])
    assert answer["type"] == "result"
    assert not [part for part in parts if part not in answer["text"]], answer["text"]


def test_a_used_up_budget_is_named_as_the_limit(tmp_path):
    _, answer = talk(tmp_path, SEARCH, "why not more sites?", result=[result(budget=500_000, profitable=40)])
    assert "budget is the limit" in answer["text"] and "27 more" in answer["text"] and "€155,000" in answer["text"]


def test_save_and_show(tmp_path):
    _, first, top, every, show = talk(tmp_path, SEARCH, "save the first one", "save the top 2", "save all", "show the second one", result=[result()])
    assert (first["save"], top["save"], every["save"], show["show"]) == ([101], [101, 102], [101, 102, 103], 102)


def test_two_rankings_are_not_mixed(tmp_path):
    both = [result("AC"), result("DC")]
    _, ask, dc, together = talk(tmp_path, SEARCH, "why is the first one good?", "why is the first DC one good?", "what do they cost together?", result=both)
    assert "AC or DC" in ask["text"] and "DC site 1" in dc["text"]
    assert "AC: all 3" in together["text"] and "DC: all 3" in together["text"]


@pytest.mark.parametrize("text", ["top 2 in Aalen", "now 20 km", "budget 2 million"])
def test_a_new_search_is_not_a_question_about_the_result(tmp_path, text):
    _, answer = talk(tmp_path, SEARCH, text, result=[result()])
    assert answer["type"] == "search"


def test_texts_follow_new_data(tmp_path):
    """After a data update the explanation stays the same and only the numbers change."""
    answer, = talk(tmp_path, "what is DC?", kw=(22, 300))
    assert "300 kW" in answer["text"] and "22 kW" in answer["text"] and "150" not in answer["text"]
    new = result(used=310_000, sites=[site(1, 620_000, 2, 6), site(2, 155_000, 4, 3)])
    _, why, together = talk(tmp_path, SEARCH, "why is the first one so good?", "how much do they cost together?", result=[new])
    assert "€4 per euro" in why["text"] and "€620,000" in why["text"] and "average of the 2" in why["text"]
    assert "€310,000" in together["text"] and "€775,000" in together["text"]


@pytest.mark.parametrize("text, part", [("is it worth it?", "estimates yes"), ("which site has the most people around?", "3,000 within 1 km"),
                                        ("what's the difference between the first two?", "Site 1 is ranked higher"), ("what happens if I only build 2", "first 2 sites"),
                                        ("what is the average profit?", "€180,833"), ("what is my profit after 10 years?", "€542,500"),
                                        ("remove the second one", "My sites"), ("why not Lahr?", "what about Lahr"), ("how much electricity do they sell?", "300 kWh")])
def test_more_questions_about_the_result(tmp_path, text, part):
    _, answer = talk(tmp_path, SEARCH, text, result=[result()])
    assert answer["type"] == "result" and part in answer["text"], answer


def test_better_than_compares_two_towns(tmp_path):
    _, answer = talk(tmp_path, SEARCH, "is Aalen better than Stuttgart?", result=[result()])
    assert (answer["type"], answer["settings"]["place"], answer["other"]) == ("compare", "Aalen", "Stuttgart")


def test_question_about_the_towns_is_not_a_search(tmp_path):
    _, answer = talk(tmp_path, SEARCH, "is Stuttgart bigger than Aalen?", result=[result()])
    assert answer["type"] == "other"


def test_no_data_numbers_in_the_fixed_texts():
    """The texts must stay true after a data update, so power, costs and shares come from the data files."""
    text = (ROOT / "app/js/answers.js").read_text(encoding="utf-8") + (ROOT / "app/js/results.js").read_text(encoding="utf-8")
    assert not re.findall(r"\d+\s?kW\b|€\s?\d|\d\s?%|a third of", text)
