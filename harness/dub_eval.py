"""Do whispers and shouts survive Sarvam's Dubbing API?

    python harness/dub_eval.py       # a few minutes the first time, then free; writes docs/dub_eval.json

12 lines, 2 tagged takes each: English into Hindi and Tamil with two voices, Hindi into English with one.
The limits come from noise.json and were set before this test, on takes that were never dubbed. So the
untagged dubs are scored too: if they "passed" often, the check would not work on dubbed audio.
The breathiness check and Prism's limit of 0.8 were added after seeing the first results.
Prism is tested the same way: it also sees each dub next to the wrong line, and should say no.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cases as C  # noqa: E402
import dub as DB  # noqa: E402
from sarvam import save_json  # noqa: E402

ROOT = HERE.parent
SETS = [
    ("en-IN", ["hi-IN", "ta-IN"], C.HI_SOFT, [
        "<whisper> The key is under the blue flowerpot.", "<whisper> Don't move, the snake is right behind you.",
        "<shout> Get off the road, a truck is coming!", "<shout> We won the match, come outside!"]),
    ("en-IN", ["hi-IN", "ta-IN"], C.EN, [
        "<whisper> I think someone is reading my letters.", "<whisper> Wait until the guard goes home.",
        "<shout> Bring the ladder, the cat is stuck!", "<shout> Stop the bus, my bag is inside!"]),
    ("hi-IN", ["en-IN"], C.HI_SOFT, [
        "<whisper> दादी सो रही हैं, धीरे चलो।", "<whisper> यह बात किसी को मत बताना।",
        "<shout> जल्दी करो, ट्रेन छूट रही है!", "<shout> पानी बंद करो, रसोई भर गई है!"]),
]


def main():
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    client = Sarvam()
    with ThreadPoolExecutor(3) as pool:
        rows = [r for part in pool.map(lambda s: DB.check(client, s[3], s[0], s[1], s[2], tagged=2), SETS) for r in part]
    clips = ROOT / "runs/dub/eval"
    clips.mkdir(parents=True, exist_ok=True)
    false = [0, 0]
    for n, r in enumerate(rows):
        r["emotion"] = DB.split_tag(r["line"])[0]
        plain = r.pop("plain_dubs")
        if r["take"] == 0:  # the same untagged dubs serve both takes: count them once
            r["untagged_pass"] = [bool(DB.compare(r["emotion"], plain[k], plain[:k] + plain[k + 1:])["met"]) for k in range(len(plain))]
            false = [false[0] + sum(r["untagged_pass"]), false[1] + len(plain)]
        for k, wav in r.pop("clips").items():
            (clips / f"{n}_{k}.wav").write_bytes(wav)

    def wrong(n):
        r = rows[n]
        other = next(DB.split_tag(o["line"])[1] for o in rows[n + 1:] + rows if o["from"] == r["from"] and o["line"] != r["line"])
        return client.decide(json.dumps({"original": other, "dubbed": r["heard"]}, ensure_ascii=False), DB.SAME)["same"]["noul"]
    with ThreadPoolExecutor(8) as pool:
        for r, p in zip(rows, pool.map(wrong, range(len(rows)))):
            r["wrong_line_p"] = p

    def count(rs):
        had = [r for r in rs if r["before"]["met"]]
        return {"takes": len(rs), "worked_before": len(had), "kept": sum(r["after"]["met"] for r in had),
                "check_words": sum(r["same_meaning_p"] < DB.SURE for r in rs)}
    whispers = [r for r in rows if r["emotion"] == "whisper" and DB.breathy(r["before"])]
    pairs = sorted({(r["from"], r["to"]) for r in rows})
    out = {"all": count(rows), "emotion": {e: count([r for r in rows if r["emotion"] == e]) for e in ("whisper", "shout")},
           "pair": {f"{a} to {b}": count([r for r in rows if (r["from"], r["to"]) == (a, b)]) for a, b in pairs},
           "breathy": {"before": len(whispers), "after": sum(DB.breathy(r["after"]) for r in whispers)},
           "untagged_dubs": {"passed": false[0], "takes": false[1]},
           "wrong_line_accepted": sum(r["wrong_line_p"] >= DB.SURE for r in rows), "lines": sum(len(s[3]) for s in SETS)}
    save_json(ROOT / "docs/dub_eval.json", {"summary": out, "rows": rows})
    for r in rows:
        print(f"{r['to']} {r['outcome']:32} {r['before']['strength']:6} -> {r['after']['strength']:6} (limit {r['after']['cutoff']})  "
              f"same {r['same_meaning_p']:.2f} wrong {r['wrong_line_p']:.2f}  {r['line']} | {r['heard']}")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
