"""Round-trip test YOUR script: fix it, speak it, listen back, report.

    python harness/try_script.py "<excited>We won! (whispering) Don't tell anyone."
    python harness/try_script.py -f script.txt --lang hi --voice simran_hi_latenight
    python harness/try_script.py -f script.txt --direct   # Sarvam 105B reads the stage directions
    python harness/try_script.py -f photo.jpg --lang hi --direct   # Document AI reads the page first
    python harness/try_script.py -f memo.m4a   # Dictate listens to you saying the script and its directions
    python harness/try_script.py "..." --dry-run      # offline, no credits

Steps:
1. fix.py rewrites the script and splits it into requests. With --direct,
   Sarvam 105B picks the emotion and sound tags first (see direct.py).
2. Each request goes to Sarvam's latest TTS model. If it has an emotion tag,
   the same words are also spoken untagged a few times, so we can tell whether
   the tag changed the delivery by more than the voice normally varies (noise.py).
3. Saaras transcribes each clip; we score the words (CER) and check that no
   tag was read aloud (word match + Sarvam Prism).
4. With --retakes N, a request that fails is recorded again, up to N more times,
   and the first take that passes is kept. More tries mean more chances to pass by
   luck, so every take then has to clear a higher bar.
5. Writes runs/try-<name>/report.html with every clip and a verdict per request.

Costs one TTS, STT and Prism call per take, plus 4 untagged takes per emotion
request. Clips are cached, so running the same script again is free.
"""
import argparse
import hashlib
import html
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases as C  # noqa: E402
import dictate as DI  # noqa: E402
import direct as D  # noqa: E402
import fix as F  # noqa: E402
import lint as L  # noqa: E402
import noise as N  # noqa: E402
import panel as PN  # noqa: E402
import read_doc as RD  # noqa: E402
import report  # noqa: E402
import run as R  # noqa: E402
import textscore as T  # noqa: E402
from sarvam import save_json  # noqa: E402

ROOT = HERE.parent
EMO_AT_START = re.compile(r"^<(" + "|".join(sorted(L.EMOTIONS)) + r")>\s*")
CER_OK = 0.15
_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand").split()
_ORD = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
        "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth thirtieth").split()
NUMBER_WORDS = set(_UNITS + _ORD + ["and", "oh"])


# "laughs it's your cake!": a direction whose brackets or stars got lost, often on a handwritten page.
BARE_DIRECTION = re.compile(r"^(laughs|giggles|chuckles|sighs|coughs|cries|sobs|whispers|shouts|yells|screams|gasps)\b[,.:]?\s+"
                            r"(?!(?:of|and|or|are|were|from|at|in|with|for|to|come|came|fill|filled)\b)\w", re.I)


def bare_direction(request):
    m = BARE_DIRECTION.match(T.strip_tags(request).strip())
    return m.group(1) if m else None


def words_ok_but_numbers(ref, heard):
    """True if the words match once numerals and spoken numbers are set aside
    ('3 November' heard as 'third November' is fine)."""
    r = [w for w in T.normalize(ref) if not any(ch.isdigit() for ch in w)]
    h = [w for w in T.normalize(heard) if w not in NUMBER_WORDS and not any(ch.isdigit() for ch in w)]
    return T.cer(" ".join(r), " ".join(h)) <= CER_OK


def guess_lang(text):
    """By script: the Indian script used most, if any. Devanagari counts as Hindi; pass --lang mr for Marathi."""
    blocks = dict(hi=0x0900, bn=0x0980, pa=0x0A00, gu=0x0A80, od=0x0B00, ta=0x0B80, te=0x0C00, kn=0x0C80, ml=0x0D00)
    counts = {k: sum(b <= ord(ch) < b + 0x80 for ch in text) for k, b in blocks.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else "en"


def read_cached(path, lang, kind, names=()):
    """Document AI's reading of a page, or Dictate's of a recording, kept in runs/ so a rerun is free."""
    audio = DI.is_audio(path)
    how = f"{lang}{DI.RULES}{names}" if audio else f"{lang}{kind}"
    key = hashlib.sha1(Path(path).read_bytes() + how.encode()).hexdigest()[:12]
    saved = ROOT / "runs" / "docs" / f"{key}.json"
    if saved.exists():
        doc = json.loads(saved.read_text(encoding="utf-8"))
        if not audio:
            doc["script"], doc["left_out"] = RD.to_script(doc["blocks"])
        return doc
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    doc = DI.listen(Sarvam(), path, lang, names) if audio else RD.read(Sarvam(), path, lang, kind)
    saved.parent.mkdir(parents=True, exist_ok=True)
    save_json(saved, doc)
    return doc


def rec_text(rec):
    return rec.get("_text", "")


def verdict(rec, emo_check):
    if not rec or "error" in rec:
        return "error", (rec or {}).get("error", "no result")
    notes, ok = [], True
    if report.leaked(rec):
        ok = False
        notes.append("a tag was read aloud")
    said = D.spoken_directions(rec_text(rec), rec["stt"]["transcript"])
    if said:
        ok = False
        notes.append(f"stage directions were read aloud: {', '.join(said)}")
    bare = bare_direction(rec_text(rec))
    if bare:
        ok = False
        notes.append(f"'{bare}' was spoken as a word; if it is a direction, write *{bare}* or ({bare})")
    if rec["cer"] > CER_OK:
        if words_ok_but_numbers(T.strip_tags(rec_text(rec)), rec["stt"]["transcript"]):
            notes.append("numbers came back as words")
        else:
            ok = False
            notes.append(f"words differ (CER {rec['cer']})")
    if emo_check is not None:
        if emo_check["met"]:
            notes.append(f"tag changed the delivery ({emo_check['expected']})")
        else:
            ok = False
            notes.append(f"no change beyond normal variation (wanted: {emo_check['expected']})")
    return ("pass" if ok else "check"), "; ".join(notes) or "words came back as sent"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("text", nargs="?")
    ap.add_argument("-f", "--file", help="a text file; a PDF, photo or .docx (read with Document AI; set --lang); or a recording of up to 30 seconds (Dictate)")
    ap.add_argument("--names", default="", help="names in a recording to spell your way, separated by commas")
    ap.add_argument("--kind", default="printed", choices=RD.KINDS, help="what is on the page, for a PDF or photo")
    ap.add_argument("--lang", help="en, hi, ta, ... (default: guessed from the script)")
    ap.add_argument("--voice", help="a voice from the docs (default: TagCheck's voice for the language)")
    ap.add_argument("--name", help="run folder name (default: a hash of the script)")
    ap.add_argument("--no-fix", action="store_true", help="send the script as written, in one request")
    ap.add_argument("--direct", action="store_true", help="let Sarvam 105B read the stage directions and pick the tags")
    ap.add_argument("--panel", action="store_true", help="like --direct, but three models vote (Sarvam 105B and two on Token Factory)")
    ap.add_argument("--no-compare", action="store_true", help="skip the untagged takes (cheaper, but no check on the emotion)")
    ap.add_argument("--twins", type=int, default=4, help="untagged takes per emotion request (at least 2)")
    ap.add_argument("--retakes", type=int, default=0, choices=range(N.MAX_TRIES), help="record a failed request again, up to this many times")
    ap.add_argument("--dry-run", action="store_true", help="offline: synthetic audio, fake transcripts")
    a = ap.parse_args(argv)
    doc = None
    spoken = bool(a.file) and DI.is_audio(a.file)
    if a.file and (spoken or RD.is_doc(a.file)):
        if a.dry_run:
            ap.error("--dry-run is offline; it cannot read a PDF, a photo or a recording")
        doc = read_cached(a.file, a.lang if spoken else a.lang or "en", a.kind, DI.split_names(a.names))
        print("\n".join((DI if spoken else RD).describe(doc)))
        a.direct = a.direct or (spoken and not a.no_fix)  # people say "now shouting", which the rules cannot read
        print(f"read from {Path(a.file).name}:\n{doc['script']}\n")
        text = doc["script"]
    else:
        text = (open(a.file, encoding="utf-8").read() if a.file else a.text if a.text is not None else sys.stdin.read()).strip()
    if not text:
        ap.error("no script given")
    a.direct = a.direct or a.panel
    if a.direct and (a.no_fix or a.dry_run):
        ap.error("--direct needs the real API and does its own fixing; drop --no-fix / --dry-run")
    lang = a.lang or (doc or {}).get("lang") or guess_lang(text)
    if lang not in C.LANGUAGES:
        ap.error(f"unknown language {lang}; use one of {', '.join(C.LANGUAGES)}")
    bcp, voice = C.LANGUAGES[lang][0], a.voice or C.LANGUAGES[lang][1]

    if a.dry_run:
        from fake import FakeSarvam
        client = FakeSarvam()
    else:
        from dotenv import load_dotenv
        from sarvam import Sarvam
        load_dotenv(ROOT / ".env")
        client = Sarvam()
    name = a.name or hashlib.sha1(text.encode()).hexdigest()[:8] + ("-direct" if a.direct else "")
    run_dir = ROOT / "runs" / (f"try-{name}" + ("-dry" if a.dry_run else ""))
    cache = run_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)

    directed = None
    if a.direct:
        saved = cache / f"{'panel' if a.panel else 'direct'}-{hashlib.sha1(text.encode()).hexdigest()[:10]}.json"
        directed = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else (PN if a.panel else D).direct(client, text)
        save_json(saved, directed)
        requests, changes = directed["requests"], directed["changes"]
        print("\n".join((PN if a.panel else D).describe(directed)))
    elif a.no_fix:
        requests, changes = [text], []
        for f in L.lint(text):
            print(f"warning: {f['message']}")
    else:
        out = F.fix(text)
        requests, changes = out["requests"], out["changes"]
        for c in changes:
            print(f"fixed: {c['before']} -> {c['after'] or '(removed)'}")
        if a.voice not in C.WHISPER_VOICES:
            for tip in out["advice"]:
                print(f"tip: {tip}")

    if a.twins < 2:
        ap.error("--twins needs at least 2, to see how much the voice varies on its own")

    def speak(i, words, take, plain=False):
        case = dict(id=f"req{i}" + ("_untagged" if plain else ""), text=words, spoken=words, lang=bcp, voice=voice)
        return dict(R.run_case(client, case, cache, a.dry_run, take)[0], _text=words)

    def perform(job):
        """Record one request, again if it fails and retakes are allowed. Keeps the first pass, or else the strongest take."""
        i, req = job
        m, plain = EMO_AT_START.match(req), []
        if m and not a.no_compare:
            plain = [speak(i, req[m.end():], t, plain=True) for t in range(a.twins)]
        takes = []
        for t in range(1 + a.retakes):
            rec = speak(i, req, t)
            ec = N.check(m.group(1), rec.get("audio"), [p.get("audio") for p in plain], 1 + a.retakes) if plain else None
            v, why = verdict(rec, ec)
            if plain and ec is None and v == "pass":
                v, why = "check", why + "; the emotion could not be compared"
            takes.append(dict(rec=rec, emotion_check=ec, verdict=v, why=why))
            if v == "pass":
                break
        words_right = [t for t in takes if t["verdict"] == "pass"] or [
            t for t in takes if t["verdict"] != "error" and verdict(t["rec"], None)[0] == "pass"]
        best = max(words_right or takes, key=lambda t: (t["emotion_check"] or {}).get("strength", 0))
        return dict(best, request=req, base=next((p for p in plain if "error" not in p), None), tries=len(takes),
                    other_takes=[dict(take=t["rec"], why=t["why"]) for t in takes if t is not best])

    # The dry run's fake client is one random stream, so it runs in order.
    with ThreadPoolExecutor(1 if a.dry_run else 4) as pool:
        rows = list(pool.map(perform, enumerate(requests, 1)))
    for i, r in enumerate(rows, 1):
        print(f"[{r['verdict']:5}] {i}. {r['request']}\n        {r['why']}"
              + (f"\n        take {r['rec']['take'] + 1} kept, {r['tries']} recorded" if r["tries"] > 1 else "")
              + (f"\n        heard: {r['rec']['stt']['transcript']}" if r["rec"].get("stt") else ""))

    res = dict(script=text, lang=bcp, voice=voice, dry_run=a.dry_run, changes=changes, directed=directed,
               read_from=Path(a.file).name if doc else None, left_out=doc["left_out"] if doc else [],
               retakes=a.retakes,
               requests=[{k: r[k] for k in ("request", "verdict", "why", "emotion_check", "tries", "other_takes")} |
                         {"take": r["rec"], "untagged": r["base"]} for r in rows])
    save_json(run_dir / "results.json", res)
    write_html(res, run_dir)
    passed = sum(r["verdict"] == "pass" for r in rows)
    print(f"\n{passed} of {len(rows)} requests passed. Report: {run_dir / 'report.html'}")
    lost = (directed or {}).get("no_tag", [])
    if lost:
        print(f"But no tag was found for: {', '.join(lost)}. Add one yourself if the line needs it.")
    return 0 if passed == len(rows) and not lost else 1


def write_html(res, run_dir):
    E = html.escape

    def clip(rec, label):
        f = (rec or {}).get("wav_file")
        return f"<div><small>{label}</small><audio controls preload=none src='{E(f)}'></audio></div>" if f else ""

    def tries(r):
        return f"<br>take {r['take']['take'] + 1} kept, {r['tries']} recorded" if r["tries"] > 1 else ""

    trs = "".join(
        f"<tr><td><code>{E(r['request'])}</code>"
        + (f"<div class=heard>heard: {E(r['take']['stt']['transcript'])}</div>" if r["take"].get("stt") else "")
        + f"</td><td>{report.badge(r['verdict'])}<br><small class=heard>{E(r['why'])}{tries(r)}</small></td>"
        f"<td style='min-width:240px'>{clip(r['take'], 'tagged')}{clip(r['untagged'], 'untagged twin')}</td></tr>"
        for r in res["requests"])
    def change(c):
        after = f"<ins>{E(c['after'])}</ins>" if c["after"] else "<i>removed</i>"
        return f"<li><s>{E(c['before'])}</s> &rarr; {after}</li>"

    ch = "".join(change(c) for c in res["changes"])
    d = res.get("directed") or {}
    ch = "".join(f"<li><s>{E(' '.join(r))}</s> &rarr; <ins>{E(g)}</ins></li>" for r, g in D.pairs(d)) + ch
    ch += "".join(f"<li><s>{E(c)}</s> &rarr; <b>no tag found, spoken plainly</b></li>" for c in d.get("no_tag", []))
    passed = sum(r["verdict"] == "pass" for r in res["requests"])
    dry = "<div class=dry>DRY RUN: synthetic audio, not real model output.</div>" if res["dry_run"] else ""
    doc = f"""{report.head_html("TagCheck: your script")}{report.nav_html([])}<main class=wrap>{dry}
<section class=hero><div class=eyebrow>Round trip &middot; voice {E(res['voice'])} &middot; {E(res['lang'])}</div>
<h1>{passed} of {len(res['requests'])} requests passed.</h1><div class=scriptbox>{E(res['script'])}</div>
{f'<h2 style="margin-top:28px">What TagCheck fixed</h2><ul class=changes>{ch}</ul>' if ch else ''}</section>
<section class=block><h2>Requests</h2><div class='card'><div class=tablewrap><table><tr><th>Sent / heard</th><th>Verdict</th><th>Listen</th></tr>{trs}</table></div></div>
<p class=notice>"pass" = Saaras heard the words (CER &le; {CER_OK}, numbers may come back as words), no tag was read aloud, and an emotion tag
changed the delivery by more than the voice varies between untagged takes. These are heuristics: listen before you ship. All audio is AI-generated.</p></section></main></body></html>"""
    (run_dir / "report.html").write_text(doc, encoding="utf-8")
    report.copy_assets(run_dir)


if __name__ == "__main__":
    sys.exit(main())
