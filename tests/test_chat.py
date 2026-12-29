"""Chat of the recommender page: what it understands, what it asks for and which settings it fills in."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")

ROOT = Path(__file__).resolve().parents[1]
PLACES = ["Stuttgart", "Ulm", "Tübingen", "Reutlingen", "Freiburg im Breisgau", "Aalen", "Weil am Rhein", "Weil der Stadt", "Forst", "Baden-Baden", "Badenweiler"]
KREISE = [{"name": "Tübingen", "type": "Landkreis"}, {"name": "Reutlingen", "type": "Landkreis"}, {"name": "Ulm", "type": "Stadtkreis"},
          {"name": "Ostalbkreis", "type": "Landkreis"}, {"name": "Rems-Murr-Kreis", "type": "Landkreis"}, {"name": "Enzkreis", "type": "Landkreis"}]


def talk(tmp_path, *texts, result=None, kw=(11, 150)):
    case = {"places": PLACES, "kreise": KREISE, "standard": {"AC": 500_000, "DC": 2_000_000}, "minimum": {"AC": 7_000, "DC": 95_000}, "talk": texts, "result": result, "facts": {"kw": dict(zip(("AC", "DC"), kw))},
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


@pytest.mark.parametrize("name", ["Baden-Baden", "baden baden", "BadenBaden", "badan baden"])
def test_hyphenated_town_in_every_spelling(tmp_path, name):
    alone, = talk(tmp_path, name)
    assert (alone["type"], alone["asked"]) == ("ask", "radius")
    _, answered = talk(tmp_path, "I want to build chargers", name)
    assert answered["asked"] == "radius"
    search, = talk(tmp_path, f"DC around {name} within 5 km, 1 million")
    assert search["type"] == "search" and search["settings"]["place"] == "Baden-Baden"


@pytest.mark.parametrize("text", ["badeeen", "abden baden", "abden bande", "find chargers in abden bande"])
def test_badly_misspelled_town_is_offered_not_guessed(tmp_path, text):
    ask, chosen = talk(tmp_path, text, "Baden-Baden")
    assert ask["asked"] == "place" and "Baden-Baden" in ask["options"]
    assert chosen["asked"] == "radius" and "Baden-Baden" in chosen["text"]


def test_yes_accepts_a_single_suggestion(tmp_path):
    ask, yes = talk(tmp_path, "abden bande", "yes")
    assert ask["options"] == ["Baden-Baden"]
    assert yes["asked"] == "radius" and "Baden-Baden" in yes["text"]


@pytest.mark.parametrize("text", ["write a poem", "tell me a joke", "I like pizza in the evening"])
def test_other_topics_get_no_town_suggestion(tmp_path, text):
    answer, = talk(tmp_path, text)
    assert answer["type"] == "other"


@pytest.mark.parametrize("text, kreis", [("ostalbkreis", 3), ("ostalb", 3), ("ostaöbkries", 3), ("ostalbkries", 3), ("landkreis ostalb", 3),
                                         ("rems murr kreis", 4), ("Rems-Murr", 4), ("enzkries", 5)])
def test_landkreis_in_every_spelling(tmp_path, text, kreis):
    alone, = talk(tmp_path, text)
    assert alone["asked"] == "charger"
    search, = talk(tmp_path, f"DC in {text}, 1 million")
    assert search["type"] == "search" and search["settings"]["kreise"] == [kreis]


def test_misspelled_landkreis_is_offered(tmp_path):
    ask, yes = talk(tmp_path, "can u find ostbal", "yes")
    assert ask["options"] == ["Ostalbkreis"] and yes["asked"] == "charger"
    _, ask, search = talk(tmp_path, "DC 5 km around Ulm, 800k", "can u find ostbal", "yes")  # also after a finished search
    assert ask["options"] == ["Ostalbkreis"]
    assert search["type"] == "search" and search["settings"]["kreise"] == [3]


def test_umkreis_is_a_radius_and_not_a_stadtkreis(tmp_path):
    search, = talk(tmp_path, "DC 10 km Umkreis Ulm, 1 million")
    assert (search["settings"]["place"], search["settings"]["radius"], search["settings"]["kreise"]) == ("Ulm", 10, [])


@pytest.mark.parametrize("word", ["bnoth", "booth", "both", "beide", "moth", "both pelase"])
def test_charger_type_with_a_typing_mistake(tmp_path, word):
    *_, answer = talk(tmp_path, "5 km around Ulm", word)
    assert answer["asked"] == "budget" and "AC and DC" in answer["text"]


def test_budget_below_the_smallest_site_is_explained(tmp_path):
    *_, small, both, only = talk(tmp_path, "5 km around Ulm", "both", "2k", "no i want 5k for the ac 10k for dc", "20k for AC and 300k for DC")
    assert small["asked"] == "budget" and "€2,000 is not enough" in small["text"] and "€7,000" in small["text"]
    assert both["asked"] == "budget" and "€5,000 is not enough" in both["text"] and "€10,000 is not enough" in both["text"]
    assert only["type"] == "search" and only["settings"]["budget"] == {"AC": 20_000, "DC": 300_000}


def test_one_budget_too_small_offers_only_the_other_type(tmp_path):
    ask, search = talk(tmp_path, "5 km around Ulm, 50k for AC and 10k for DC", "Only AC")
    assert ask["asked"] == "budget" and "Only AC" in ask["options"]
    assert search["type"] == "search" and search["settings"]["charger"] == "ac" and search["settings"]["budget"]["AC"] == 50_000


@pytest.mark.parametrize("text", ["yes", "yes pelase", "yess please", "ja bite", "ok do it", "yes use that", "standart budged pelase", "use teh standard"])
def test_standard_budget_is_accepted_in_any_spelling(tmp_path, text):
    *_, answer = talk(tmp_path, "5 km around Ulm", "both", text)
    assert answer["type"] == "search" and answer["settings"]["budget"] == {"AC": 500_000, "DC": 2_000_000}


@pytest.mark.parametrize("text", ["no", "yes but cheaper", "what is DC?", "yesterday"])
def test_other_answers_are_not_a_yes(tmp_path, text):
    *_, answer = talk(tmp_path, "5 km around Ulm", "both", text)
    assert answer["asked"] == "budget"


@pytest.mark.parametrize("text", ["increase the radius", "increse teh raduis", "a bigger area please", "größerer umkreis"])
def test_larger_radius_without_a_number_is_asked(tmp_path, text):
    _, ask, search = talk(tmp_path, "AC 2 km around Ulm, 15k", text, "10")
    assert ask["asked"] == "radius" and "2 km now" in ask["text"] and ask["options"] == ["5 km", "10 km", "20 km"]
    assert search["type"] == "search" and search["settings"]["radius"] == 10 and search["settings"]["budget"]["AC"] == 15_000


def test_radius_changes_with_a_value(tmp_path):
    _, to, double = talk(tmp_path, "AC 2 km around Ulm, 15k", "increase the radius to 10", "double the radius")
    assert to["settings"]["radius"] == 10 and to["settings"]["count"] is None
    assert double["settings"]["radius"] == 20


def test_more_budget_without_a_number_is_asked(tmp_path):
    _, ask, search = talk(tmp_path, "AC 2 km around Ulm, 15k", "increase the budget", "50k")
    assert ask["asked"] == "budget" and "€15,000 now" in ask["text"]
    assert search["type"] == "search" and search["settings"]["budget"]["AC"] == 50_000


def test_same_result_is_never_repeated_without_a_word(tmp_path):
    _, answer = talk(tmp_path, "AC 2 km around Ulm, 15k", "find me good places")
    assert answer["type"] == "answer" and "stays the same" in answer["text"]


@pytest.mark.parametrize("text, ac, dc", [("400k for the fast ones and 100k for the slow ones", 100_000, 400_000), ("ac for 200k and dc for 3 million", 200_000, 3_000_000),
                                          ("100k ac and 900k dc", 100_000, 900_000), ("DC 1,5 Mio, AC 300k", 300_000, 1_500_000), ("fast 400k and slow 100k", 100_000, 400_000)])
def test_two_budgets_are_never_swapped(tmp_path, text, ac, dc):
    answer, = talk(tmp_path, f"{text}, 5 km around Ulm")
    assert answer["type"] == "search" and answer["settings"]["budget"] == {"AC": ac, "DC": dc}


def test_a_town_after_the_budget_is_not_a_unit(tmp_path):
    answer, = talk(tmp_path, "AC 5 km, 500000, mühlacker oder Ulm")  # "m" of the town is not "million"
    assert answer["settings"]["budget"]["AC"] == 500_000


def test_split_in_own_words(tmp_path):
    *_, answer = talk(tmp_path, "both 5 km around Ulm, 1 million", "300k for AC")
    assert answer["type"] == "search" and answer["settings"]["budget"] == {"AC": 300_000, "DC": 700_000}


def test_text_copied_from_a_site_is_not_a_new_budget(tmp_path):
    copied = ("can u please epxlain the earining of the {} site #1 Open-air car park in Ulm Expected to earn €1,061 more than it costs over 10 years, "
              "before tax. The €11,000 investment is paid back after about 7.7 years.")
    _, known, unknown = talk(tmp_path, SEARCH, copied.format("DC"), copied.format("AC"), result=[result()])
    assert known["type"] == "result" and "DC site 1" in known["text"] and "paid back" in known["text"]
    assert unknown["type"] == "answer" and "not in the current result" in unknown["text"]


def test_state_name_is_not_a_town(tmp_path):
    for state in ("Baden-Württemberg", "baden wurttemberg", "Baden-Wuerttemberg"):
        ask, = talk(tmp_path, f"DC in {state}, 1 million")
        assert ask["asked"] == "place"
    ask, = talk(tmp_path, "DC in Badenweiler, 1 million")
    assert ask["asked"] == "radius"


@pytest.mark.parametrize("text, town", [("compare Ulm and baden baden", "Baden-Baden"), ("compare baden baden and Ulm", "Baden-Baden"),
                                        ("compare Ulm and Weil am Rhein", "Weil am Rhein")])
def test_second_town_with_two_words(tmp_path, text, town):
    answer, = talk(tmp_path, f"{text}, DC, 5 km, 1 million")
    assert answer["type"] == "compare" and {answer["settings"]["place"], answer["other"]} == {"Ulm", town}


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
    assert answer["type"] == "search" and answer["settings"]["kreise"] == list(range(len(KREISE)))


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
