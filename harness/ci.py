"""Check voice scripts in CI, and point at the exact line in GitHub.

    python harness/ci.py scripts/*.txt

One line is one TTS request. Empty lines are skipped. Exits with 1 if any line has an
error; warnings are shown but do not fail the build. No API key, no packages.
"""
import argparse
import glob
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import lint as L  # noqa: E402


def expand(patterns):
    """Files for the patterns, in order, each once. A pattern that matches nothing is returned separately."""
    files, missing = [], []
    for p in patterns:
        hits = sorted(f for f in glob.glob(p, recursive=True) if os.path.isfile(f))
        files += [h for h in hits if h not in files]
        missing += [] if hits else [p]
    return files, missing


def check(path):
    """[(line number, column, finding)] for one file."""
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    return [(n, f["start"] + 1, f) for n, line in enumerate(lines, 1) if line.strip() for f in L.lint(line)]


def _data(s):
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _prop(s):
    return _data(s).replace(":", "%3A").replace(",", "%2C")


def annotation(path, line, col, f):
    kind = {"error": "error", "warning": "warning"}.get(f["level"], "notice")
    where = f"file={_prop(Path(path).as_posix())},line={line},col={col},title={_prop('TagCheck ' + f['rule'])}"
    return f"::{kind} {where}::{_data(f['message'])}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+", help="script files or patterns, one request per line")
    a = ap.parse_args(argv)
    files, missing = expand(a.files)
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    errors = warnings = 0
    for path in files:
        for line, col, f in check(path):
            errors += f["level"] == "error"
            warnings += f["level"] != "error"
            print(annotation(path, line, col, f) if github
                  else f"{path}:{line}:{col}: {f['level']}: {f['message']}")
    for p in missing:
        print(f"{'::error::' if github else 'error: '}No file matches {_data(p)}")
    print(f"{len(files)} file(s) checked: {errors} error(s), {warnings} warning(s)")
    return 1 if errors or missing else 0


if __name__ == "__main__":
    sys.exit(main())
