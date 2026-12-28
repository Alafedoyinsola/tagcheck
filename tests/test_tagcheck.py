"""Offline tests: no API key, no credits.

    python tests/test_tagcheck.py        (or: python -m pytest tests)
"""
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))

import cases  # noqa: E402
import direct as D  # noqa: E402
import findings  # noqa: E402
import fix as F  # noqa: E402
import home  # noqa: E402
import lint  # noqa: E402
import read_doc as RD  # noqa: E402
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


def _voice(loud=-20.0, voiced=0.7, secs=2.0, pitch=200.0, move=30.0):
    return dict(loudness_db=loud, voiced_ratio=voiced, speech_s=secs, pitch_hz=pitch, pitch_spread_hz=move)


def test_emotion_check_ignores_normal_variation():
    import noise as N
    plain = [_voice(-20.3), _voice(-19.7, pitch=205), _voice(-20.1, pitch=196), _voice(-19.9, secs=2.1)]
    for emo in ("whisper", "shout", "angry", "happy", "sad", "fear"):
        assert not N.check(emo, _voice(), plain)["met"], emo
    assert N.check("whisper", _voice(-28, 0.3), plain)["met"]
    assert N.check("shout", _voice(-15, pitch=260), plain)["met"]
    assert not N.check("shout", _voice(-28, 0.3), plain)["met"]  # a big change the wrong way
    assert N.check("whisper", _voice(-28), plain[:1]) is None  # one untagged take says nothing about variation


def test_more_tries_need_a_stronger_take():
    import noise as N
    for emo, cuts in N.load()["cutoffs"].items():
        assert cuts == sorted(cuts) and len(cuts) == N.MAX_TRIES and cuts[-1] > cuts[0], emo


def test_noise_cutoffs_rarely_pass_untagged_takes():
    import noise as N
    import random
    rng = random.Random(3)
    groups = [[_voice(-20 + rng.gauss(0, .5), .7 + rng.gauss(0, .03), 2 * math.exp(rng.gauss(0, .08)), 200 * math.exp(rng.gauss(0, .06)),
                      30 * math.exp(rng.gauss(0, .25))) for _ in range(5)] for _ in range(60)]
    out = N.measure(groups)
    for emo in out["cutoffs"]:
        s = N.plain_strengths(emo, groups, out["sd"])
        assert sum(x > out["cutoffs"][emo][0] for x in s) / len(s) <= 0.05, emo


def test_director_survives_blank_labels():
    """Sarvam 105B once left every line blank, twice. The directions vanished and the script still passed."""
    import direct as D
    script = "MAYA: (whispering) Don't turn on the light\nRAVI: *laughs* It's your cake!\nMAYA: (eyes wet) Make a wish"

    class Blank:
        def chat(self, messages, schema, **kw):
            return json.dumps({"lines": [{"n": i, "cue": "", "emotion": "none", "sound": "none"} for i in (1, 2, 3)]})
    out = D.direct(Blank(), script)
    assert out["requests"][0] == "<whisper> Don't turn on the light", out["requests"]
    assert any("[LAUGH]" in r and "cake" in r for r in out["requests"])
    assert out["no_tag"] == ["(eyes wet)"]
    assert not any("light" in r and "cake" in r for r in out["requests"])


def test_dictated_script_is_cleaned_and_checked():
    import dictate as DI
    assert DI.to_script('(Whispering), "The cake is in the kitchen."\n\n(Now, shouting), \u201cHappy birthday!\u201d') == \
        "(Whispering) The cake is in the kitchen.\n(Now, shouting) Happy birthday!"
    # Seen in testing: a direction nobody said, built from a word in the line.
    said = "Please stop shouting at the dog. He was only whispering to his friends."
    script, invented = DI.drop_invented("Please stop shouting at the dog.\n(whispering) He was only whispering to his friends.", said)
    assert invented == ["(whispering)"] and T.normalize(script) == T.normalize(said)
    script, invented = DI.drop_invented("(whispering) He was whispering.", "Whispering. He was whispering.")
    assert not invented and script.startswith("(whispering)")
    assert DI.differences("um we leave monday", "we leave on monday") == (["on"], ["um"])


def test_spoken_words_in_brackets_are_pointed_out():
    import dictate as DI
    # Seen in testing, here on made-up lines: Dictate put part of a line in brackets.
    for bad in ("(I'm late) The bus broke down.", "(Welcome) Come in.", "(Ho ho ho) You found me.", "(We are so happy) Thank you.", "(\u0926\u093e\u0930 \u0915\u094b\u0923\u0940?)"):
        assert len(DI.doubtful(bad)) == 1, bad
    for good in ("(Now shouting) Run!", "(Now nervous?) Who is there?", "(Then she laughs) You came.", "(In an angry voice) Who did this?", "(cheerfully) Good morning.",
                 "(\u0905\u092c \u0927\u0940\u0930\u0947 \u0938\u0947) \u0906\u0913\u0964", "No brackets here."):
        assert DI.doubtful(good) == [], good
    out = dict(script="(I'm late) The bus broke down.", heard="I'm late, the bus broke down.", degraded=None, invented=[], left_out=[], added=[])
    assert any("CHECK (I'm late)" in row for row in DI.describe(out))


def test_panel_takes_the_majority_and_shows_the_split():
    import panel as PN

    class Three:
        def chat(self, messages, schema, temperature=0, model=None):
            if model == "glm5.3-flash":
                raise RuntimeError("down")
            soft = "none" if model == "sarvam-105b" else "whisper"
            return json.dumps({"lines": [dict(n=1, cue="soft voice", emotion=soft, sound="none"), dict(n=2, cue="", emotion="happy", sound="none")]})
    script = "(in a tiny voice) Someone is coming. (beaming) Good evening."
    votes = PN.vote([[dict(cue="c", emotion=e, sound="none")] for e in ("none", "whisper", "whisper")])
    assert votes[0]["emotion"] == "whisper" and votes[0]["votes"] == ["none", "whisper", "whisper"]
    out = PN.direct(Three(), script)  # one model down: the two left disagree, so 105B's label stays and the line is listed
    assert out["requests"] == ["Someone is coming.", "<happy> Good evening."], out["requests"]
    assert [s["line"] for s in out["split"]] == ["Someone is coming."] and any("down" in p[0] for p in out["rejected"])


def test_dub_is_cut_where_the_takes_were_and_whispers_need_breath():
    import dub as DB
    import numpy as np
    import soundfile as sf
    import io

    def tone(hz, secs):
        b = io.BytesIO()
        sf.write(b, (0.3 * np.sin(2 * np.pi * hz * np.arange(int(16000 * secs)) / 16000)).astype("float32"), 16000, format="WAV")
        return b.getvalue()
    wav, marks = DB.reel([tone(200, 1.0), tone(300, 0.5), tone(400, 0.8)])
    pieces = DB.cut(wav, marks)
    assert [round(DB.audio.features(p)["pitch_hz"], -1) for p in pieces] == [200, 300, 400]
    assert DB.split_tag("<whisper> Hi.") == ("whisper", "Hi.") and DB.dub_code("od-IN") == "or-IN"

    def c(met, voiced):
        return dict(met=met, cutoff=1.92, plain_takes=3, deltas=dict(voiced_ratio=voiced))
    assert DB.outcome("whisper", c(True, -0.3), c(True, -0.2)) == "kept"
    assert DB.outcome("whisper", c(True, -0.3), c(True, -0.02)) == "quieter, but no longer breathy"
    assert DB.outcome("shout", c(True, 0), c(True, 0)) == "kept"
    assert DB.outcome("shout", c(True, 0), c(False, 0)) == "lost in the dub"
    assert DB.outcome("shout", c(False, 0), c(True, 0)) == "no effect before the dub"


def test_dictate_reads_a_recording():
    import dictate as DI

    class Fake:
        def dictate(self, name, data, lang, rules, names):
            assert name == "sarvam.py" and lang is None and names == ["Meera"]
            return dict(text="(\u0905\u092c \u0927\u0940\u0930\u0947 \u0938\u0947) Meera, \u0906\u0913\u0964", transcript="\u0905\u092c \u0927\u0940\u0930\u0947 \u0938\u0947 Mira \u0906\u0913",
                        language_code="hi-IN", degraded=None, usage=dict(audio_duration_s=3.0))
    out = DI.listen(Fake(), ROOT / "harness/sarvam.py", names=["Meera"])
    assert out["missing_names"] == []
    assert out["lang"] == "hi" and out["added"] == [] and out["left_out"] == ["mira"] and out["script"].startswith("(")


def test_a_misheard_name_is_pointed_out():
    import dictate as DI

    class Fake:
        def dictate(self, name, data, lang, rules, names):
            return dict(text="(Softly) Good night, me now.", transcript="Softly. Good night, me now.", language_code="en-IN", degraded=None,
                        usage=dict(audio_duration_s=3.0))
    out = DI.listen(Fake(), ROOT / "harness/sarvam.py", names=["Meenu"])
    assert out["missing_names"] == ["Meenu"] and any("CHECK the name Meenu" in row for row in DI.describe(out))


def test_direction_without_brackets_is_flagged():
    import try_script as S
    assert S.bare_direction("laughs it's your birthday cake!") == "laughs"
    assert S.bare_direction("<sad> Sighs. I miss her.") == "Sighs"
    for fine in ("Laughs and tears, all night.", "Cries of joy filled the room.", "She laughs at everything.", "[LAUGH] It's your cake!", "Laughs"):
        assert S.bare_direction(fine) is None, fine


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


LONE_SOUNDS = [
    ("<happy> We won! [chuckle]", ["<happy> We won! [LAUGH]"]),
    ("<sad> I waited. [sigh] [cry].", ["<sad> I waited. [SIGH] [CRY]"]),
    ("<happy> We won! [LAUGH] <whisper> Don't tell anyone.", ["<happy> We won! [LAUGH]", "<whisper> Don't tell anyone."]),
    ("<happy> We won! [LAUGH] They lost.", ["<happy> We won!", "<happy> [LAUGH] They lost."]),
    ("We won! [chuckle]", ["We won! [LAUGH]"]),
    ("<happy> [LAUGH]", ["<happy> [LAUGH]"]),  # no sentence to join
]


def test_lone_sound_joins_the_sentence_before_it():
    for text, want in LONE_SOUNDS:
        out = F.fix(text)
        assert out["requests"] == want, (text, out["requests"])
        assert out["remaining"] == [], (text, out["remaining"])


def test_fixer_mappings():
    reqs = F.fix("<excited>Yes! (whispering) Quiet. [GIGGLE] ok. On 25/12/2026.")["requests"]
    assert reqs == ["<happy> Yes!", "<whisper> Quiet.", "<whisper> [LAUGH] ok.", "<whisper> On 25 December 2026."]
    assert F.fix("Due 13/13.")["remaining"][0]["rule"] == "slash_date"  # not a date: left, still warned
    assert F.fix("மார்ச் 3/11 அன்று")["remaining"][0]["rule"] == "slash_date"  # no Tamil months: left


def test_every_split_whisper_matches_the_sweep_format():
    # The fixer's output for a whisper paragraph is what passed 41 of 42 times: one sentence, one tag.
    for r in F.fix("<whisper> " + cases.EMOTION_LINES["en"]["whisper"])["requests"]:
        assert r.startswith("<whisper> ") and lint.sentences(r) == 1


# --- findings report (uses the published results in docs/) -----------------

def test_findings_are_built_from_results():
    res = json.loads((ROOT / "docs/results.json").read_text(encoding="utf-8"))
    iss, works = findings.issues(res)
    assert iss and iss[0]["sev"] == "High"
    for i in iss:
        for e in i["evidence"]:
            assert e and e["sent"] and e["heard"] is not None, i["title"]
            assert e["clip"].startswith("audio/") and (ROOT / "docs" / e["clip"]).exists(), e["clip"]
    assert works


def test_findings_markdown_stays_clean(tmp=ROOT / "runs" / "_test_findings.md"):
    res = json.loads((ROOT / "docs/results.json").read_text(encoding="utf-8"))
    tmp.parent.mkdir(exist_ok=True)
    findings.write_md(res, tmp)
    text = tmp.read_text(encoding="utf-8")
    tmp.unlink()
    assert "Sarvam's latest TTS model" in text
    env = ROOT / ".env"
    model = next((ln.split("=", 1)[1].strip() for ln in env.read_text(encoding="utf-8").splitlines()
                  if ln.startswith("TTS_MODEL=")), "") if env.exists() else ""
    for banned in filter(None, (model.lower(), "@gmail")):
        assert banned not in text.lower(), "private name in FINDINGS.md"


def test_home_page_numbers_match_the_results():
    rows = home.products(409, 0, 93)
    assert len(rows) == 11
    said = {n: r for n, _, r, _ in rows}
    d = json.loads((ROOT / "docs/direct_eval.json").read_text(encoding="utf-8"))["summary"]["held_out"]
    assert said["Voice Agents"].startswith("16 of 16 ") and said["Cowork"].startswith("9 of 12 scripts ready, 5 ")
    assert said["Sarvam 105B"].startswith(f"{d['cues_hit']} of {d['cues']} ")
    pages = {"": (ROOT / "docs/index.html").read_text(encoding="utf-8"), "demo.html": (ROOT / "docs/demo.html").read_text(encoding="utf-8")}
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    slugs = {h[4:].strip().lower().replace(" ", "-") for h in readme.splitlines() if h.startswith("### ")}
    assert home.products_html(rows) in pages[""], "docs/index.html has old product cards"
    for _, _, _, link in rows:
        page, anchor = link.split("#")
        if page == home.README:
            assert anchor in slugs, link
            continue
        assert f"id={anchor}" in pages[page], link
    assert home.mark("We won, Whispering, <b>") == "We won, <mark>Whispering</mark>, &lt;b&gt;"


# --- Sarvam 105B as director (scripted answers, no API) --------------------

SCENE = "MAYA: (leaning in) Don't look now. RAVI: *giggles* She heard us on 3/11!"


class Scripted:
    """Stands in for the API: gives back prepared answers in order."""
    def __init__(self, *answers):
        self.answers = list(answers)

    def chat(self, messages, schema, temperature=0, model=None):
        a = self.answers.pop(0)
        return a if isinstance(a, str) else json.dumps(
            {"lines": [dict(n=i, cue="c", emotion=e, sound=s) for i, (e, s) in enumerate(a, 1)]})


def test_director_uses_labels_and_keeps_every_word():
    out = D.direct(Scripted([("whisper", "none"), ("happy", "LAUGH")]), SCENE)
    assert out["source"] == "sarvam-105b" and not out["rejected"]
    assert out["requests"] == ["<whisper> Don't look now.", "<happy> [LAUGH] She heard us on 3 November!"]
    assert out["removed"] == ["MAYA:", "(leaning in)", "RAVI:", "*giggles*"]


def test_director_never_loses_a_word():
    for c in json.loads((ROOT / "tests/direct_scripts.json").read_text(encoding="utf-8")):
        units, trailing = D.cut(c["script"])
        whole = " ".join(" ".join(u["cues"] + [u["text"]]) for u in units) + " " + " ".join(trailing)
        assert T.normalize(whole) == T.normalize(c["script"]), c["id"]


def test_director_rejects_bad_answers_and_falls_back():
    skipped = [("whisper", "none")]
    out = D.direct(Scripted(skipped, "not json", [("excited", "none"), ("happy", "none")]), SCENE)
    assert out["source"] == "rules" and len(out["rejected"]) == 3
    assert out["requests"] == F.fix(SCENE)["requests"]


def test_director_second_look_only_fills_gaps():
    out = D.direct(Scripted([("whisper", "none"), ("none", "none")], [("none", "none"), ("happy", "LAUGH")]), SCENE)
    assert [r.split()[0] for r in out["requests"]] == ["<whisper>", "<happy>"]


def test_director_keeps_author_tags_and_asides():
    out = D.direct(Scripted([("happy", "none"), ("none", "none")]), "<sad> Meet me (by the lake) at noon. [SIGH] Goodbye.")
    assert out["requests"] == ["<sad> Meet me (by the lake) at noon.", "<sad> [SIGH] Goodbye."]
    assert out["removed"] == []


def test_direction_holds_for_its_line():
    out = D.direct(Scripted([("whisper", "none"), ("none", "none"), ("none", "none")]),
                   "(hushed) It's me. I can't talk.\nThe shop is open.")
    assert out["requests"] == ["<whisper> It's me.", "<whisper> I can't talk.", "The shop is open."]


# --- reading a page (saved Document AI answers, no API) --------------------

def test_pages_read_back_exactly():
    want = json.loads((ROOT / "tests/pages/expected.json").read_text(encoding="utf-8"))
    for row in json.loads((ROOT / "docs/read_eval.json").read_text(encoding="utf-8")):
        script, _ = RD.to_script(row["blocks"])
        if row["page"] == "handwritten.jpg":  # real handwriting: every spoken word right, one name misread
            assert script.replace("MATA", "MAYA") == want[row["page"]]["script"]
        else:
            assert script == want[row["page"]]["script"], row["page"]


def test_page_furniture_is_left_out_and_listed():
    script, left = RD.to_script([
        {"layout_tag": "header", "text": "DRAFT 2"}, {"layout_tag": "paragraph", "text": "- 4 -"},
        {"layout_tag": "paragraph", "text": "**MAYA:** \\*sighs\\* I waited\nall day."},
        {"layout_tag": "table", "text": "<table><tr><th>Speaker</th><th>Line</th></tr><tr><td>Ravi</td><td>Sorry.</td></tr></table>"}])
    assert script == "MAYA: *sighs* I waited all day.\nRavi: Sorry." and left == ["DRAFT 2", "- 4 -"]


def test_indian_speaker_names_are_not_spoken():
    out = D.direct(Scripted([("sad", "none")]), "मीरा: (रोते हुए) मुझे माफ़ कर दो।")
    assert out["requests"] == ["<sad> मुझे माफ़ कर दो।"] and out["removed"][0] == "मीरा:"


def test_directions_heard_as_words_are_caught():
    assert D.spoken_directions(SCENE, "Maya, leaning in, don't look now.") == ["MAYA:", "(leaning in)"]
    assert D.spoken_directions("<whisper> Don't look now.", "Don't look now.") == []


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
    texts = MESSY + PARITY + [t for t, _ in LONE_SOUNDS]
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
