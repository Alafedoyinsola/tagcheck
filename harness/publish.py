"""Copy a run into docs/ for GitHub Pages: the report as index.html, clips as MP3.

    python harness/publish.py day1

Only the report, the scores and the clips are published: no key, and no model id
(results never contain it).
"""
import copy
import io
import json
import sys
from pathlib import Path

import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report  # noqa: E402

ROOT = HERE.parent
NOTE = ("<p class=sub><b>All voices on this page are AI-generated</b> by Sarvam's latest TTS model, "
        "from test lines we wrote (or Sarvam Translate wrote). Code: "
        "<a href='https://github.com/Alafedoyinsola/tagcheck'>github.com/Alafedoyinsola/tagcheck</a>. "
        "<b><a href='demo.html'>See one messy script fixed and re-tested &rarr;</a></b></p>")
DEMOS = [("try-demo-before", "1. As written", "Sent in one request, exactly as typed."),
         ("try-demo-after", "2. Fixed by TagCheck", "Same script after fix.py, default English voice."),
         ("try-demo-after-soft", "3. Fixed, with a soft voice", "Same fixed requests, voice roopa_hi_narration "
          "(best whisperer in the voice sweep).")]


def _mp3(src, dst):
    if not dst.exists():
        data, sr = sf.read(src, dtype="float32")
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="MP3")
        dst.write_bytes(buf.getvalue())


def publish_demo(out):
    E = report.E
    color = {"pass": "#1f7a4d", "check": "#a86b00", "error": "#b3261e"}
    (out / "audio" / "demo").mkdir(parents=True, exist_ok=True)
    blocks, script = [], ""
    for name, title, intro in DEMOS:
        run = ROOT / "runs" / name
        if not (run / "results.json").exists():
            continue
        res = json.loads((run / "results.json").read_text(encoding="utf-8"))
        script = res["script"]

        def clip(rec, label):
            f = (rec or {}).get("wav_file")
            if not f:
                return ""
            dst = out / "audio" / "demo" / (name + "_" + Path(f).stem + ".mp3")
            _mp3(run / f, dst)
            return f"<div><small>{label}</small><br><audio controls preload=none src='audio/demo/{E(dst.name)}'></audio></div>"

        trs = "".join(
            f"<tr><td><code>{E(r['request'])}</code><div class=heard>heard: {E(r['take']['stt']['transcript'])}</div></td>"
            f"<td><span class=badge style='background:{color[r['verdict']]}'>{E(r['verdict'])}</span><br><small>{E(r['why'])}</small></td>"
            f"<td>{clip(r['take'], 'tagged')}{clip(r['untagged'], 'untagged twin')}</td></tr>"
            for r in res["requests"])
        passed = sum(r["verdict"] == "pass" for r in res["requests"])
        blocks.append(f"<h2>{E(title)}: {passed} of {len(res['requests'])} pass</h2><p>{E(intro)}</p>"
                      f"<table><tr><th>Sent / heard</th><th>Verdict</th><th>Listen</th></tr>{trs}</table>")
    if not blocks:
        return
    doc = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>TagCheck: one script, fixed</title><style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#1d1d1f}}
table{{border-collapse:collapse;width:100%;margin-bottom:2rem}} td,th{{border-bottom:1px solid #e3e3e3;padding:.5rem;vertical-align:top;text-align:left}} th{{background:#f6f6f6}}
.badge{{color:#fff;border-radius:4px;padding:.1rem .5rem;font-weight:600}} .heard{{color:#555}} small{{color:#555}} audio{{width:230px}}
code{{white-space:pre-wrap}}</style></head><body>
<p><a href="./">&larr; Full TagCheck report</a></p><h1>One script, fixed and re-tested</h1>
<p><b>All voices on this page are AI-generated</b> by Sarvam's latest TTS model. This is <code>python harness/try_script.py</code>:
it fixes the script, speaks every request, has Saaras listen back, checks with Sarvam Prism that no tag was read aloud, and compares each
emotion request with the same words untagged.</p><p>The script:</p><p><code>{E(script)}</code></p>
{''.join(blocks)}
<p><small>"pass" = Saaras heard the words (numbers may come back as words), no tag was read aloud, and the emotion tag changed the delivery
against the untagged twin. One take each, and the checks are heuristics: listen to the clips.</small></p></body></html>"""
    (out / "demo.html").write_text(doc, encoding="utf-8")
    print("Published demo.html")


def main(name):
    run = ROOT / "runs" / name
    res = json.loads((run / "results.json").read_text(encoding="utf-8"))
    out = ROOT / "docs"
    (out / "audio").mkdir(parents=True, exist_ok=True)
    pub = copy.deepcopy(res)
    n = 0
    for r in pub["results"].values():
        for t in r["takes"]:
            f = t.get("wav_file")
            if not f:
                continue
            src = run / f
            mp3 = out / "audio" / (Path(f).stem + ".mp3")
            if not mp3.exists():
                data, sr = sf.read(src, dtype="float32")
                buf = io.BytesIO()
                sf.write(buf, data, sr, format="MP3")
                mp3.write_bytes(buf.getvalue())
            t["wav_file"] = "audio/" + mp3.name
            n += 1
    (out / "results.json").write_text(json.dumps(pub, ensure_ascii=False, indent=1), encoding="utf-8")
    report.write(pub, out, "index.html", NOTE)
    (out / ".nojekyll").write_text("")
    publish_demo(out)
    print(f"Published {n} clips to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "latest")
