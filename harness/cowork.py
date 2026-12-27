"""TagCheck as a skill for Sarvam Cowork, and a check of what Cowork writes with it.

    python harness/cowork.py skill                      # write cowork/SKILL.md from the checker's own rules
    python harness/cowork.py task                       # the prompt for the test: 6 short briefs
    python harness/cowork.py check cowork/replies/*.md     # check Cowork's saved replies, no key

The checker finds problems after a script is written. The skill tells Cowork the
same rules before it writes. Cowork has no public API, so a person adds the skill
in Cowork > Skills, pastes the task into a chat and saves the reply as it came.

One line of a script is one request. A script only counts as ready if the checker
finds nothing in it and it has every tag its brief needs, so a script cannot pass
by leaving the emotion out. This checks the writing, not the audio.
"""
import argparse
import glob
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import lint as L  # noqa: E402

ROOT = HERE.parent
SKILL = ROOT / "cowork" / "SKILL.md"
BRIEFS = ROOT / "tests" / "cowork" / "briefs.json"
NAME = "tagcheck-voice-script"
DESCRIPTION = "Write or fix a script for Sarvam's latest TTS model so that no tag or direction is read aloud."
HEAD = re.compile(r"^\W*script\s*:?\s*([a-z]+)\W*$", re.I)


def skill_text():
    """The skill, built from lint.py, so the advice and the checker cannot drift apart."""
    emotions = ", ".join(f"<{e}>" for e in sorted(L.EMOTIONS))
    sounds = ", ".join(f"[{s}]" for s in sorted(L.SOUNDS))
    rules = [
        ("Put one sentence on each line. Each line is sent on its own.", "whisper_fade"),
        ("Start a line with an emotion tag when it needs one, and repeat the tag on the next line if the emotion goes on.", "emotion_fade"),
        (f"The only emotion tags are {emotions}. Pick the nearest one. Never close them.", "unknown_tag"),
        (f"The only sound tags are {sounds}, in capitals, placed where the sound should come. Never close them.", "closed_sound"),
        ("Never write a direction in brackets, such as (whispering).", "stage_direction"),
        ("Never use SSML.", "ssml"),
        ("Write dates in words, such as 3 November.", "slash_date"),
        (f"Keep each line under {L.MAX_CHARS} characters.", "too_long"),
    ]
    out = ["---", f"name: {NAME}", f"description: {DESCRIPTION}", "---", "",
           "Use this when someone asks for a script, a voiceover or a dialogue that Sarvam's latest TTS model will speak.",
           "Write only what should be heard, plus the tags below. Each rule comes with the reason.", ""]
    out += [f"{n}. {rule}\n   Why: {L.EVIDENCE[key]}" for n, (rule, key) in enumerate(rules, 1)]
    out += ["", "Use an emotion only where the scene needs one. Whisper and shout are the easiest to hear.",
            "Before you answer, read each line again and check it against every rule. Give the script in a code block, with nothing else in it."]
    return "\n".join(out) + "\n"


def task_text(briefs):
    out = ["Write a short voice script for each brief below, to be spoken by Sarvam's latest TTS model. "
           "It performs emotion tags such as <whisper> and sound tags such as [LAUGH].",
           "Use 3 to 6 lines per script. Each line is sent to the model on its own.",
           "Before each script write a line with SCRIPT and its name, such as SCRIPT secret. Put the script itself in a code block.", ""]
    return "\n".join(out + [f"{b['id']}: {b['brief']}" for b in briefs]) + "\n"


def parse(reply, briefs):
    """{brief id: [lines]} from a saved reply. A name that is not a brief is an error, not a skipped script."""
    ids, scripts, name, fenced = {b["id"] for b in briefs}, {}, None, False
    for raw in reply.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            fenced = not fenced
            continue
        m = HEAD.match(line)
        if m:
            name = m.group(1).lower()
            if name not in ids:
                raise SystemExit(f"The reply has a script called '{name}', which is not in the briefs.")
            if name in scripts:
                raise SystemExit(f"The reply has two scripts called '{name}'.")
            scripts[name] = []
        elif fenced and name and line:
            scripts[name].append(line)
    if fenced:
        raise SystemExit("A code block in the reply is never closed. Save the whole reply.")
    return scripts


def check(reply, briefs):
    scripts, rows = parse(reply, briefs), []
    for b in briefs:
        lines = scripts.get(b["id"], [])
        text = "\n".join(lines).lower()
        rows.append(dict(id=b["id"], lines=len(lines),
                         problems=[dict(line=n, text=x, rule=f["rule"], message=f["message"])
                                   for n, x in enumerate(lines, 1) for f in L.lint(x)],
                         missing=[c for c in b["cues"] if c.lower() not in text]))
    for r in rows:
        r["ready"] = bool(r["lines"]) and not r["problems"] and not r["missing"]
    return dict(scripts=len(rows), ready=sum(r["ready"] for r in rows), lines=sum(r["lines"] for r in rows),
                lines_flagged=sum(len({p["line"] for p in r["problems"]}) for r in rows), rows=rows)


def describe(label, res):
    out = [f"{label}: {res['ready']} of {res['scripts']} scripts ready, {res['lines_flagged']} of {res['lines']} lines flagged"]
    for r in res["rows"]:
        if not r["lines"]:
            out.append(f"  {r['id']}: no script found")
        for p in r["problems"]:
            out.append(f"  {r['id']}, line {p['line']}: {p['message']}\n      {p['text']}")
        if r["lines"] and r["missing"]:
            out.append(f"  {r['id']}: never uses {', '.join(r['missing'])}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("skill", help="write cowork/SKILL.md")
    sub.add_parser("task", help="print the test prompt")
    c = sub.add_parser("check", help="check saved replies")
    c.add_argument("files", nargs="+")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    briefs = json.loads(BRIEFS.read_text(encoding="utf-8"))
    if a.what == "skill":
        SKILL.parent.mkdir(exist_ok=True)
        SKILL.write_text(skill_text(), encoding="utf-8", newline="\n")
        print(f"Wrote {SKILL.relative_to(ROOT).as_posix()}")
        return 0
    if a.what == "task":
        print(task_text(briefs), end="")
        return 0
    files = [f for p in a.files for f in sorted(glob.glob(p))]
    if not files:
        raise SystemExit("No saved reply matches.")
    results = {Path(f).stem: check(Path(f).read_text(encoding="utf-8-sig"), briefs) for f in files}
    print(json.dumps(results, ensure_ascii=False, indent=1) if a.json
          else "\n".join(x for k, v in results.items() for x in describe(k, v)))
    return 0 if all(r["ready"] == r["scripts"] for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
