"""Offline tests for the CI checker. Run: python tests/test_ci.py"""
import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))

import ci  # noqa: E402


def run(args, github=False):
    old, out = os.environ.get("GITHUB_ACTIONS"), io.StringIO()
    os.environ["GITHUB_ACTIONS"] = "true" if github else "false"
    try:
        with contextlib.redirect_stdout(out):
            code = ci.main([str(a) for a in args])
    finally:
        os.environ.pop("GITHUB_ACTIONS") if old is None else os.environ.update(GITHUB_ACTIONS=old)
    return code, out.getvalue()


def test_examples():
    assert run([ROOT / "examples/good.txt"]) == (0, "1 file(s) checked: 0 error(s), 0 warning(s)\n")
    code, out = run([ROOT / "examples/bad.txt"])
    assert code == 1
    for line in (1, 2, 3):
        assert f"bad.txt:{line}:" in out, out


def test_each_line_is_its_own_request():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "long.txt"
        p.write_text("\n\n".join(["This is a plain line that is fine."] * 40), encoding="utf-8")
        assert run([p])[0] == 0
        p.write_text("word " * 120, encoding="utf-8")
        assert run([p])[0] == 1


def test_github_annotations_point_at_the_line():
    _, out = run([ROOT / "examples/bad.txt"], github=True)
    first = out.splitlines()[0]
    assert first.startswith("::error file=") and ",line=1,col=1," in first, first
    assert ci._prop("a:b,c%\n") == "a%3Ab%2Cc%25%0A"


def test_missing_file_fails_and_patterns_work():
    assert run([ROOT / "examples/nothing-here*.txt"])[0] == 1
    assert ci.expand([str(ROOT / "examples/*.txt"), str(ROOT / "examples/good.txt")])[1] == []
    assert len(ci.expand([str(ROOT / "examples/*.txt"), str(ROOT / "examples/good.txt")])[0]) == 2


def test_byte_order_mark_is_ignored():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "bom.txt"
        p.write_text("(whispering) Hello.", encoding="utf-8-sig")
        assert ci.check(p)[0][:2] == (1, 1)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok    {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {name}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
