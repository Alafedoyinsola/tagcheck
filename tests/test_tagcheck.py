"""Offline tests: no API key, no credits.

    python tests/test_tagcheck.py        (or: python -m pytest tests)
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))

import cases  # noqa: E402
import fix as F  # noqa: E402
import lint  # noqa: E402
import textscore as T  # noqa: E402


def rules(text):
    return sorted(f["rule"] for f in lint.lint(text))


# --- scoring -------------------------------------------------------------

def test_hindi_words_stay_whole():
    # Day 1 bug: \w split Devanagari words at vowel signs.
    assert T.normalize("आवाज़ मत करना।") == ["आवाज़", "मत", "करना"]


def test_apostrophes_do_not_split_words():
    assert T.normalize("It's fine, Don\u2019t worry") == ["its", "fine", "dont", "worry"]


def test_cer_and_wer():
    assert T.cer("Hello there.", "hello there") == 0
    assert T.wer("one two three", "one two four") == round(1 / 3, 3)


def test_tag_leak_found_and_not_found():
    assert T.leaked_tags("<happy> We won!", "We won!", "happy we won") == ["happy"]
    assert T.leaked_tags("<happy> I am happy!", "I am happy!", "i am happy") == []
    assert T.leaked_tags("<whisper> Shh.", "Shh.", "व्हिस्पर श") == ["whisper"]


def test_strip_tags():
    assert T.strip_tags("<whisper> Shh. [SIGH] (softly) Go.") == "Shh. Go."


# --- checker -------------------------------------------------------------

def test_clean_lines_pass():
    assert rules("<happy> We won the match!") == []
    assert rules("Oh, you really did that? [LAUGH] That's amazing.") == []
    assert rules("<whisper> Don't make a sound. <whisper> The guard is outside.") == []


def test_each_rule_fires():
    assert rules("<excited>Yes!") == ["unknown_tag"]
    assert rules("So funny [LAUGH][/LAUGH] really.") == ["closed_sound"]
    assert rules("<speak>Hold.</speak>") == ["ssml", "ssml"]
    assert rules("(whispering) Hold the line.") == ["stage_direction"]
    assert rules("See you on 3/11.") == ["slash_date"]
    assert rules("<whisper> Shh. Don't wake the baby.") == ["whisper_fade"]
    assert rules("<sad> I waited. You never called.") == ["emotion_fade"]
    assert rules("[laugh] ok") == ["sound_case"]
    assert rules("a" * 501) == ["too_long"]


def test_not_fooled():
    assert rules("Call me (maybe) at 10:30.") == []  # no stage word, no date
    assert rules("Born 16/9/2024.") == ["slash_date"]
    assert rules("Price is 3/4 of 12/2025/1") == ["slash_date"]  # 3/4 flagged; long run is not


def test_hindi_sentences_counted():
    assert rules("<whisper> आवाज़ मत करना। पहरेदार बाहर है।") == ["whisper_fade"]
    assert rules("<whisper> आवाज़ मत करना, पहरेदार बाहर है।") == []


def test_checker_agrees_with_day1_results():
    # Every unsupported-tag line we sent is an error; the lines that worked are not.
    for name, line in cases.BAD_TAG_LINES:
        assert any(f["level"] == "error" for f in lint.lint(line)), name
    for lang, line in cases.WHISPER_LINES.items():
        assert rules("<whisper> " + line) == [], lang
    for lang, lines in cases.SOUND_LINES.items():
        for snd, line in lines.items():
            assert not [f for f in lint.lint(line) if f["level"] == "error"], (lang, snd)
    slash = [l for n, _, l in cases.NUMBER_LINES if n == "date_slash"]
    words = [l for n, _, l in cases.NUMBER_LINES if n == "date_words"]
    assert all(rules(l) == ["slash_date"] for l in slash)
    assert all(rules(l) == [] for l in words)


def test_cli_exit_codes():
    py = sys.executable
    ok = subprocess.run([py, str(ROOT / "harness/lint.py"), "<happy> We won!"], capture_output=True)
    bad = subprocess.run([py, str(ROOT / "harness/lint.py"), "<excited> We won!"], capture_output=True)
    assert ok.returncode == 0 and bad.returncode == 1


# --- fixer -------------------------------------------------------------

MESSY = [
    "<excited>We won the final! (laughing) I can't believe it. See you on 3/11. [chuckle][/LAUGH] <speak>Bye.</speak> [YAWN]",
    "<whisper> Shh. Don't wake the baby. Put the bag down very slowly.",
    "<whisper> आवाज़ मत करना। पहरेदार 3/11 को बाहर है।",
    "(softly) Come here. [sigh] <furious>You lied!</happy> <sad> I waited. You never called.",
    "Plain text with no tags at all. " * 30,
    "<shout> " + "Run now, " * 80 + "go!",
]


def test_fixed_requests_are_clean():
    for text in MESSY:
        out = F.fix(text)
        assert out["requests"], text
        assert out["remaining"] == [], (text, out["remaining"])
        assert all(len(r) <= lint.MAX_CHARS for r in out["requests"])


def test_fixer_keeps_the_words():
    for text in MESSY[:4]:
        out = F.fix(text)
        before = T.normalize(T.strip_tags(text))
        after = T.normalize(T.strip_tags(" ".join(out["requests"])))
        dropped = {"speak", "laughing", "softly", "whisper", "chuckle", "yawn", "sigh"}  # lowercase [sigh] reads as a word to strip_tags
        assert [w for w in before if w not in dropped and not w.isdigit()] == \
               [w for w in after if not w.isdigit() and w not in {"november", "नवंबर"}], text


def test_fixer_mappings():
    reqs = F.fix("<excited>Yes! (whispering) Quiet. [GIGGLE] ok. On 25/12/2026.")["requests"]
    assert reqs == ["<happy> Yes!", "<whisper> Quiet.", "<whisper> [LAUGH] ok.", "<whisper> On 25 December 2026."]
    assert F.fix("Due 13/13.")["remaining"][0]["rule"] == "slash_date"  # not a date: left, still warned
    assert F.fix("மார்ச் 3/11 அன்று")["remaining"][0]["rule"] == "slash_date"  # no Tamil months: left


def test_every_split_whisper_matches_the_sweep_format():
    # The fixer's output for a whisper paragraph is what passed 35 of 42 times: one sentence, one tag.
    for r in F.fix("<whisper> " + cases.EMOTION_LINES["en"]["whisper"])["requests"]:
        assert r.startswith("<whisper> ") and lint.sentences(r) == 1


# --- the browser copy must say the same thing -----------------------------

PARITY = [
    "<happy> We won the match!",
    "<whisper> Shh. Don't wake the baby. Put the bag down slowly.",
    "<excited>Yes!</happy> <speak>hi</speak> [YAWN] [laugh] [LAUGH][/LAUGH] (whispering) on 3/11",
    "<whisper> आवाज़ मत करना। पहरेदार बाहर है।",
    "<sad> I waited. <angry> You lied! Three times!",
    "Call me (maybe) at 10:30, ratio 16/9/2024x, 3/4 cup",
    "x" * 520,
]


def test_browser_checker_matches_python():
    node = shutil.which("node")
    if not node:
        print("  (node not found: browser parity skipped)")
        return
    js = ROOT / "harness/web/lint.js"
    prog = ("const {lint}=require(process.argv[1]);const xs=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(JSON.stringify(xs.map(lint)))")
    got = json.loads(subprocess.run([node, "-e", prog, str(js)], input=json.dumps(PARITY),
                                    capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    for text, js_out in zip(PARITY, got):
        py_out = lint.lint(text)
        key = lambda fs: [(f["rule"], f["level"], f["text"], f["message"], f["evidence"], f["start"]) for f in fs]
        assert key(js_out) == key(py_out), text


def test_browser_fixer_matches_python():
    node = shutil.which("node")
    if not node:
        print("  (node not found: browser parity skipped)")
        return
    js = ROOT / "harness/web/lint.js"
    prog = ("const {fix}=require(process.argv[1]);const xs=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(JSON.stringify(xs.map(fix)))")
    texts = MESSY + PARITY
    got = json.loads(subprocess.run([node, "-e", prog, str(js)], input=json.dumps(texts),
                                    capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    for text, js_out in zip(texts, got):
        py_out = F.fix(text)
        assert js_out["fixed"] == py_out["fixed"], text
        assert js_out["requests"] == py_out["requests"], text
        assert js_out["changes"] == py_out["changes"], text
        assert js_out["advice"] == py_out["advice"], text
        assert [f["rule"] for f in js_out["remaining"]] == [f["rule"] for f in py_out["remaining"]], text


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
