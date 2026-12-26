"""Which model reads stage directions best? The same scripts, prompt and checks as direct_eval.py,
run through Sarvam 105B and five open-weight models on Sarvam's Token Factory.

    python harness/director_eval.py       # about 8 minutes, writes docs/director_eval.json
    python harness/director_eval.py --again   # score the saved answers again, free

The prompt was tuned with Sarvam 105B on the "tuning" scripts, which gives it a home advantage there.
Nothing was tuned on the "held_out" scripts. The panel (see panel.py) was picked on the tuning scripts only.
"""
import itertools
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import direct as D  # noqa: E402
import direct_eval as DE  # noqa: E402
import panel as PN  # noqa: E402

ROOT = HERE.parent
MODELS = {"sarvam-105b": "Sarvam 105B", "glm5.3": "GLM-5.3", "glm5.3-flash": "GLM-5.3 Flash", "gemma4": "Gemma 4 31B",
          "qwen38-27b": "Qwen 3.8 27B", "deepseekv4.1-flash-1214": "DeepSeek V4.1 Flash"}
TAKES = {"tuning": 2, "held_out": 3}
RAW = ROOT / "runs/director/raw.json"


def collect():
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    jobs = [(c, t, m) for t in range(max(TAKES.values())) for c in DE.SCRIPTS if t < TAKES[c["set"]] for m in MODELS]
    t0 = time.time()

    def one(i):
        case, take, model = jobs[i]
        time.sleep(max(0, 1.4 * i - (time.time() - t0)))  # the API allows 60 calls a minute, and some need a second look
        s = time.time()
        try:
            out = D.direct(Sarvam(), case["script"], model=model)
        except Exception as e:  # one failed call must not lose the run; it scores as a miss
            return dict(id=case["id"], take=take, model=model, error=str(e)[:200])
        return dict(id=case["id"], take=take, model=model, source=out["source"], labels=out["labels"], requests=out["requests"],
                    asked_again=len(out["rejected"]), seconds=round(time.time() - s, 1))

    with ThreadPoolExecutor(16) as pool:
        rows = list(pool.map(one, range(len(jobs))))
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def summarise(rows):
    by = {c["id"]: c for c in DE.SCRIPTS}
    lines = {}
    for part, m in itertools.product(TAKES, MODELS):
        mine = [r for r in rows if r["model"] == m and by[r["id"]]["set"] == part]
        flat = [ok for r in mine for _, ok in DE.score(by[r["id"]], r.get("requests", []))]
        t = sorted(r["seconds"] for r in mine if "seconds" in r)
        lines.setdefault(m, dict(name=MODELS[m]))[part] = dict(right=sum(flat), cues=len(flat), seconds=t[len(t) // 2] if t else None,
                                                               errors=sum("error" in r for r in mine))
    # The panel is worked out from the same answers, so it is compared on equal terms.
    got = {(r["id"], r["take"], r["model"]): r for r in rows}
    panel = {}
    for part in TAKES:
        flat, flagged, agreed = [], [], []
        for c, t in itertools.product((c for c in DE.SCRIPTS if c["set"] == part), range(TAKES[part])):
            out = PN.combine(c["script"], [{"labels": [], "rejected": [], **got[c["id"], t, m]} | {"rejected": []} for m in PN.MODELS])
            split = [s["line"] for s in out["split"]]
            for want, ok in DE.score(c, out["requests"]):
                flat.append(ok)
                if want[0] != "[":  # a sound is not a line
                    start = want.rsplit(":", 1)[0]
                    (flagged if any(start in s for s in split) else agreed).append(ok)
        panel[part] = dict(right=sum(flat), cues=len(flat), flagged=len(flagged), flagged_right=sum(flagged),
                           agreed=len(agreed), agreed_right=sum(agreed))
    return dict(takes=TAKES, scripts={p: sum(c["set"] == p for c in DE.SCRIPTS) for p in TAKES}, panel_models=PN.MODELS, models=lines, panel=panel)


if __name__ == "__main__":
    rows = json.loads(RAW.read_text(encoding="utf-8")) if "--again" in sys.argv else collect()
    out = summarise(rows)
    print(json.dumps(out, indent=1))
    (ROOT / "docs/director_eval.json").write_text(json.dumps(dict(summary=out, rows=rows), ensure_ascii=False, indent=1), encoding="utf-8")
