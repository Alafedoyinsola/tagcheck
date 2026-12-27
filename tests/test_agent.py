"""Offline tests for the voice agent check: no key, no credits.

    python tests/test_agent.py        (or: python -m pytest tests)
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))

import agent as A  # noqa: E402


def rules(text):
    return [f["rule"] for f in A.check_line(text)]


def test_marks_a_voice_may_read_out_are_flagged():
    for text, want in [
        ("(laughs) That is a good one!", ["stage_direction"]),
        ("(smiling warmly) Hello.", ["direction"]),
        ("*chuckles* Sure.", ["direction"]),
        ("(in a cheerful tone) Hello.", ["direction"]),
        ("Your total is **800 rupees**.", ["markdown"]),
        ("- Chocolate cake\n- Mango cake", ["markdown", "markdown"]),
        ("Ready on 30/12.", ["slash_date"]),
        ("See www.example.com for more.", ["link"]),
        ("Thank you! 🎂", ["emoji"]),
        ("[YAWN] Long day.", ["unknown_tag"]),
        ("<excited>Wonderful!", ["unknown_tag"]),
    ]:
        got = rules(text)
        assert got == want or (text.startswith("(laughs)") and got in (["stage_direction"], ["direction"])), (text, got)


def test_ordinary_lines_pass():
    for text in ["One chocolate cake (one kilo), ready on 30 December.", "Sponge (soft and light) or fruit?",
                 "Coffee (cold) is 90 rupees.", "Is it 5 * 3 or 5 * 4?", "Two-tier cakes take 2-3 days.",
                 "We close at 9 - see you soon.", "The total is ₹1,200.", "[LAUGH] Good one!", "चॉकलेट केक (एक किलो) तैयार है।",
                 "Yes. We open at nine. Come any time. Thank you for calling."]:
        assert rules(text) == [], (text, rules(text))


def test_only_the_agents_lines_are_checked():
    calls = json.loads((ROOT / "tests/agent/sample_calls.json").read_text(encoding="utf-8"))
    res = A.check_calls(calls)
    assert (res["calls"], res["calls_flagged"], res["lines"], res["lines_flagged"]) == (2, 1, 4, 3)
    assert all("30/12, please" not in r["text"] for r in res["rows"])


def test_the_greeting_must_be_yours():
    say = lambda *lines: dict(name="c", take=1, transcript=[dict(role="agent", content=x) for x in lines])
    calls = [say("Hello! This is Meera's Bakes.", "Bye."), say("Hi, I am an old greeting.", "Hello, this is Meera's Bakes.")]
    assert A.check_calls(calls)["lines_flagged"] == 0
    res = A.check_calls(calls, "Hello, this is Meera's Bakes.")
    assert (res["lines_flagged"], res["by_rule"], res["rows"][0]["turn"]) == (1, {"greeting": 1}, 1)


def test_published_calls_give_the_published_numbers():
    groups = json.loads((ROOT / "docs/agent_calls.json").read_text(encoding="utf-8"))
    wanted = "Hello, this is Meera's Bakes. How can I help you today?"
    for calls in groups.values():
        assert (len(calls), A.check_calls(calls)["lines"], A.check_calls(calls)["lines_flagged"]) == (8, 49, 0)
        assert A.check_calls(calls, wanted)["by_rule"] == {"greeting": 8}


def test_an_unknown_speaker_name_stops_the_check():
    try:
        A.check_calls([dict(name="x", take=1, transcript=[dict(role="narrator", content="(laughs)")])])
    except SystemExit as e:
        assert "narrator" in str(e)
    else:
        raise AssertionError("a call nobody could read counted as clean")


def test_heard_aloud():
    f = A.check_line("*chuckles* Ready on 30/12.")
    assert [A.heard_aloud(x, "Chuckles. Ready on thirty by twelve.") for x in f] == [True, True]
    assert [A.heard_aloud(x, "Ready on 30th December.") for x in f] == [False, False]
    assert A.heard_aloud(A.check_line("Bye 🎂")[0], "Bye") is None


class FakeClient:
    app = "app"

    def __init__(self):
        self.started = 0

    def suite(self, cases):
        return "s1"

    def start(self, suite, version, takes):
        self.started += 1
        return "r1"

    def wait(self, suite, run):
        return {"status": "completed", "test_cases": []}

    def results(self, suite, run, summary):
        return [dict(name="c", take=1, transcript=[dict(role="agent", content="Hi")], judged=[])]


def test_a_rerun_never_pays_twice():
    with tempfile.TemporaryDirectory() as d:
        c = FakeClient()
        c.wait, wait = lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()), c.wait
        try:
            A.run_version(c, [], 1, 2, Path(d))
        except KeyboardInterrupt:
            pass
        c.wait = wait
        first = A.run_version(c, [], 1, 2, Path(d))
        assert A.run_version(c, [], 1, 2, Path(d)) == first and c.started == 1


def test_cases_fit_the_api():
    for c in json.loads(A.CASES.read_text(encoding="utf-8")):
        assert set(c) <= {"name", "category", "user_scenario", "expected_behaviors", "variable_overrides", "max_turns"}
        assert c["name"] and c["category"] and c["user_scenario"] and 1 <= c["max_turns"] <= 200


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok    {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {name}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
