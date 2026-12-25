"""Is a tagged take really different, or is that just how much the voice varies?

The same line, spoken twice with no tag, never sounds quite the same. So a tagged take is
compared with SEVERAL untagged takes of the same line, and it only counts when it moves the
expected way by more than untagged takes do.

    python harness/noise_eval.py      # measure the variation, write noise.json, score it on new lines

- Each change is measured in units of the normal take-to-take variation (standard deviation).
- The cutoff for each emotion is set so that at most 5% of untagged takes would pass it.
- More tries mean more chances to pass by luck, so with N tries the limit per take is 5% / N.
"""
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FILE = HERE / "noise.json"
FALSE_PASS = 0.05
MAX_TRIES = 4
MEASURES = ("loudness", "voiced", "time", "pitch", "movement")
# Which way each emotion should move the voice. The last three have no agreed direction: any change counts.
RULES = {
    "whisper": ({"loudness": -1, "voiced": -1}, "quieter or breathier"),
    "shout": ({"loudness": 1, "pitch": 1}, "louder or higher"),
    "angry": ({"loudness": 1, "pitch": 1, "movement": 1}, "louder, higher or more pitch movement"),
    "happy": ({"pitch": 1, "movement": 1}, "higher or more pitch movement"),
    "sad": ({"loudness": -1, "time": 1, "pitch": -1}, "quieter, slower or lower"),
}
ANY = ({"loudness": 0, "time": 0, "pitch": 0, "movement": 0}, "any clear change in loudness, pace or pitch")


def rule(emo):
    return RULES.get(emo, ANY)


def vector(f):
    """Loudness in dB, voiced share, and logs of time, pitch and pitch movement (so changes are ratios)."""
    def log(v):
        return math.log(v) if v else math.nan
    return np.array([f["loudness_db"], f["voiced_ratio"], log(f["speech_s"]), log(f.get("pitch_hz")),
                     log(f.get("pitch_spread_hz"))])


def strength(emo, take, plain, sd):
    """The largest move in an expected direction, in units of normal variation. The square root
    allows for the average of a few plain takes being uncertain too."""
    if len(plain) < 2:
        return None
    base = np.array([vector(p) for p in plain])
    with np.errstate(invalid="ignore"):
        z = (vector(take) - np.nanmean(base, axis=0)) / (np.array(sd) * math.sqrt(1 + 1 / len(plain)))
    got = [abs(z[MEASURES.index(m)]) if way == 0 else way * z[MEASURES.index(m)] for m, way in rule(emo)[0].items()]
    got = [g for g in got if not math.isnan(g)]
    return float(max(got)) if got else None


def measure(groups):
    """groups: one list of untagged takes per line. Returns the variation and the cutoffs."""
    vecs = [np.array([vector(f) for f in g]) for g in groups]
    dof = sum(len(v) - 1 for v in vecs)
    sd = np.sqrt(np.nansum(np.concatenate([(v - np.nanmean(v, axis=0)) ** 2 for v in vecs]), axis=0) / dof)
    cut = {}
    for emo in [*RULES, "other"]:
        s = sorted(plain_strengths(emo, groups, sd))
        cut[emo] = [round(float(np.quantile(s, 1 - FALSE_PASS / n, method="higher")), 2) for n in range(1, MAX_TRIES + 1)]
    return {"lines": len(groups), "plain_takes": sum(map(len, groups)), "sd": [round(float(x), 4) for x in sd], "cutoffs": cut}


def plain_strengths(emo, groups, sd):
    """Score every untagged take as if it were tagged, against the other takes of its line."""
    out = [strength(emo, g[i], g[:i] + g[i + 1:], sd) for g in groups for i in range(len(g))]
    return [s for s in out if s is not None]


def load():
    return json.loads(FILE.read_text(encoding="utf-8"))


def check(emo, take, plain, tries=1, noise=None):
    """Did the tag change the delivery? None if there is too little to compare."""
    plain = [p for p in plain if p]
    noise = noise or load()
    s = strength(emo, take, plain, noise["sd"]) if take else None
    if s is None:
        return None
    if tries > MAX_TRIES:
        raise ValueError(f"cutoffs cover up to {MAX_TRIES} tries")
    cut = noise["cutoffs"][emo if emo in RULES else "other"][tries - 1]
    t, b = vector(take), np.nanmean([vector(p) for p in plain], axis=0)
    d = t - b

    def pct(x):
        return None if math.isnan(x) else round(100 * (math.exp(x) - 1), 1)
    return {"expected": rule(emo)[1], "met": bool(s > cut), "strength": round(s, 2), "cutoff": cut,
            "plain_takes": len(plain), "tries": tries,
            "deltas": {"loudness_db": round(float(d[0]), 2), "voiced_ratio": round(float(d[1]), 3), "speech_time_pct": pct(d[2]),
                       "pitch_pct": pct(d[3]), "pitch_spread_pct": pct(d[4])}}


def main(name="day1", extra=()):
    res = json.loads((HERE.parent / "runs" / name / "results.json").read_text(encoding="utf-8"))["results"]
    groups = [[t["first_sentence_audio"] for t in r["takes"] if t.get("first_sentence_audio")]
              for r in res.values() if r["case"]["group"] == "baseline"]
    groups = [g for g in groups if len(g) >= 4] + list(extra)
    out = measure(groups)
    FILE.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out))
    return out
