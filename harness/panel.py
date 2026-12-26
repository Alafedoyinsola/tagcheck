"""A second opinion on the stage directions: three models label the script, and the majority wins.

    python harness/panel.py "(softly) Someone is coming. (clears throat) Good evening."
    python harness/try_script.py -f script.txt --panel

Sarvam 105B is joined by two open-weight models from Sarvam's Token Factory, same key, same prompt,
same checks. They were chosen as the two cheapest per output token that got every tuning script right
in director_eval.py, not by their score on the held-out scripts.
Where the three do not agree on a line's emotion, the line is listed, so a person knows where to look.
"""
import argparse
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import direct as D  # noqa: E402

MODELS = ("sarvam-105b", "glm5.3-flash", "deepseekv4.1-flash-1214")


def vote(ballots):
    """One list of labels per model -> one list. Without a majority, the first model's label stays."""
    out = []
    for labels in zip(*ballots):
        row = dict(labels[0])
        for field in ("emotion", "sound"):
            top, n = Counter(x[field] for x in labels).most_common(1)[0]
            row[field] = top if n > len(labels) / 2 else labels[0][field]
        row["votes"] = [x["emotion"] for x in labels]
        row["cue"] = next((x["cue"] for x in labels if x["emotion"] == row["emotion"] and x["cue"]), row["cue"])
        out.append(row)
    return out


def combine(script, outs):
    """The models' separate answers -> one answer in the shape direct.direct() returns."""
    ballots = [o["labels"] for o in outs if o["labels"]]
    if not ballots:
        return dict(outs[0], split=[])
    units, trailing = D.cut(script)
    labels = vote(ballots)
    rejected = [p for o in outs for p in o["rejected"]]
    out = D.result(units, trailing, {"lines": labels}, rejected, "panel")
    return dict(out, split=[{"line": u["text"], "votes": p["votes"], "kept": p["emotion"]}
                            for u, p in zip(units, labels) if len(set(p["votes"])) > 1])


def direct(client, script, models=MODELS):
    def ask(model):
        try:
            return D.direct(client, script, model=model)
        except Exception as e:  # one model being down must not stop the other two
            return {"labels": [], "rejected": [[f"{model} did not answer: {str(e)[:120]}"]]}

    with ThreadPoolExecutor(len(models)) as pool:
        outs = list(pool.map(ask, models))
    if not any(o["labels"] for o in outs):
        return dict(D.direct(client, script), split=[])
    return combine(script, outs)


def describe(out):
    return D.describe(out) + [f"LOOK HERE, the models disagree ({' / '.join(s['votes'])}), kept {s['kept']}: {s['line']}" for s in out["split"]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("text")
    a = ap.parse_args(argv)
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(HERE.parent / ".env")
    out = direct(Sarvam(), a.text)
    print("\n".join(describe(out)))
    print(f"\n{len(out['requests'])} request(s):")
    for i, r in enumerate(out["requests"], 1):
        print(f"  {i}. {r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
