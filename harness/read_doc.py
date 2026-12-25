"""Read a script from a PDF, a photo or a Word file with Sarvam Document AI.

    python harness/read_doc.py scene.pdf
    python harness/read_doc.py page.jpg --lang hi --kind handwritten
    python harness/try_script.py -f page.jpg --lang hi --direct    # read, direct, speak, check

Document AI (Parse) returns blocks of text in reading order. A script page also
holds things nobody should hear, so this file turns the blocks into a script:
- page numbers, running headers and footers, and picture descriptions are left
  out, and each one is listed
- a speaker's name on its own line, as screenplays print it, becomes "NAME:"
- a two-column table (who | what) becomes "WHO: what"
- lines broken by the page width are joined again
Costs one Document AI page per page (at most 20 pages a file). Your file is
uploaded to Sarvam; nothing else is sent.
"""
import argparse
import html
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases as C  # noqa: E402

TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".tif": "image/tiff", ".tiff": "image/tiff",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
KINDS = ("printed", "handwritten", "mixed")
FURNITURE = {"header", "footer", "footnote", "page-number", "folio", "image", "image-caption", "photograph",
             "chart", "diagram", "advertisement", "formula"}
END = re.compile(r"[.!?\u0964:\"')\]]\s*$")
LABEL = re.compile(r"^[^\W\d_][\w .'\-\u0900-\u0D7F]{0,30}:(\s|$)")
WHO = {"speaker", "character", "role", "name", "who", "voice"}
WHAT = {"line", "lines", "dialogue", "text", "script", "words", "what"}
NAME_LINE = re.compile(r"^[A-Z][A-Z .'\-]{1,30}(\s*\([^()]*\))?$")


def is_doc(path):
    return Path(path).suffix.lower() in TYPES


def _plain(text):
    """Markdown and HTML leftovers out; *stage directions* stay."""
    text = html.unescape(re.sub(r"<br\s*/?>", "\n", text))
    text = re.sub(r"</?(?:b|i|u|em|strong|p|span|sup|sub)>", "", text)
    text = re.sub(r"\\([*_\[\]()#<>.!-])", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return re.sub(r"(?m)^\s*(?:#{1,6}|[-\u2022])\s+", "", text)


def _table(text):
    """Rows of a table block as lines: 'who | what' -> 'WHO: what'."""
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I):
        cells = [re.sub(r"\s+", " ", _plain(re.sub(r"<(?!/?(?:b|i|br)\b)[^>]+>", "", c))).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S | re.I)]
        if re.search(r"<th", row, re.I) and not re.search(r"<td", row, re.I):
            continue  # column titles
        if len(cells) == 2 and cells[0].lower() in WHO and cells[1].lower() in WHAT:
            continue
        cells = [c for c in cells if c]
        if len(cells) == 2 and len(cells[0]) <= 31:
            out.append(f"{cells[0].rstrip(':')}: {cells[1]}")
        elif cells:
            out.append(" ".join(cells))
    return out


def to_script(blocks):
    """Ordered blocks -> (script, left out). Each block: text, layout_tag."""
    lines, left_out = [], []
    for b in blocks:
        text = (b.get("text") or "").strip()
        if not text:
            continue
        tag = (b.get("layout_tag") or "").lower()
        if tag in FURNITURE or re.fullmatch(r"[\W_]*(?:page\s*)?\d{1,3}[\W_]*", text, re.I):
            left_out.append(text)
            continue
        fresh = True  # a new block never continues the line before, unless that line is a name
        for ln in _table(text) if re.search(r"<tr", text, re.I) else _plain(text).split("\n"):
            ln = re.sub(r"\s+", " ", ln).strip()
            if not ln:
                fresh = True  # a blank line ends the paragraph
                continue
            if NAME_LINE.match(ln):
                name, _, note = ln.partition("(")
                if lines and lines[-1] == f"{name.strip()}:":
                    lines.pop()  # Document AI can return a name as its own block and again in the next
                lines.append(f"{name.strip()}:" + (f" ({note}" if note else ""))
                fresh = False
                continue
            after_name = lines and re.fullmatch(r"[^:]{1,31}:(?:\s*\([^()]*\))?", lines[-1])
            wrapped = lines and not fresh and not END.search(lines[-1])
            after_direction = lines and not fresh and re.search(r"(?:^|:\s)\([^()]*\)$", lines[-1])
            if (after_name or wrapped or after_direction) and not LABEL.match(ln):
                lines[-1] += " " + ln
            else:
                lines.append(ln)
            fresh = False
    return "\n".join(lines), left_out


def read(client, path, lang="en", kind="printed"):
    path = Path(path)
    if not is_doc(path):
        raise SystemExit(f"{path.name}: use one of {', '.join(sorted(TYPES))}")
    res = client.parse_document(path.name, path.read_bytes(), TYPES[path.suffix.lower()], C.LANGUAGES[lang][0], kind)
    blocks, failed = [], []
    for doc in res["documents"]:
        for page in sorted(doc.get("pages") or [], key=lambda p: p["page_num"]):
            if page.get("status") not in (None, "completed", "succeeded", "success"):
                failed.append(page["page_num"])
            blocks += sorted(page.get("blocks") or [], key=lambda b: b["reading_order"])
    script, left_out = to_script(blocks)
    return {"script": script, "left_out": left_out, "failed_pages": failed, "status": res.get("status"),
            "pages": sum(d.get("page_count") or 0 for d in res["documents"]), "blocks": blocks}


def describe(out):
    rows = [f"left out: {t!r}" for t in out["left_out"]]
    if out["failed_pages"]:
        rows.append(f"WARNING: could not read page {', '.join(map(str, out['failed_pages']))}")
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--lang", default="en", choices=sorted(C.LANGUAGES), help="the document's main language")
    ap.add_argument("--kind", default="printed", choices=KINDS)
    ap.add_argument("--blocks", action="store_true", help="also print what Document AI returned")
    a = ap.parse_args(argv)
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(HERE.parent / ".env")
    t0 = time.time()
    out = read(Sarvam(), a.file, a.lang, a.kind)
    if a.blocks:
        for b in out["blocks"]:
            print(f"  [{b.get('layout_tag')}] {b.get('text')!r}")
    print("\n".join(describe(out) + ["", out["script"], ""]))
    print(f"{out['pages']} page(s) in {time.time() - t0:.0f}s. Check it against the page before you spend credits on audio.")
    return 0 if out["script"] and not out["failed_pages"] else 1


if __name__ == "__main__":
    sys.exit(main())
