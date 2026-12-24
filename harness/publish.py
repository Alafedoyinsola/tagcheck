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
        "<a href='https://github.com/Alafedoyinsola/tagcheck'>github.com/Alafedoyinsola/tagcheck</a>.</p>")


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
    print(f"Published {n} clips to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "latest")
