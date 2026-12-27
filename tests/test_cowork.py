"""Offline tests for the Cowork skill and its checker. Run: python tests/test_cowork.py"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))

import cowork as C  # noqa: E402
import lint as L  # noqa: E402

BRIEFS = [dict(id="secret", brief="x", cues=["<whisper>", "[LAUGH]"]), dict(id="plain", brief="y", cues=[])]
GOOD = "SCRIPT secret\n```\n<whisper> Hide the cake.\n[LAUGH] She has no idea.\n```\n**SCRIPT: plain**\n```text\nSee you on 3 January.\n```\n"


def test_the_saved_skill_matches_the_checker():
    assert C.SKILL.read_text(encoding="utf-8") == C.skill_text()
    for tag in [f"<{e}>" for e in L.EMOTIONS] + [f"[{s}]" for s in L.SOUNDS]:
        assert tag in C.skill_text(), tag


def test_good_scripts_are_ready():
    res = C.check(GOOD, BRIEFS)
    assert (res["ready"], res["lines"], res["lines_flagged"]) == (2, 3, 0), res


def test_problems_and_missing_cues_are_found():
    res = C.check(GOOD.replace("<whisper>", "(whispering)").replace("3 January", "3/1"), BRIEFS)
    assert (res["ready"], res["lines_flagged"], res["rows"][0]["missing"]) == (0, 2, ["<whisper>"]), res


def test_a_missing_script_is_not_ready():
    res = C.check(GOOD.split("**SCRIPT")[0], BRIEFS)
    assert res["ready"] == 1 and "no script found" in "\n".join(C.describe("x", res))


def test_a_reply_that_cannot_be_read_stops_the_check():
    for bad in (GOOD.replace("plain", "other"), GOOD + GOOD, GOOD.rstrip().removesuffix("```")):
        try:
            C.check(bad, BRIEFS)
        except SystemExit:
            continue
        raise AssertionError("an unreadable reply was scored")


def test_the_task_does_not_give_the_rules_away():
    briefs = json.loads(C.BRIEFS.read_text(encoding="utf-8"))
    task = C.task_text(briefs)
    assert not re.search(r"SSML|bracket|3/11|fade|aloud", task)
    assert all(f"\n{b['id']}: " in task for b in briefs) and len({b["id"] for b in briefs}) == len(briefs)


def test_the_published_numbers_match_the_saved_replies():
    briefs = json.loads(C.BRIEFS.read_text(encoding="utf-8"))
    for kind, want in (("without", (5, 12, 58)), ("with", (9, 3, 48))):
        res = [C.check(p.read_text(encoding="utf-8"), briefs) for p in (ROOT / "cowork" / "replies").glob(f"?-{kind}-skill.md")]
        assert len(res) == 2
        assert tuple(sum(r[k] for r in res) for k in ("ready", "lines_flagged", "lines")) == want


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
