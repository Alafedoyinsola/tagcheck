"""Speak your script instead of typing it, with Sarvam Dictate.

    python harness/dictate.py memo.m4a
    python harness/try_script.py -f memo.m4a      # listen, direct, speak, check

Say the directions out loud, the way a director would: "Whispering. The cake is
in the kitchen. Now shouting. Happy birthday, Meera!" Dictate returns both what
it heard and a finished text. The finished text has each direction in brackets
before its line, so direct.py can turn it into tags. Ums and false starts go.

Dictate may tidy, but it must not write. This file compares the script with what
was heard, drops a direction nobody said, and lists every other word that was added
or left out.
Recordings can be up to 30 seconds. The file is uploaded to Sarvam; nothing else is sent.
"""
import argparse
import collections
import difflib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases as C  # noqa: E402
import textscore as T  # noqa: E402

TYPES = {".wav", ".mp3", ".m4a", ".mp4", ".aac", ".ogg", ".opus", ".flac", ".webm", ".amr", ".wma", ".aiff"}
RULES = ("The speaker is dictating a script for voice actors, in any language, and says the stage directions out loud between the lines. "
         "A stage direction tells the actor how to say the next line: a mood (excited, sadly, in an angry voice), a volume (whispering, "
         "now shouting) or a sound (then she laughs). Start a new line at each direction, write the direction in round brackets, in the "
         "language it was spoken in, and then the line it applies to. For example: excited we did it now softly do not wake her -> "
         "(excited) We did it! and on the next line (now softly) Do not wake her. The same in Hindi, Tamil and every other language: "
         "\u0b95\u0bcb\u0baa\u0bae\u0bbe\u0b95 \u0bb5\u0bc6\u0bb3\u0bbf\u0baf\u0bc7 \u0baa\u0bcb -> (\u0b95\u0bcb\u0baa\u0bae\u0bbe\u0b95) \u0bb5\u0bc6\u0bb3\u0bbf\u0baf\u0bc7 \u0baa\u0bcb. "
         "A sentence that only mentions whispering or shouting is a line, not a direction. Keep every spoken line word for word, without "
         "quotation marks. Never write a direction that was not spoken.")


def split_names(text):
    return [n.strip() for n in (text or "").split(",") if n.strip()]


def is_audio(path):
    return Path(path).suffix.lower() in TYPES


def to_script(text):
    """The finished text without the quotation marks and commas Dictate puts around dictated lines."""
    text = re.sub(r"[\"\u201c\u201d\u201e]", "", text)
    text = re.sub(r"\)[ \t]*[,:;.\u0964]+", ")", text)
    return "\n".join(filter(None, (re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n"))))


def differences(heard, script):
    """(added, left out): runs of words that are only in the script, or only in what was heard."""
    a, b = T.normalize(heard), T.normalize(script)
    added, left = [], []
    for op, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            left += [" ".join(a[i:j])] if j > i else []
            added += [" ".join(b[k:m])] if m > k else []
    return added, left


def drop_invented(script, heard):
    """Dictate sometimes writes a direction nobody said, such as "(whispering) He was only whispering".
    A bracket stays only if its words were heard once more than the lines already use them."""
    budget, invented = collections.Counter(T.normalize(heard)), []
    budget.subtract(T.normalize(re.sub(r"\([^)]*\)", " ", script)))

    def keep(m):
        words = collections.Counter(T.normalize(m.group(0)))
        if all(budget[w] >= n for w, n in words.items()):
            budget.subtract(words)
            return m.group(0)
        invented.append(m.group(0))
        return ""
    return to_script(re.sub(r"\([^)]*\)", keep, script)), invented


def listen(client, path, lang=None, names=()):
    path = Path(path)
    r = client.dictate(path.name, path.read_bytes(), C.LANGUAGES[lang][0] if lang else None, RULES, names)
    script, invented = drop_invented(to_script(r["text"]), r["transcript"])
    added, left = differences(r["transcript"], script)
    own = {w for n in names for w in T.normalize(n)}
    added = [a for a in added if not set(a.split()) <= own]  # a name spelled your way is not an addition
    found = next((k for k, v in C.LANGUAGES.items() if v[0].split("-")[0] == (r.get("language_code") or "").split("-")[0]), None)
    return {"script": script, "heard": r["transcript"], "added": added, "left_out": left, "invented": invented, "lang": lang or found,
            "degraded": r.get("degraded"), "seconds": r["usage"]["audio_duration_s"]}


def describe(out):
    rows = [f"heard: {out['heard']}"]
    if out["degraded"]:
        rows.append(f"Dictate could not finish the text ({out['degraded']}), so this is only what it heard. Check the directions.")
    rows += [f"dropped a direction nobody said: {w}" for w in out["invented"]]
    rows += [f"left out: {w}" for w in out["left_out"]]
    rows += [f"ADDED, not in the recording: {w}" for w in out["added"]]
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--lang", choices=sorted(C.LANGUAGES), help="default: Dictate detects it")
    ap.add_argument("--names", default="", help="names to spell your way, separated by commas")
    a = ap.parse_args(argv)
    from dotenv import load_dotenv
    from sarvam import Sarvam
    load_dotenv(HERE.parent / ".env")
    out = listen(Sarvam(), a.file, a.lang, split_names(a.names))
    print("\n".join(describe(out)))
    print(f"\n{out['script']}")
    return 1 if out["added"] or out["degraded"] else 0


if __name__ == "__main__":
    sys.exit(main())
