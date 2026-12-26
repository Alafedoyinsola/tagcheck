"""Copy a run into docs/ for GitHub Pages: the report as index.html, clips as MP3.

    python harness/publish.py day1

Only the report, the scores and the clips are published: no key, and no model id
(results never contain it).
"""
import copy
import io
import json
import shutil
import sys
from pathlib import Path

import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import direct  # noqa: E402
import dub  # noqa: E402
import findings  # noqa: E402
import report  # noqa: E402

ROOT = HERE.parent
NOTE = ("<p class=sub><b>All voices on this page are AI-generated</b> by Sarvam's latest TTS model, "
        "from test lines we wrote (or Sarvam Translate wrote). Code: "
        "<a href='https://github.com/Alafedoyinsola/tagcheck'>github.com/Alafedoyinsola/tagcheck</a>. "
        "<b><a href='demo.html'>See one messy script fixed and re-tested &rarr;</a></b></p>")
DEMOS = [("try-demo-before", "1. As written", "Sent in one request, exactly as typed."),
         ("try-demo-after", "2. Fixed by TagCheck", "Same script after fix.py, default English voice."),
         ("try-demo-after-soft", "3. Fixed, with a soft voice", "Same fixed requests, voice roopa_hi_narration "
          "(best whisperer in the voice sweep).")]


SCENE = [("try-demo-scene-rules", "Rules only", "The directions stay in the text, so the model says them."),
         ("try-demo-scene-direct", "Directed by Sarvam 105B", "Same script, same voice, try_script.py --direct.")]


DUB_EXAMPLES = (0, 10, 4, 33)  # rows of docs/dub_eval.json: a whisper kept, one that lost its breath, a shout, changed words


def _mp3(src, dst):
    if not dst.exists():
        data, sr = sf.read(src, dtype="float32")
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="MP3")
        dst.write_bytes(buf.getvalue())


def scene_html(cards):
    """The script with free-form directions: rules only, then directed by Sarvam 105B."""
    E, runs = report.E, []
    for name, title, intro in SCENE:
        run = ROOT / "runs" / name
        if not (run / "results.json").exists():
            return ""
        runs.append((name, title, intro, run, json.loads((run / "results.json").read_text(encoding="utf-8"))))
    script, directed = runs[0][4]["script"], runs[1][4]["directed"]
    steps, blocks = cards(runs)
    became = "".join(f"<li><s>{E(' '.join(cues))}</s> &rarr; <ins>{E(tag)}</ins></li>" for cues, tag in direct.pairs(directed))
    ev = ROOT / "docs/direct_eval.json"
    proof = ""
    if ev.exists():
        h = json.loads(ev.read_text(encoding="utf-8"))["summary"]["held_out"]
        proof = (f"<p class=notice>Tested on {h['scripts']} scripts written after the prompt was fixed, in 5 languages, {h['runs']} runs: "
                 f"it got {h['cues_hit']} of {h['cues']} cues right ({100 * h['cues_hit'] / h['cues']:.0f}%). "
                 f"The rule fixer alone got {h['rules_hit']} of {h['rules_cues']}. "
                 f"It still misses some hushed directions, so read the result before you use it. <a href='direct_eval.json'>Every answer</a>.</p>")
    return f"""<section class=block id=director><div class=kicker>Sarvam 105B</div><h2>It reads the stage directions, too.</h2>
<p class=intro>Rules can fix (whispering). They cannot read "leaning in, voice dropping". Sarvam 105B can. It only labels numbered lines with an
emotion and a sound; code puts the script together from the author's own words, so the model cannot change or drop a line.</p>
<div class=scriptbox style='white-space:pre-line'>{E(script)}</div><ul class=changes>{became}</ul>
<div class=steps>{''.join(steps)}</div>{proof}{''.join(blocks)}</section>"""


def panel_html():
    """Six models on the same directions, and what a vote of three adds."""
    ev = ROOT / "docs/director_eval.json"
    if not ev.exists():
        return ""
    E, s = report.E, json.loads(ev.read_text(encoding="utf-8"))["summary"]
    p, n = s["panel"]["held_out"], s["scripts"]["held_out"]
    rows = [(m["name"] + (" (in the panel)" if k in s["panel_models"] else ""), m["held_out"], f"{m['held_out']['seconds']} s") for k, m in s["models"].items()]
    rows.append(("Panel: three models vote", p, "as slow as its slowest"))
    trs = "".join(f"<tr><td>{E(name)}</td><td><b>{r['right']} of {r['cues']}</b> ({100 * r['right'] / r['cues']:.0f}%)</td><td>{t}</td></tr>" for name, r, t in rows)
    return f"""<section class=block id=panel><div class=kicker>Token Factory</div><h2>A second opinion on every direction.</h2>
<p class=intro>We gave the same scripts and the same prompt to six models on Sarvam's API. Then three of them vote: Sarvam 105B and the two cheapest
open-weight models that got every tuning script right. Where they disagree, TagCheck shows you the line.</p>
<div class='data card'><div class=tablewrap><table><tr><th>Model</th><th>Directions right</th><th>Typical time per script</th></tr>{trs}</table></div></div>
<p class=notice>Scored on {n} scripts written after the prompt was fixed, {s['takes']['held_out']} takes each. When all three agreed on a line's emotion, they were right
{p['agreed_right']} of {p['agreed']} times. They disagreed on {p['flagged']} lines, and the vote got {p['flagged_right']} of those right. Sarvam 105B usually understood the
direction ("soft voice") but did not always turn it into a whisper; other reasoning settings gave it 17 to 19 of 21. This is a small test with one prompt,
not a ranking of the models. <a href='director_eval.json'>Every answer</a>.</p></section>"""


def spoken_html(cards, out):
    """A script said out loud, written down by Dictate, directed, spoken and checked."""
    run, ev = ROOT / "runs/try-demo-spoken", ROOT / "docs/dictate_eval.json"
    if not (run / "results.json").exists() or not ev.exists():
        return ""
    E, res = report.E, json.loads((run / "results.json").read_text(encoding="utf-8"))
    shutil.copy(ROOT / "tests/spoken/party.mp3", out / "audio/demo/spoken-script.mp3")
    h = json.loads(ev.read_text(encoding="utf-8"))["summary"]["held_out"]
    steps, blocks = cards([("try-demo-spoken", "From a voice memo", "Written down by Dictate, tags by Sarvam 105B.", run, res)])
    became = "".join(f"<li><s>{E(' '.join(cues))}</s> &rarr; <ins>{E(tag)}</ins></li>" for cues, tag in direct.pairs(res["directed"]))
    return f"""<section class=block id=spoken><div class=kicker>Dictate</div><h2>Say your script. Directions and all.</h2>
<p class=intro>Record yourself saying "Whispering. The cake is in the kitchen. Now shouting. Happy birthday!" Dictate writes the script with each direction in
brackets, Sarvam 105B picks the tags, the TTS model performs it, and Saaras and Prism check.</p>
<div><small>The recording (an AI voice reading a script we wrote)</small><audio controls preload=none src='audio/demo/spoken-script.mp3'></audio></div>
<div class=scriptbox style='white-space:pre-line;margin-top:16px'>{E(res['script'])}</div><ul class=changes>{became}</ul><div class=steps>{''.join(steps)}</div>
<p class=notice>On {h['scripts']} new scripts in {h['languages']} languages, {h['recordings']} recordings, {h['right']} of {h['lines']} lines came back with exact words and the right direction.
Most misses were a direction left as a spoken sentence, so read the script first. TagCheck compares it with what was heard and drops a direction nobody
said, which happened in testing. The recordings were clean AI voices; a phone in a noisy room is harder. <a href='dictate_eval.json'>Every recording's result</a>.</p>
{''.join(blocks)}</section>"""


def dub_html(out):
    """Whispers and shouts before and after Sarvam's Dubbing API."""
    ev, clips = ROOT / "docs/dub_eval.json", ROOT / "runs/dub/eval"
    if not ev.exists() or not clips.exists():
        return ""
    E, data = report.E, json.loads(ev.read_text(encoding="utf-8"))
    s, rows, trs = data["summary"], data["rows"], ""
    for n in DUB_EXAMPLES:
        r, players = rows[n], ""
        for k, label in (("original", "before the dub"), ("dub", "dubbed"), ("dub_untagged", "dubbed, no tag")):
            dst = out / "audio/demo" / f"dub_{n}_{k}.mp3"
            _mp3(clips / f"{n}_{k}.wav", dst)
            players += f"<div><small>{label}</small><audio controls preload=none src='audio/demo/{dst.name}'></audio></div>"
        words = "" if r["same_meaning_p"] >= dub.SURE else "<br><small class=heard>Check the words: Prism is not sure they mean the same.</small>"
        trs += (f"<tr><td><code>{E(r['line'])}</code><div class=heard>heard in the dub: {E(r['heard'])}</div></td>"
                f"<td>{report.badge('pass' if r['outcome'] == 'kept' and not words else 'check')}<br><small class=heard>{E(r['outcome'])}</small>{words}</td>"
                f"<td style='min-width:240px'>{players}</td></tr>")
    a, b, u = s["all"], s["breathy"], s["untagged_dubs"]
    return f"""<section class=block id=dub><div class=kicker>Content Studio</div><h2>Does the whisper survive the dub?</h2>
<p class=intro>Dub a whispered line and you want a whisper back, in the new language. TagCheck speaks each line with and without its tag, sends both through
Sarvam's Dubbing API, and runs the same delivery check on the dub.</p>
<div class=steps><div class='card step'><b>{s['emotion']['shout']['kept']}<small style='font-size:22px;color:var(--muted)'> / {s['emotion']['shout']['takes']}</small></b><span>Shouts that still stand out</span><em>louder or higher than the untagged line in the same dub</em></div>
<div class='card step'><b>{s['emotion']['whisper']['kept']}<small style='font-size:22px;color:var(--muted)'> / {s['emotion']['whisper']['takes']}</small></b><span>Whispers that stay quieter</span><em>the dub copies the loudness closely</em></div>
<div class='card step'><b>{b['after']}<small style='font-size:22px;color:var(--muted)'> / {b['before']}</small></b><span>Whispers that stay breathy</span><em>the others measure as quiet normal speech</em></div></div>
<div class='data card' style='margin-top:24px'><div class=tablewrap><table><tr><th>Line</th><th>Verdict</th><th>Listen</th></tr>{trs}</table></div></div>
<p class=notice>{s['lines']} lines, {a['takes']} dubbed takes: English to Hindi and Tamil, Hindi to English, two AI voices. The untagged lines in the dubs passed the
check {u['passed']} of {u['takes']} times, so it works on dubbed audio. We added the breathiness check after the first results looked too good, and a second measure of voicing
agreed with it. Prism was unsure about the words of {a['check_words']} takes; some of those may be Saaras mishearing the dub. A small test, measured by code: listen for yourself.
<a href='dub_eval.json'>Every take</a>.</p></section>"""


def handwritten_html(cards, out):
    """A real handwritten page, exactly as it was written."""
    run = ROOT / "runs" / "try-demo-handwritten"
    if not (run / "results.json").exists():
        return ""
    E, res = report.E, json.loads((run / "results.json").read_text(encoding="utf-8"))
    shutil.copy(ROOT / "tests/pages/handwritten.jpg", out / "handwritten.jpg")
    steps, blocks = cards([("try-demo-handwritten", "A real handwritten page", "Read by Document AI, tags by Sarvam 105B.", run, res)])
    became = "".join(f"<li><s>{E(' '.join(cues))}</s> &rarr; <ins>{E(tag)}</ins></li>" for cues, tag in direct.pairs(res["directed"]))
    return f"""<section class=block id=handwriting><div class=kicker>Real handwriting</div><h2>From a notebook page to a performance.</h2>
<p class=intro>Someone wrote this script by hand and photographed it. Document AI read it, Sarvam 105B turned the directions into tags, the TTS model spoke,
and Saaras and Prism checked.</p>
<img src=handwritten.jpg alt="A photographed notebook page with a five-line handwritten script" width=1395 height=515
style="width:100%;max-width:820px;height:auto;border-radius:16px;display:block"><div class=scriptbox style='white-space:pre-line;margin-top:16px'>{E(res['script'])}</div>
<ul class=changes>{became}</ul><div class=steps>{''.join(steps)}</div>
<p class=notice>What went wrong, too: the name MAYA was read as MATA (names are not spoken). On the page, "laughs" has no brackets or stars, so it was
spoken as a word, and TagCheck flags it. This is one page by one writer, trimmed, with a printed logo covered.</p>
{''.join(blocks)}</section>"""


def photo_html(cards, out):
    """A photographed page, read by Document AI, directed, spoken and checked."""
    run = ROOT / "runs" / "try-demo-note"
    if not (run / "results.json").exists():
        return ""
    E, res = report.E, json.loads((run / "results.json").read_text(encoding="utf-8"))
    shutil.copy(ROOT / "tests/pages/note.jpg", out / "note.jpg")
    steps, blocks = cards([("try-demo-note", "From page to performance", "Read by Document AI, tags by Sarvam 105B.", run, res)])
    became = "".join(f"<li><s>{E(' '.join(cues))}</s> &rarr; <ins>{E(tag)}</ins></li>" for cues, tag in direct.pairs(res["directed"]))
    pages = json.loads((ROOT / "docs/read_eval.json").read_text(encoding="utf-8"))
    pages = [p for p in pages if p["page"] != "handwritten.jpg"]  # it has its own section
    exact = sum(p["same_lines"] for p in pages)
    return f"""<section class=block id=photo><div class=kicker>Document AI</div><h2>Start from a photo or a PDF.</h2>
<p class=intro>Document AI reads the page. TagCheck then drops page numbers and running headers, and turns name lines and tables into speakers.
Sarvam 105B picks the tags, the TTS model speaks, and Saaras and Prism check.</p>
<img src=note.jpg alt="A tilted note in a handwriting-style font: a voicemail script with the directions hushed, excited and sighs" width=1240 height=1000
style="width:100%;max-width:620px;height:auto;border-radius:16px;display:block"><div class=scriptbox style='white-space:pre-line;margin-top:16px'>{E(res['script'])}</div>
<ul class=changes>{became}</ul><div class=steps>{''.join(steps)}</div>
<p class=notice>We drew this page with a handwriting-style font; it is not real handwriting (the page above is). On our {len(pages)} test files (a screenplay PDF, a table, this
note, and Hindi, Tamil and Bengali pages) {exact} of {len(pages)} came back exactly as written. All are clean, made-up pages, so check a real photo before you
spend credits. The title line is spoken too, because nothing on the page marks it as a title. <a href='read_eval.json'>Every page's result</a>.</p>
{''.join(blocks)}</section>"""


def publish_demo(out):
    E = report.E
    (out / "audio" / "demo").mkdir(parents=True, exist_ok=True)
    runs, script = [], ""
    for name, title, intro in DEMOS:
        run = ROOT / "runs" / name
        if (run / "results.json").exists():
            res = json.loads((run / "results.json").read_text(encoding="utf-8"))
            script = res["script"]
            runs.append((name, title, intro, run, res))
    if not runs:
        return

    def clip(name, run, rec, label):
        f = (rec or {}).get("wav_file")
        if not f:
            return ""
        dst = out / "audio" / "demo" / (name + "_" + Path(f).stem + ".mp3")
        _mp3(run / f, dst)
        return f"<div><small>{label}</small><audio controls preload=none src='audio/demo/{E(dst.name)}'></audio></div>"

    def cards(runs):
        steps, blocks = [], []
        for name, title, intro, run, res in runs:
            reqs = res["requests"]
            passed = sum(r["verdict"] == "pass" for r in reqs)
            spoken = sum(report.leaked(r["take"]) or "read aloud" in r["why"] for r in reqs if r["take"])
            steps.append(f"<div class='card step'><b>{passed}<small style='font-size:22px;color:var(--muted)'> / {len(reqs)}</small></b>"
                         f"<span>{E(title)}</span><div class=meterbar><i style='width:{100 * passed / max(len(reqs), 1):.0f}%'></i></div>"
                         f"<em>{'tags or directions read aloud' if spoken else 'nothing read aloud that should not be'} &middot; {E(intro)}</em></div>")
            trs = "".join(
                f"<tr><td><code>{E(r['request'])}</code><div class=heard>heard: {E(r['take']['stt']['transcript'])}</div></td>"
                f"<td>{report.badge(r['verdict'])}<br><small class=heard>{E(r['why'])}</small></td>"
                f"<td style='min-width:240px'>{clip(name, run, r['take'], 'tagged' if r['untagged'] else 'clip')}{clip(name, run, r['untagged'], 'untagged twin')}</td></tr>"
                for r in reqs)
            blocks.append(f"<details class='data card' open><summary>{E(title)} <small>{passed} of {len(reqs)} pass</small></summary>"
                          f"<div class=tablewrap><table><tr><th>Sent / heard</th><th>Verdict</th><th>Listen</th></tr>{trs}</table></div></details>")
        return steps, blocks

    steps, blocks = cards(runs)
    scene = scene_html(cards) + panel_html() + dub_html(out) + spoken_html(cards, out) + handwritten_html(cards, out) + photo_html(cards, out)
    links = [("Report", "./"), ("Studio", "./#studio"), ("Voices", "./#voices"), ("Findings", "findings.html")]
    doc = f"""{report.head_html("TagCheck: one script, fixed and re-tested")}{report.nav_html(links)}<main class=wrap>
<section class=hero><div class=eyebrow>Live demo &middot; harness/try_script.py</div><h1>One messy script, fixed and re-tested.</h1>
<p class=lede>The same script three ways. Each request is spoken by Sarvam's latest TTS model, heard back by Saaras, checked by Sarvam Prism
for tags read aloud, and compared with untagged takes of the same words.</p><div class=scriptbox>{E(script)}</div>
<div class=steps>{''.join(steps)}</div>
<p class=notice>One take per request. Requests count as "pass" when the words came back (numbers may come back as words), no tag was read aloud,
and the emotion tag changed the delivery by more than the voice varies between four untagged takes. These are heuristics, so listen to the clips.</p></section>
<section class=block><div class=kicker>Every request</div><h2>Listen to each step</h2>
<p class=intro>The fixed versions use the requests the Studio produces. The third run only changes the voice, to the best whisperer in the voice sweep.</p>
{''.join(blocks)}</section>{scene}
<section class=block><div class=cta><a class='btn primary' href='./#studio'>Fix your own script</a><a class=btn href='./'>Full report</a>
<a class=btn href='{report.GITHUB}'>Code on GitHub</a></div></section></main>
<footer><div class=wrap><p>All voices on this page are AI-generated by Sarvam's latest TTS model. Built for the Sarvam AI Year-End Hackathon
(Beta Testers track).</p></div></footer></body></html>"""
    (out / "demo.html").write_text(doc, encoding="utf-8")
    print("Published demo.html")


def main(name):
    run = ROOT / "runs" / name
    res = json.loads((run / "results.json").read_text(encoding="utf-8"))
    out = ROOT / "docs"
    (out / "audio").mkdir(parents=True, exist_ok=True)
    pub = copy.deepcopy(res)
    n = 0
    for r in pub["results"].values():
        for t in r["takes"]:
            f = t.get("wav_file")
            if not f:
                continue
            src = run / f
            mp3 = out / "audio" / (Path(f).stem + ".mp3")
            if not mp3.exists():
                data, sr = sf.read(src, dtype="float32")
                buf = io.BytesIO()
                sf.write(buf, data, sr, format="MP3")
                mp3.write_bytes(buf.getvalue())
            t["wav_file"] = "audio/" + mp3.name
            n += 1
    (out / "results.json").write_text(json.dumps(pub, ensure_ascii=False, indent=1), encoding="utf-8")
    report.write(pub, out, "index.html", demo=True)
    (out / ".nojekyll").write_text("")
    publish_demo(out)
    findings.write_html(pub, out)
    findings.write_md(pub, ROOT / "FINDINGS.md")
    print("Published findings.html and FINDINGS.md")
    print(f"Published {n} clips to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "latest")
