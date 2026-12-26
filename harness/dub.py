"""Does the whisper survive the dub? Speak tagged lines, dub them, and check the delivery again.

    python harness/dub.py "<whisper> They are still in the kitchen." --to hi
    python harness/dub.py -f lines.txt --lang en --to hi ta      # one tagged line per row

1. Sarvam's latest TTS model speaks each line with its tag, and three times without it.
2. All takes go into one recording, with pauses between them, and the Dubbing API (Content Studio)
   dubs it. It keeps each line at its original time, so the dub can be cut at the same places.
3. The tagged take is compared with the untagged ones twice: before the dub and after it, with the
   same check and the same limits as everywhere else in TagCheck (noise.py). If the tag did nothing
   before the dub, the dub is not blamed.
4. A dub can copy how quiet a whisper is and still turn it into normal speech, so whispers are also
   checked for breathiness.
5. Saaras writes down each dubbed line and Sarvam Prism says whether it still means the same.

Dubbing is billed per second of recording, for each target language. The estimate is printed first,
and finished dubs are kept in runs/dub, so the same lines cost nothing again.
"""
import argparse
import hashlib
import io
import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audio  # noqa: E402
import cases as C  # noqa: E402
import lint as L  # noqa: E402
import noise as N  # noqa: E402
import textscore as T  # noqa: E402

ROOT = HERE.parent
FOLDER = ROOT / "runs" / "dub"
SURE = 0.8       # Prism's answer below this: compare the words yourself
GAP = 1.2        # seconds of silence between takes, so each take is dubbed on its own
PLAIN = 3        # untagged takes per line
RUPEES_PER_MINUTE = 40  # the API's pay-as-you-go price in December 2026
SAME = {"same": {"type": "noul", "instructions":
                 "'dubbed' should be a translation of 'original'. Does it say the same thing, with nothing important "
                 "missing, added or changed? Ignore punctuation, style and how formal it is."}}
TAG = re.compile(r"^<(" + "|".join(sorted(L.EMOTIONS)) + r")>\s*(.+)$")


def dub_code(lang):
    """The Dubbing API writes Odia as or-IN; the speech APIs write od-IN."""
    return "or-IN" if lang == "od-IN" else lang


def split_tag(line):
    m = TAG.match(line.strip())
    if not m:
        raise ValueError(f"start the line with an emotion tag, such as <whisper>: {line}")
    return m.group(1), m.group(2)


def reel(clips):
    """Join clips with pauses. Returns (wav bytes, [(start, end)]) in seconds."""
    parts, marks, at, rate = [], [], 0, None
    for wav in clips:
        x, sr = audio.load(wav)
        rate = rate or sr
        if sr != rate:
            raise ValueError("clips have different sample rates")
        gap = np.zeros(int(sr * GAP), "float32")
        parts += [x, gap]
        marks.append((at / sr, (at + len(x)) / sr))
        at += len(x) + len(gap)
    buf = io.BytesIO()
    sf.write(buf, np.concatenate(parts), rate, format="WAV")
    return buf.getvalue(), marks


def cut(wav, marks):
    """Cut a dub at the source's times. Each piece runs until just before the next take starts."""
    x, sr = audio.load(wav)
    starts = [max(0, a - 0.15) for a, _ in marks] + [len(x) / sr]
    out = []
    for a, b in zip(starts, starts[1:]):
        buf = io.BytesIO()
        sf.write(buf, x[int(a * sr):int(b * sr)], sr, format="WAV")
        out.append(buf.getvalue())
    return out


def compare(emo, tagged, plain):
    """The usual delivery check, on clips: did the tagged one move the expected way?"""
    return N.check(emo, audio.features(tagged), [audio.features(p) for p in plain])


def breathy(c):
    """A whisper is not just quiet: it has little voice in it. Judges the voiced share alone, by the usual limit."""
    sd = N.load()["sd"][N.MEASURES.index("voiced")]
    return -c["deltas"]["voiced_ratio"] / (sd * math.sqrt(1 + 1 / c["plain_takes"])) > c["cutoff"]


def outcome(emo, before, after):
    if not before or not before["met"]:
        return "no effect before the dub"
    if not after or not after["met"]:
        return "lost in the dub"
    if emo == "whisper" and breathy(before) and not breathy(after):
        return "quieter, but no longer breathy"
    return "kept"


def speak(client, line, lang, voice, take):
    key = hashlib.sha1(json.dumps([line, lang, voice, client.tts_model, take]).encode()).hexdigest()[:12]
    f = FOLDER / f"say_{key}.wav"
    if not f.exists():
        f.write_bytes(client.tts(line, lang, voice)["wav"])
    return f.read_bytes()


def dubbed(client, wav, lang, targets):
    """{target language: wav}, from runs/dub when this recording was dubbed before."""
    key = hashlib.sha1(wav + lang.encode()).hexdigest()[:12]
    files = {t: FOLDER / f"dub_{key}_{t}.wav" for t in targets}
    todo = [t for t in targets if not files[t].exists()]
    if todo:
        codes = [dub_code(t) for t in todo]
        job = FOLDER / f"job_{key}_{'_'.join(codes)}.txt"  # if the download breaks, a rerun picks up the paid job
        if not job.exists():
            job.write_text(client.start_dub(f"tagcheck-{key}", wav, dub_code(lang), codes), encoding="utf-8")
        got = client.finish_dub(job.read_text(encoding="utf-8"), codes)
        for t in todo:
            files[t].write_bytes(got[dub_code(t)])
    return {t: f.read_bytes() for t, f in files.items()}


def check(client, lines, lang, targets, voice, tagged=1, say=print):
    """Speak, dub, compare. Returns one row per tagged take and target language."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    jobs = [(i, line if kind == "tag" else split_tag(line)[1], kind, t)
            for i, line in enumerate(lines) for kind, n in (("plain", PLAIN), ("tag", tagged)) for t in range(n)]
    with ThreadPoolExecutor(6) as pool:
        takes = list(pool.map(lambda j: speak(client, j[1], lang, voice, j[3]), jobs))
        wav, marks = reel(takes)
        secs = marks[-1][1] + GAP
        say(f"{len(takes)} takes, {secs:.0f} s of audio, {len(targets)} language(s): "
            f"about Rs {secs * len(targets) * RUPEES_PER_MINUTE / 60:.0f} for the dub if it is not saved already")
        dubs = {t: cut(d, marks) for t, d in dubbed(client, wav, lang, targets).items()}

        def one(job):
            t, k = job
            i, _, _, take = jobs[k]
            emo, words = split_tag(lines[i])
            plain = [n for n, j in enumerate(jobs) if j[0] == i and j[2] == "plain"]
            heard = client.stt(dubs[t][k], t)["transcript"]
            same = client.decide(json.dumps({"original": words, "dubbed": heard}, ensure_ascii=False), SAME)["same"]["noul"]
            before = compare(emo, takes[k], [takes[n] for n in plain])
            after = compare(emo, dubs[t][k], [dubs[t][n] for n in plain])
            return {"line": lines[i], "from": lang, "to": t, "voice": voice, "take": take, "heard": heard, "same_meaning_p": same,
                    "before": before, "after": after, "outcome": outcome(emo, before, after),
                    "clips": {"original": takes[k], "dub": dubs[t][k], "dub_untagged": dubs[t][plain[0]]},
                    "plain_dubs": [dubs[t][n] for n in plain]}
        return list(pool.map(one, [(t, k) for t in targets for k, j in enumerate(jobs) if j[2] == "tag"]))


def describe(rows):
    out = []
    for r in rows:
        d = (r["after"] or {}).get("deltas", {})
        out.append(f"{r['to']}  {r['outcome'].upper()}{'' if r['same_meaning_p'] >= SURE else ', AND CHECK THE WORDS'}\n   {r['line']}\n   heard in the dub: {r['heard']}\n"
                   f"   against the untagged takes in the dub: loudness {d.get('loudness_db')} dB, voiced share {d.get('voiced_ratio')}, "
                   f"pitch {d.get('pitch_pct')}%")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="Dub tagged lines and check that the delivery survives.")
    p.add_argument("line", nargs="?")
    p.add_argument("-f", "--file", help="text file with one tagged line per row")
    p.add_argument("--lang", default="en", choices=sorted(C.LANGUAGES))
    p.add_argument("--to", nargs="+", default=["hi"], choices=sorted(C.LANGUAGES))
    p.add_argument("--voice", default=C.HI_SOFT)
    a = p.parse_args(argv)
    lines = [s for s in Path(a.file).read_text(encoding="utf-8").splitlines() if s.strip()] if a.file else [a.line or ""]
    try:
        for s in lines:
            split_tag(s)
    except ValueError as e:
        p.error(str(e))
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    rows = check(Sarvam(), lines, C.LANGUAGES[a.lang][0], [C.LANGUAGES[t][0] for t in a.to], a.voice)
    print(describe(rows))
    for n, r in enumerate(rows):
        for k, wav in r["clips"].items():
            (FOLDER / f"last_{n}_{r['to']}_{k}.wav").write_bytes(wav)
    print(f"Clips: {FOLDER}, files starting with last_")


if __name__ == "__main__":
    main()
