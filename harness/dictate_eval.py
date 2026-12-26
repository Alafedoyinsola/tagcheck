"""Can Dictate tell a spoken stage direction from a spoken line?

    python harness/dictate_eval.py        # about a minute, writes docs/dictate_eval.json

Short scripts in tests/spoken_scripts.json are read out by three voices of Sarvam's latest TTS model.
Dictate gets the names in the script, as a user would give them with --names.
The instructions to Dictate were tuned on the "tuning" scripts; the "held_out" ones were written afterwards and scored once.
A line counts when its words are exact and its direction stands in brackets before it (or, for a line
without a direction, nothing does). These are clean, synthetic recordings; a phone in a noisy room is harder.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases as C  # noqa: E402
import dictate as DI  # noqa: E402
import textscore as T  # noqa: E402

ROOT = HERE.parent
CASES = json.loads((ROOT / "tests/spoken_scripts.json").read_text(encoding="utf-8"))
NOT = {"don't": "do not", "can't": "cannot", "i'm": "i am", "it's": "it is", "we're": "we are"}  # Dictate may write either
VOICES = ("roopa_hi_narration", "simran_hi_latenight", None)  # None: TagCheck's voice for the language


def words_of(text):
    text = text.lower().replace("\u2019", "'")
    for short, full in NOT.items():
        text = re.sub(rf"\b{short}\b", full, text)
    return T.normalize(text)


def score(case, script):
    """[(line, right?)]. Cuts the script at brackets and sentence ends."""
    got, cue = [], None
    for part in re.findall(r"\([^)]*\)|[^()\n.!?\u0964]+", script):
        if part[0] == "(":
            cue = part
        elif part.strip():
            got.append((cue, words_of(part)))
            cue = None
    out = []
    for want, line in case["want"]:
        hit = [c for c, words in got if words == words_of(line)]
        out.append((line, bool(hit) and (hit[0] is None if want is None else want.lower() in (hit[0] or "").lower())))
    return out


def main(parts=("tuning", "held_out")):
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    folder = ROOT / "runs/spoken"
    folder.mkdir(parents=True, exist_ok=True)

    def one(job):
        case, v = job
        code, own = C.LANGUAGES[case["lang"]][:2]
        wav, client = folder / f"{case['id']}_{v}.wav", Sarvam()
        if not wav.exists():
            wav.write_bytes(client.tts(case["say"], code, VOICES[v] or own)["wav"])
        out = DI.listen(client, wav, names=case.get("names", ()))
        return dict(id=case["id"], set=case["set"], voice=VOICES[v] or own, said=case["say"], score=score(case, out["script"]), **out)

    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(one, [(c, v) for c in CASES if c["set"] in parts for v in range(len(VOICES))]))
    for r in rows:
        print(f"{r['id']:16} {r['voice']:24} {sum(ok for _, ok in r['score'])}/{len(r['score'])}  added {r['added']}  invented {r['invented']}  left out {r['left_out']}  "
              + ("" if all(ok for _, ok in r["score"]) else repr(r["script"])))
    summary = {}
    for part in ("tuning", "held_out"):
        mine = [r for r in rows if r["set"] == part]
        flat = [ok for r in mine for _, ok in r["score"]]
        summary[part] = dict(scripts=len({r["id"] for r in mine}), recordings=len(mine), lines=len(flat), right=sum(flat),
                             languages=len({r["lang"] for r in mine}), invented_dropped=sum(len(r["invented"]) for r in mine),
                             words_added=sum(bool(r["added"]) for r in mine))
    print(json.dumps(summary, indent=1))
    (ROOT / "docs/dictate_eval.json").write_text(json.dumps(dict(summary=summary, rows=rows), ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:] or ("tuning", "held_out"))
