"""How well does Sarvam 105B direct? Runs the scripts in tests/direct_scripts.json.

    python harness/direct_eval.py           # about 3 minutes, writes docs/direct_eval.json

Each script lists the emotions a person would accept for given lines, and the
sound tags it should produce. The rule fixer is scored on the same lines.
The prompt was tuned on the "tuning" scripts. The "held_out" ones were written
afterwards and the prompt was not changed for them, so theirs is the fair score.
Answers vary from run to run even at temperature 0 (3-take totals ranged from 46
to 53 of 63), so the held-out scripts get 10 takes each. Four such
runs, two versions of the code, gave 161, 167, 167 and 171 of 210.
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import direct as D  # noqa: E402
import fix as F  # noqa: E402

ROOT = HERE.parent
SCRIPTS = json.loads((ROOT / "tests/direct_scripts.json").read_text(encoding="utf-8"))


def score(case, requests):
    """[(what was wanted, got it?)] for one list of requests."""
    out = []
    for start, accepted in case["want"]:
        req = next((r for r in requests if start in r), "")
        tag = req[1:req.index(">")] if req.startswith("<") else "none"
        # The line must also be free of the direction itself, or it would be read out.
        clean = re.sub(r"^<\w+>|\[[A-Z]+\]", " ", req).strip().startswith(start)
        out.append((f"{start}: {'/'.join(accepted)}", clean and tag in accepted))
    text = " ".join(requests)
    out += [(s, s in text) for s in case["sounds"]]
    return out


def main(takes={"tuning": 3, "held_out": 10}):
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    jobs = [(c, t) for c in SCRIPTS for t in range(takes[c["set"]])]
    def one(i):
        time.sleep(1.2 * i - (time.time() - t0) if 1.2 * i > time.time() - t0 else 0)  # the API allows 60 calls a minute
        return D.direct(Sarvam(), jobs[i][0]["script"])

    t0 = time.time()
    with ThreadPoolExecutor(8) as pool:
        outs = list(pool.map(one, range(len(jobs))))
    rows = []
    for (case, take), out in zip(jobs, outs):
        s = score(case, out["requests"])
        rows.append({"id": case["id"], "take": take, "source": out["source"], "rejected": out["rejected"],
                     "requests": out["requests"], "score": s})
        miss = [w for w, ok in s if not ok]
        print(f"{case['id']:14} {out['source']:12} rejected {len(out['rejected'])}  "
              f"{sum(ok for _, ok in s)}/{len(s)}" + (f"  missed: {miss}" if miss else ""))
    summary = {"takes": takes}
    for part in ("tuning", "held_out"):
        ids = {c["id"] for c in SCRIPTS if c["set"] == part}
        mine = [r for r in rows if r["id"] in ids]
        flat = [ok for r in mine for _, ok in r["score"]]
        rules = [ok for c in SCRIPTS if c["id"] in ids for _, ok in score(c, F.fix(c["script"])["requests"])]
        summary[part] = {"scripts": len(ids), "runs": len(mine), "cues_hit": sum(flat), "cues": len(flat),
                         "rules_hit": sum(rules), "rules_cues": len(rules),
                         "asked_again": sum(bool(r["rejected"]) for r in mine),
                         "fell_back": sum(r["source"] == "rules" for r in mine)}
    print(json.dumps(summary, indent=1))
    (ROOT / "docs/direct_eval.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
