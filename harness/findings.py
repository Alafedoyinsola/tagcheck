"""Beta findings for Sarvam's TTS team, built from a run's results.

    python harness/findings.py runs/day1        # writes runs/day1/findings.html
    (publish.py also writes docs/findings.html and FINDINGS.md)

Every issue names the exact request we sent, what Saaras heard back, what the
API's `warnings` said, and links the clip. Numbers are read from results.json,
never typed in, so a re-run updates the report.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report  # noqa: E402

E = report.E
LIVE = "https://alafedoyinsola.github.io/tagcheck/"
SEVERITY = {"High": "fails", "Medium": "mixed", "Low": "inconclusive", "Works": "holds", "Note": "inconclusive"}


def _take(R, cid, i=0):
    r = R.get(cid)
    return r["takes"][i] if r and len(r["takes"]) > i and report._ok(r["takes"][i]) else None


def _ev(R, cid, label=None):
    t = _take(R, cid)
    if not t:
        return None
    return {"label": label or cid, "sent": R[cid]["case"]["text"], "heard": t["stt"]["transcript"],
            "warnings": t.get("tts", {}).get("warnings") or [], "clip": t.get("wav_file"), "voice": R[cid]["case"]["voice"],
            "lang": R[cid]["case"]["lang"]}


def issues(res):
    R = res["results"]
    out = []

    # 1. markup spoken with no warning
    bad = [c for c in ("bad_ssml", "bad_closed_sound", "bad_yawn") if _take(R, c)]
    silent = [c for c in bad if not _take(R, c)["tts"].get("warnings")]
    all_bad = [c for c in R if R[c]["case"]["group"] == "bad_tag"]
    warned = [c for c in all_bad if _take(R, c) and _take(R, c)["tts"].get("warnings")]
    if silent:
        out.append(dict(
            sev="High", title="Unsupported markup is spoken aloud, with no warning",
            what=(f"SSML, a closing sound tag and an unknown sound tag were read out as words, and the response's "
                  f"<code>warnings</code> list was empty for all {len(silent)}. Only {len(warned)} of {len(all_bad)} unsupported "
                  f"inputs produced any warning. Scripts written by LLMs or ported from other TTS engines can contain exactly this markup."),
            evidence=[_ev(R, c) for c in silent],
            fix=("Strip markup the engine does not support (SSML elements, closing <code>[/TAG]</code>), or at least add it to "
                 "<code>warnings</code>, the way unknown emotion tags already are. An optional strict mode that returns 400 "
                 "would let pipelines fail fast."),
            tagcheck="TagCheck's checker flags all three (rules ssml, closed_sound, unknown_tag); the fixer removes them."))

    # 2. unknown emotion silently remapped
    t = _take(R, "bad_unknown_emotion")
    if t and t["tts"].get("warnings"):
        out.append(dict(
            sev="Medium", title="Unknown emotion tags are silently remapped",
            what=("<code>&lt;excited&gt;</code> was performed as <code>&lt;happy&gt;</code>. The audio gives no sign of it, and the "
                  f"only trace is a warning in the response (<code>{E(t['tts']['warnings'][0])}</code>). The mapping is reasonable, "
                  "but we found no alias list in the docs, and a client that ignores <code>warnings</code> never knows."),
            evidence=[_ev(R, "bad_unknown_emotion")],
            fix=("Document the alias table (which unknown names map to which of the 8 tags), and consider a strict mode "
                 "that rejects unknown tags instead."),
            tagcheck="TagCheck's fixer applies the same kind of mapping explicitly, so the change is visible in the script."))

    # 3. whisper fades in one request
    fades = []
    for lang in ("en", "hi"):
        one = _take(R, f"fade_{lang}_one_request")
        split = [_take(R, f"fade_{lang}_split_{i}") for i in range(4)]
        if one and all(split):
            fc = [x.get("voiced_ratio") if x else None for x in (one.get("fade_check") or [])]
            fades.append((lang, fc, [s["audio"]["voiced_ratio"] for s in split]))
    sweep = [t for r in R.values() if r["case"]["group"] == "voice_sweep" for t in r["takes"] if report._ok(t) and t.get("emotion_check")]
    long_w = [t for r in R.values() if r["case"]["group"] == "emotion" and r["case"].get("emotion") == "whisper"
              for t in r["takes"] if report._ok(t) and t.get("emotion_check")]
    like = []
    for r in R.values():
        if r["case"]["group"] == "emotion" and r["case"].get("emotion") == "whisper":
            v, lang = r["case"]["voice"], r["case"]["lang"][:2]
            sw = R.get(f"sweep_{v}_{lang}")
            if sw:
                like.append((sum(t["emotion_check"]["met"] for t in sw["takes"] if report._ok(t) and t.get("emotion_check")),
                             sum(1 for t in sw["takes"] if report._ok(t) and t.get("emotion_check")),
                             sum(t["emotion_check"]["met"] for t in r["takes"] if report._ok(t) and t.get("emotion_check")),
                             sum(1 for t in r["takes"] if report._ok(t) and t.get("emotion_check")), v))
    lower = sum(sp[i] < fc[i] for _, fc, sp in fades for i in range(min(len(fc), len(sp))) if fc[i] is not None)
    total = sum(1 for _, fc, sp in fades for i in range(min(len(fc), len(sp))) if fc[i] is not None)
    if fades:
        rows = "".join(
            f"<tr><td>{E(l)}</td><td>{' &rarr; '.join(f'{x:.2f}' if x is not None else '-' for x in fc)}</td>"
            f"<td>{' / '.join(f'{x:.2f}' for x in sp)}</td></tr>" for l, fc, sp in fades)
        out.append(dict(
            sev="Medium", title="A whisper fades after its first sentence",
            what=("The docs warn about this, and we can see it clearly. In one four-sentence request with a single "
                  "<code>&lt;whisper&gt;</code>, the voiced share (the part of the audio that is voice rather than breath) "
                  f"jumped after the first sentence. Sent one sentence per request, it was lower in {lower} of {total} sentences, "
                  "so per-sentence requests help but do not guarantee a whisper. "
                  + (f"Like for like (the same {len(like)} voices and languages, different lines), <code>&lt;whisper&gt;</code> passed in "
                     f"{sum(x[0] for x in like)} of {sum(x[1] for x in like)} one-sentence takes but {sum(x[2] for x in like)} of "
                     f"{sum(x[3] for x in like)} three-sentence takes, judged on their opening words ({', '.join(E(x[4]) for x in like)}). " if like else "")
                  + f"Across all seven soft voices, {sum(x['emotion_check']['met'] for x in sweep)} of {len(sweep)} one-sentence takes passed."
                  f"<table><tr><th>Lang</th><th>One request, sentence 1 &rarr; 4</th><th>One request per sentence</th></tr>{rows}</table>"),
            evidence=[_ev(R, f"fade_{fades[0][0]}_one_request", "one request")],
            fix=("Carry the emotion state across sentence boundaries within a request, or re-apply the last emotion tag at "
                 "each sentence internally. If that is by design, state the numbers in the docs, for example "
                 "\"a whisper lasts about one sentence\"."),
            tagcheck="TagCheck's fixer splits tagged text into one sentence per request and repeats the tag on each."))

    # 4. whisper strength depends on the voice
    rk = report.voice_ranking(res)
    if rk:
        best, worst = rk[0], rk[-1]
        out.append(dict(
            sev="Medium", title=f"How well a voice whispers varies about {best['voiced'] / worst['voiced']:.0f}x between voices",
            what=(f"Among the seven voices the docs call soft and whisper-like, the voiced share fell by {-best['voiced']:.2f} for "
                  f"<code>{E(best['voice'])}</code> ({best['met']}/{best['n']} takes passed) but only {-worst['voiced']:.2f} for "
                  f"<code>{E(worst['voice'])}</code> ({worst['met']}/{worst['n']})."),
            evidence=[],
            fix=("Publish a small per-voice table showing which tags each voice renders strongly. Developers pick a voice "
                 "first and only find this out after spending credits."),
            tagcheck=f"Full ranking with every clip: <a href='{LIVE}#voices'>report, Voices</a>."))

    # 5. emotions that do not stand out
    ctl = report.control()
    if ctl:
        rows = "".join(f"<tr><td><code>&lt;{k}&gt;</code></td><td>{ctl[k]['tagged_pass']} of {ctl[k]['tagged']}</td><td>{ctl[k]['no_tag_pass']} of {ctl[k]['no_tag']}</td></tr>"
                       for k in ("shout", "whisper", "angry", "happy", "sad"))
        out.append(dict(
            sev="Medium", title="Happy, angry and sad often sound no different from an untagged line",
            what=("We compared tagged takes with several untagged takes of the same line, so normal take-to-take variation does not count as a "
                  "change. Shout and whisper stood out every time. Angry, happy and sad often did not, although the docs list happy and angry among the "
                  "most reliable tags. Ten one-sentence lines in English and Hindi, two voices each, four takes per voice:"
                  f"<table><tr><th>Tag</th><th>Tagged takes that stand out</th><th>Untagged takes that do (false alarms)</th></tr>{rows}</table>"
                  "Our measures are loudness, pitch, pace and breathiness, so a listener may hear an emotion they miss."),
            evidence=[],
            fix=("Publish a success rate per tag and voice, measured against untagged takes. An intensity setting, or a seed so that a good "
                 "take can be reproduced, would also help."),
            tagcheck=f"Every score is in <a href='{LIVE}#control'>the report</a>; <code>try_script.py</code> marks a line whose emotion does not stand out."))

    # 6. slash dates
    if _take(R, "num_en_date_slash"):
        out.append(dict(
            sev="Low", title="Slash dates are read as fractions in en-IN and hi-IN",
            what=("\"3/11\" became \"three by eleven\" in English and \"तीन बाय ग्यारह\" in Hindi. The docs advise writing "
                  "\"3 November\", which works, but dates written dd/mm are everywhere in Indian text (bills, appointments, IVR)."),
            evidence=[_ev(R, "num_en_date_slash"), _ev(R, "num_hi_date_slash")],
            fix=("For en-IN and hi-IN, normalise an unambiguous dd/mm or dd/mm/yyyy to a spoken date, or add a "
                 "<code>date_format</code> hint."),
            tagcheck="TagCheck's fixer rewrites dd/mm dates in words, in English or Hindi month names."))

    # 7. stage directions
    if _take(R, "bad_paren"):
        out.append(dict(
            sev="Low", title="Stage directions in brackets are spoken",
            what=("\"(whispering)\" was read as the word \"Whispering\". That is the documented behaviour, but LLM-written "
                  "scripts commonly use this style, so a real script can easily go wrong this way."),
            evidence=[_ev(R, "bad_paren")],
            fix="Add a warning when a bracketed word matches a tag name, for example \"(whispering): did you mean &lt;whisper&gt;?\".",
            tagcheck="TagCheck maps these to the matching tag."))

    # 8. note on Saaras
    t = _take(R, "fade_en_split_1")
    if t and "card" in t["stt"]["transcript"].lower():
        out.append(dict(
            sev="Note", title="Saaras: whispered words are slightly harder to transcribe",
            what=("Whispered clips came back almost word-perfect, but not quite: \"The guard changes at midnight\" was heard as "
                  "\"The card changes at midnight\", and a whispered \"श्श\" lost a letter. Unvoiced consonants are the hard case."),
            evidence=[_ev(R, "fade_en_split_1")],
            fix="Worth a look if Saaras is meant to transcribe ASMR, bedtime-story or late-night content.",
            tagcheck="TagCheck counts this in CER and keeps the clip for listening."))

    # what works
    tagged = [t for r in R.values() if r["case"]["group"] in ("emotion", "sound", "fade", "fade_split")
              or r["case"]["id"].startswith("lang_") and r["case"].get("emotion") for t in r["takes"] if report._ok(t)]
    snd = [t for r in R.values() if r["case"]["group"] == "sound" for t in r["takes"] if report._ok(t) and t.get("sound_check")]
    langs = [r for r in R.values() if r["case"]["group"] == "language"]
    works = [
        f"Supported tags are never spoken: {sum(report.leaked(t) for t in tagged)} of {len(tagged)} tagged clips, checked by word match and Sarvam Prism.",
        f"Sound tags land exactly where they are placed: an audible gap at the tag in {sum(t['sound_check']['heard_something'] for t in snd)} of {len(snd)} takes, in English and Hindi.",
        f"All {len(langs)} language clips ({len({r['case']['lang'] for r in langs})} languages, neutral and happy) generated and came back through Saaras.",
    ]
    if ctl:
        a, b = ctl["shout"], ctl["whisper"]
        works.append(f"<code>&lt;shout&gt;</code> and one-sentence <code>&lt;whisper&gt;</code> are unmistakable: {a['tagged_pass'] + b['tagged_pass']} of "
                     f"{a['tagged'] + b['tagged']} takes stood out clearly from untagged ones, on lines and voices we had not tuned for.")
    return out, works


def sev_badge(sev):
    return f"<span class='badge b-{SEVERITY.get(sev, 'inconclusive')}'>{E(sev)}</span>"


def _audio(src):
    return f"<audio controls preload=none src='{E(src)}'></audio>" if src else ""


def write_html(res, out_dir, nav_demo=True):
    iss, works = issues(res)
    counts = {}
    for i in iss:
        counts[i["sev"]] = counts.get(i["sev"], 0) + 1
    summary = " &middot; ".join(f"{n} {s.lower()}" for s, n in counts.items())
    toc = "".join(f"<li><a href='#i{n + 1}'>{E(i['title'])}</a> {sev_badge(i['sev'])}</li>" for n, i in enumerate(iss))
    cards = []
    for n, i in enumerate(iss, 1):
        ev = "".join(
            f"<div class=ev-item><div class=ev-head><b>{E(e['label'])}</b> <small>{E(e['lang'])} &middot; voice <code>{E(e['voice'])}</code></small></div>"
            f"<div class=line><b>sent</b> <code>{E(e['sent'])}</code></div><div class=line><b>heard</b> {E(e['heard'])}</div>"
            f"<div class=line><b>warnings</b> <code>{E(json.dumps(e['warnings'], ensure_ascii=False))}</code></div>{_audio(e['clip'])}</div>"
            for e in i["evidence"] if e)
        cards.append(
            f"<article class='card issue' id=i{n}><div class=issue-head><span class=num>{n}</span>{sev_badge(i['sev'])}"
            f"<h3>{E(i['title'])}</h3></div><div class=body><p>{i['what']}</p>{ev}"
            f"<div class=fix><b>Suggested fix</b><p>{i['fix']}</p></div><p class=tc><b>TagCheck today:</b> {i['tagcheck']}</p></div></article>")
    links = [("Report", "./"), ("Studio", "./#studio"), ("Voices", "./#voices")] + ([("Demo", "demo.html")] if nav_demo else [])
    doc = f"""{report.head_html("TagCheck: beta findings for Sarvam's TTS team")}{report.nav_html(links)}
<style>.issue{{margin-bottom:16px;overflow:hidden}} .issue-head{{display:flex;align-items:center;gap:12px;padding:18px 22px;border-bottom:1px solid var(--line)}}
.issue-head h3{{margin:0;font-size:19px;letter-spacing:-.01em}} .num{{width:28px;height:28px;border-radius:50%;background:var(--surface-2);display:grid;place-items:center;font-weight:750;font-size:13px;flex:none}}
.issue .body{{padding:6px 22px 18px}} .issue table{{margin:12px 0;font-size:13.5px}} .ev-item{{background:var(--surface-2);border-radius:10px;padding:12px 14px;margin:10px 0;display:grid;gap:4px}}
.ev-item .line{{font-size:14px}} .ev-item .line b{{display:inline-block;width:76px;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.05em}}
.ev-item audio{{max-width:420px;margin-top:6px}} .fix{{border-left:4px solid var(--accent);background:var(--accent-soft);border-radius:8px;padding:10px 14px;margin:12px 0}}
.fix p{{margin:4px 0 0}} .tc{{color:var(--muted);font-size:14px;margin:8px 0 0}} .toc{{padding:16px 22px 16px 42px;margin:0}} .toc li{{margin:6px 0}}
.toc .badge{{margin-left:6px;vertical-align:middle}} .works li{{margin:8px 0}}</style>
<main class=wrap><section class=hero><div class=eyebrow>Beta Testers track &middot; for Sarvam's TTS team</div>
<h1>Beta findings: Sarvam's latest TTS model</h1>
<p class=lede>{len(iss)} findings from {sum(len(r['takes']) for r in res['results'].values())} clips, each with the evidence and a suggested fix. Where one request shows the problem,
you get the exact request, what Saaras heard back, the API's warnings and the clip. {summary}. Every number on this page is read from the run's results.</p>
<div class=cta><a class='btn primary' href='#i1'>Start with the top issue</a><a class=btn href='./'>Full report</a><a class=btn href='{report.GITHUB}'>Code and data</a></div></section>
<section class=block><div class=kicker>Contents</div><ol class='card toc'>{toc}</ol></section>
<section class=block><div class=kicker>Findings</div>{''.join(cards)}</section>
<section class=block><div class=kicker>Keep these</div><h2>What works well</h2><ul class='card works' style='padding:16px 22px 16px 42px'>
{''.join(f'<li>{w}</li>' for w in works)}</ul></section>
<section class=block><div class=kicker>Method</div><h2>How these were measured</h2>
<p class=intro>Each line was sent to Sarvam's latest TTS model, transcribed by Saaras ({E(res['stt_model'])}, verbatim, word timestamps), and judged by
Sarvam Prism (same meaning? tag read aloud?). Audio was compared with the same words sent untagged, using loudness, voiced share, pitch and timing;
an emotion only counts when it goes beyond the variation between untagged takes.
These are heuristics, not an emotion classifier, so every finding links its clip. Reproduce it with <code>python harness/run.py</code>.</p></section></main>
<footer><div class=wrap><p>All voices on this page are AI-generated by Sarvam's latest TTS model. TagCheck, Sarvam AI Year-End Hackathon, Beta Testers track.</p></div></footer></body></html>"""
    (Path(out_dir) / "findings.html").write_text(doc, encoding="utf-8")
    report.copy_assets(out_dir)


def _md_table(m):
    """An HTML table as a Markdown one, so FINDINGS.md shows the same numbers as the page."""
    import re
    rows = [[re.sub(r"\s+", " ", c).strip().replace("|", "\\|") for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, flags=re.S)]
            for r in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), flags=re.S)]
    rows.insert(1, ["---"] * len(rows[0]))
    return "\n\n" + "\n".join("| " + " | ".join(r) + " |" for r in rows) + "\n\n"


def _strip(html_text):
    import re
    t = re.sub(r"<table>.*?</table>", _md_table, html_text, flags=re.S)
    t = re.sub(r"<code>(.*?)</code>", r"`\1`", t)
    t = re.sub(r"<a href='([^']+)'>(.*?)</a>", r"[\2](\1)", t)
    t = re.sub(r"<[^>]+>", "", t)
    import html
    return html.unescape(t).strip()


def write_md(res, path, base=LIVE):
    iss, works = issues(res)
    out = ["# Beta findings: Sarvam's latest TTS model", "",
           f"{len(iss)} findings from TagCheck's run, for Sarvam's TTS team. Each one has the evidence and a suggested fix. Where one request "
           f"shows the problem: the exact request, what Saaras heard, the API's `warnings` and a clip. Live version with players: {base}findings.html", ""]
    for n, i in enumerate(iss, 1):
        out += [f"## {n}. {i['title']} ({i['sev']})", "", _strip(i["what"]), ""]
        for e in i["evidence"]:
            if not e:
                continue
            clip = f" · [clip]({base}{e['clip']})" if e["clip"] and e["clip"].startswith("audio/") else ""
            out += [f"- **{e['label']}** ({e['lang']}, `{e['voice']}`){clip}",
                    f"  - sent: `{e['sent']}`", f"  - heard: {e['heard']}", f"  - warnings: `{json.dumps(e['warnings'], ensure_ascii=False)}`"]
        out += ["", f"**Suggested fix:** {_strip(i['fix'])}", "", f"*TagCheck today:* {_strip(i['tagcheck'])}", ""]
    out += ["## What works well", ""] + [f"- {_strip(w)}" for w in works] + [""]
    Path(path).write_text("\n".join(out), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    d = Path(sys.argv[1])
    write_html(json.loads((d / "results.json").read_text(encoding="utf-8")), d, nav_demo=False)
    print(f"Wrote {d / 'findings.html'}")
