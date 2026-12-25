"""Does the emotion check hold up on lines it was not tuned on?

    python harness/noise_eval.py          # clips are cached in runs/noise, so a rerun is free

Short lines vary more than long ones, so the cutoffs use the "tuning" lines below as well as the main
run's untagged takes. The "held_out" lines only score the result: how often does a tagged take pass,
and how often does the same line with NO tag pass? Writes harness/noise.json and docs/noise_eval.json.
"""
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audio  # noqa: E402
import noise as N  # noqa: E402
from sarvam import save_json  # noqa: E402

ROOT = HERE.parent
SOFT, EN, HI = "roopa_hi_narration", "aparna_en_companion", "roopa_hi_companion"
TUNING = [
    ("angry", "en-IN", "I told you to keep quiet!"), ("sad", "en-IN", "I really thought we had a chance on 3 November."),
    ("happy", "en-IN", "We won the final!"), ("angry", "hi-IN", "तुमने दरवाज़ा खुला क्यों छोड़ा?"),
    ("sad", "hi-IN", "मुझे माफ़ कर दो, मैं भूल गई थी।")]
HELD_OUT = [
    ("whisper", "en-IN", "They are still in the kitchen."), ("whisper", "hi-IN", "वे अभी भी रसोई में हैं।"),
    ("happy", "en-IN", "My sister is coming home today!"), ("happy", "hi-IN", "आज मेरी बहन घर आ रही है!"),
    ("angry", "en-IN", "You broke it and said nothing!"), ("angry", "hi-IN", "तुमने इसे तोड़ा और कुछ नहीं कहा!"),
    ("sad", "en-IN", "The house feels empty without her."), ("sad", "hi-IN", "उसके बिना घर खाली लगता है।"),
    ("shout", "en-IN", "Close the gate before the dog gets out!"), ("shout", "hi-IN", "कुत्ता भाग जाएगा, गेट बंद करो!")]
TAKES = 4


def one_twin(emo, f, b):
    """The first version of this check, kept for comparison: fixed limits against ONE untagged take."""
    a, c = N.vector(f), N.vector(b)
    loud, voiced = a[0] - c[0], a[1] - c[1]
    time_, pitch, move = (math.exp(x) - 1 if not math.isnan(x) else 0 for x in a[2:] - c[2:])
    return bool({"whisper": loud <= -3 or voiced <= -0.15, "shout": loud >= 2 or pitch >= 0.10,
                 "angry": loud >= 1.5 or move >= 0.15, "happy": pitch >= 0.05 or move >= 0.15,
                 "sad": time_ >= 0.08 or pitch <= -0.05}[emo])


def clips(client, name, lines, voices):
    """{(line, voice, tagged?): [features of each take]}"""
    folder = ROOT / "runs" / "noise"
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [(i, v, kind, t) for i in range(len(lines)) for v in voices[lines[i][1]] for kind in ("tag", "plain") for t in range(TAKES)]

    def go(job):
        i, v, kind, t = job
        emo, lang, text = lines[i]
        f = folder / f"{name}_{i}_{v}_{kind}_{t}.wav"
        if not f.exists():
            f.write_bytes(client.tts(f"<{emo}> {text}" if kind == "tag" else text, lang, v)["wav"])
        return audio.features(f.read_bytes())
    with ThreadPoolExecutor(8) as pool:
        got = dict(zip(jobs, pool.map(go, jobs)))
    out = {}
    for (i, v, kind, _), f in got.items():
        out.setdefault((i, v, kind), []).append(f)
    return out


def main():
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    t0, client = time.time(), Sarvam()
    tune = clips(client, "tuning", TUNING, {"en-IN": [SOFT, EN], "hi-IN": [SOFT, EN]})
    cut = N.main("day1", [g for (_, _, kind), g in tune.items() if kind == "plain"])
    held = clips(client, "heldout", HELD_OUT, {"en-IN": [SOFT, EN], "hi-IN": [SOFT, HI]})
    rows = []
    for i, v, kind in held:
        if kind == "plain":
            continue
        emo, lang, text = HELD_OUT[i]
        tag, plain = held[i, v, "tag"], held[i, v, "plain"]
        rows.append({"emotion": emo, "lang": lang, "voice": v, "text": text,
                     "tagged": [N.check(emo, f, plain, noise=cut) for f in tag],
                     "no_tag": [N.check(emo, plain[k], plain[:k] + plain[k + 1:], noise=cut) for k in range(TAKES)],
                     "no_tag_old_check": [one_twin(emo, x, y) for x in plain for y in plain if x is not y]})
    tot = {}
    for r in rows:
        for key in (r["emotion"], "all"):
            a = tot.setdefault(key, {"tagged_pass": 0, "tagged": 0, "no_tag_pass": 0, "no_tag": 0, "old_no_tag_pass": 0, "old_no_tag": 0})
            a["old_no_tag_pass"] += sum(r["no_tag_old_check"])
            a["old_no_tag"] += len(r["no_tag_old_check"])
            for kind in ("tagged", "no_tag"):
                a[kind + "_pass"] += sum(c["met"] for c in r[kind])
                a[kind] += len(r[kind])
    save_json(ROOT / "docs" / "noise_eval.json", {"summary": tot, "calibration": cut, "rows": rows})
    for r in rows:
        print(f"{r['emotion']:8}{r['lang']} {r['voice']:22} tagged {[c['strength'] for c in r['tagged']]} no tag {[c['strength'] for c in r['no_tag']]}")
    for k, a in tot.items():
        print(f"{k:8} tagged {a['tagged_pass']}/{a['tagged']}   no tag {a['no_tag_pass']}/{a['no_tag']}   no tag, old check {a['old_no_tag_pass']}/{a['old_no_tag']}")
    print(f"{time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
