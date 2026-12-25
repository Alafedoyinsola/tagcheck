"""Read the pages in tests/pages with Document AI and compare with the exact script.

    python harness/read_eval.py        # 7 pages, writes docs/read_eval.json

The raw blocks are saved too, so the offline tests can replay them.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import read_doc as RD  # noqa: E402
import textscore as T  # noqa: E402

ROOT = HERE.parent
PAGES = ROOT / "tests/pages"


def main():
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    want = json.loads((PAGES / "expected.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(6) as pool:
        got = dict(zip(want, pool.map(lambda n: RD.read(Sarvam(), PAGES / n, want[n]["lang"], want[n]["kind"]), want)))
    rows = [{"page": n, "lang": want[n]["lang"], "cer": T.cer(want[n]["script"], g["script"]),
             "same_lines": g["script"] == want[n]["script"], "script": g["script"], "left_out": g["left_out"],
             "blocks": [{k: b.get(k) for k in ("text", "layout_tag", "reading_order")} for b in g["blocks"]]}
            for n, g in got.items()]
    for r in rows:
        print(f"{r['page']:16} {r['lang']}  CER {r['cer']}  identical: {r['same_lines']}  left out: {r['left_out']}")
    (ROOT / "docs/read_eval.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
