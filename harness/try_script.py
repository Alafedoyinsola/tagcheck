"""Round-trip test YOUR script: fix it, speak it, listen back, report.

    python harness/try_script.py "<excited>We won! (whispering) Don't tell anyone."
    python harness/try_script.py -f script.txt --lang hi --voice simran_hi_latenight
    python harness/try_script.py "..." --dry-run      # offline, no credits

Steps:
1. fix.py rewrites the script and splits it into requests.
2. Each request goes to Sarvam's latest TTS model. If it has an emotion tag,
   the same words are also spoken untagged, so we can tell whether the tag
   changed the delivery (same rules as the main harness).
3. Saaras transcribes each clip; we score the words (CER) and check that no
   tag was read aloud (word match + Sarvam Prism).
4. Writes runs/try-<name>/report.html with every clip and a verdict per request.

Costs roughly 2 TTS + 2 STT + 1 Prism calls per tagged request. Clips are
cached, so running the same script again is free.
"""
import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases as C  # noqa: E402
import fix as F  # noqa: E402
import lint as L  # noqa: E402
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


def words_ok_but_numbers(ref, heard):
    """True if the words match once numerals and spoken numbers are set aside
    ('3 November' heard as 'third November' is fine)."""
    r = [w for w in T.normalize(ref) if not any(ch.isdigit() for ch in w)]
    h = [w for w in T.normalize(heard) if w not in NUMBER_WORDS and not any(ch.isdigit() for ch in w)]
    return T.cer(" ".join(r), " ".join(h)) <= CER_OK


def guess_lang(text):
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    return "en"


def rec_text(rec):
    return rec.get("_text", "")


def verdict(rec, emo_check):
    if not rec or "error" in rec:
        return "error", (rec or {}).get("error", "no result")
    notes, ok = [], True
    if report.leaked(rec):
        ok = False
        notes.append("a tag was read aloud")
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
            notes.append(f"tag barely changed the delivery (wanted: {emo_check['expected']})")
    return ("pass" if ok else "check"), "; ".join(notes) or "words came back as sent"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("text", nargs="?")
    ap.add_argument("-f", "--file")
    ap.add_argument("--lang", help="en, hi, ta, ... (default: guessed from the script)")
    ap.add_argument("--voice", help="a voice from the docs (default: TagCheck's voice for the language)")
    ap.add_argument("--name", help="run folder name (default: a hash of the script)")
    ap.add_argument("--no-fix", action="store_true", help="send the script as written, in one request")
    ap.add_argument("--no-compare", action="store_true", help="skip the untagged twin (half the cost)")
    ap.add_argument("--dry-run", action="store_true", help="offline: synthetic audio, fake transcripts")
    a = ap.parse_args(argv)
    text = (open(a.file, encoding="utf-8").read() if a.file else a.text if a.text is not None else sys.stdin.read()).strip()
    if not text:
        ap.error("no script given")

    if a.no_fix:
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
    lang = a.lang or guess_lang(text)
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
    name = a.name or hashlib.sha1(text.encode()).hexdigest()[:8]
    run_dir = ROOT / "runs" / (f"try-{name}" + ("-dry" if a.dry_run else ""))
    cache = run_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)

    rows = []
    for i, req in enumerate(requests, 1):
        case = dict(id=f"req{i}", text=req, spoken=req, lang=bcp, voice=voice)
        rec, _ = R.run_case(client, case, cache, a.dry_run)
        rec = dict(rec, _text=req)
        m = EMO_AT_START.match(req)
        base, ec = None, None
        if m and not a.no_compare:
            plain = req[m.end():]
            bcase = dict(id=f"req{i}_untagged", text=plain, spoken=plain, lang=bcp, voice=voice)
            base, _ = R.run_case(client, bcase, cache, a.dry_run)
            if "error" not in rec and "error" not in base:
                ec = R.emotion_check(m.group(1), rec.get("audio"), base.get("audio"))
        v, why = verdict(rec, ec)
        rows.append(dict(request=req, rec=rec, base=base, emotion_check=ec, verdict=v, why=why))
        print(f"[{v:5}] {i}. {req}\n        {why}"
              + (f"\n        heard: {rec['stt']['transcript']}" if rec.get("stt") else ""))

    res = dict(script=text, lang=bcp, voice=voice, dry_run=a.dry_run, changes=changes,
               requests=[{k: r[k] for k in ("request", "verdict", "why", "emotion_check")} |
                         {"take": r["rec"], "untagged": r["base"]} for r in rows])
    save_json(run_dir / "results.json", res)
    write_html(res, run_dir)
    passed = sum(r["verdict"] == "pass" for r in rows)
    print(f"\n{passed} of {len(rows)} requests passed. Report: {run_dir / 'report.html'}")
    return 0 if passed == len(rows) else 1


def write_html(res, run_dir):
    E = html.escape
    color = {"pass": "#1f7a4d", "check": "#a86b00", "error": "#b3261e"}

    def clip(rec, label):
        f = (rec or {}).get("wav_file")
        return f"<div><small>{label}</small><br><audio controls preload=none src='{E(f)}'></audio></div>" if f else ""

    trs = "".join(
        f"<tr><td>{i}</td><td><code>{E(r['request'])}</code>"
        + (f"<div class=heard>heard: {E(r['take']['stt']['transcript'])}</div>" if r["take"].get("stt") else "")
        + f"</td><td><span class=badge style='background:{color[r['verdict']]}'>{E(r['verdict'])}</span><br><small>{E(r['why'])}</small></td>"
        f"<td>{clip(r['take'], 'tagged')}{clip(r['untagged'], 'untagged twin')}</td></tr>"
        for i, r in enumerate(res["requests"], 1))
    ch = "".join(f"<li>{E(c['before'])} &rarr; {E(c['after']) or '<i>removed</i>'}</li>" for c in res["changes"])
    dry = "<p class=dry>DRY RUN: synthetic audio, not real model output.</p>" if res["dry_run"] else ""
    doc = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>TagCheck: your script</title><style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem}}
table{{border-collapse:collapse;width:100%}} td,th{{border-bottom:1px solid #e3e3e3;padding:.5rem;vertical-align:top;text-align:left}}
.badge{{color:#fff;border-radius:4px;padding:.1rem .5rem;font-weight:600}} .heard{{color:#555}} small{{color:#555}}
.dry{{background:#b3261e;color:#fff;padding:.6rem 1rem;border-radius:6px}} audio{{width:230px}}</style></head><body>{dry}
<h1>Your script, round-tripped</h1><p>Voice <code>{E(res['voice'])}</code>, language {E(res['lang'])}. All audio is AI-generated by Sarvam's latest TTS model.</p>
<h2>Script</h2><p><code>{E(res['script'])}</code></p>{f'<h2>What TagCheck fixed</h2><ul>{ch}</ul>' if ch else ''}
<h2>Requests</h2><table><tr><th>#</th><th>Sent / heard</th><th>Verdict</th><th>Listen</th></tr>{trs}</table>
<p><small>"pass" = Saaras heard the words (CER &le; {CER_OK}), no tag was read aloud, and an emotion tag changed the delivery
against the untagged twin. These are heuristics: listen before you ship.</small></p></body></html>"""
    (run_dir / "report.html").write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
