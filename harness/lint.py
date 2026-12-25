"""Check a script for Sarvam's latest TTS model before you spend credits on it.

    python harness/lint.py "<whisper> Shh. Don't wake the baby. Put the bag down."
    python harness/lint.py -f script.txt
    echo "..." | python harness/lint.py

Every rule comes from a TagCheck result (see the live report) or a hard limit in
the docs. Exit code 1 if there is an error, so it can sit in a CI step.
The same rules run in the browser on the report page (docs/lint.js); the tests
keep the two in step.
"""
import argparse
import json
import re
import sys

EMOTIONS = {"happy", "sad", "angry", "fear", "confused", "lust", "whisper", "shout"}
SOUNDS = {"LAUGH", "CRY", "SIGH", "COUGH"}
SSML = {"speak", "break", "prosody", "emphasis", "voice", "say", "sub", "phoneme", "p", "s"}
MAX_CHARS = 500

TAG = re.compile(r"<(/?)([A-Za-z][\w-]*)[^>]*>|\[(/?)([A-Za-z]+)\]")
PAREN = re.compile(r"\(([A-Za-z]+)\)")
SLASH_DATE = re.compile(r"(?<![\d/])\d{1,2}/\d{1,2}(?:/\d{2,4})?(?![\d/])")
SENT_END = re.compile(r"[.!?\u0964]+(?=\s|$)")
STAGE_WORDS = EMOTIONS | {w.lower() for w in SOUNDS} | {
    "whispering", "shouting", "laughing", "crying", "sighing", "coughing", "softly", "angrily", "sadly", "excited"}

EVIDENCE = {
    "unknown_tag": "TagCheck: [YAWN] was spoken as \"Yawn\"; <excited> was quietly turned into <happy>, with only a warning.",
    "closed_sound": "TagCheck: '[LAUGH][/LAUGH]' came back with '[/LAUGH]' heard as \"By LA\".",
    "ssml": "TagCheck: '<speak>...</speak>' was read out as \"less than, speak, greater than...\".",
    "stage_direction": "TagCheck: '(whispering)' was read aloud as a word.",
    "slash_date": "TagCheck: '3/11' was heard as \"three by eleven\" in English and in Hindi. Write '3 November'.",
    "whisper_fade": "TagCheck: a long whisper request faded after its first sentence in both languages tested; one-sentence whispers passed 41 of 42 takes.",
    "emotion_fade": "TagCheck: in one long request, the last sentence drifted back toward the normal voice.",
    "too_long": "The docs cap one request at 500 characters.",
    "sound_case": "TagCheck only tested sound tags in capitals, as the docs write them.",
}


def _f(rule, level, start, end, text, msg):
    return {"rule": rule, "level": level, "start": start, "end": end, "text": text,
            "message": msg, "evidence": EVIDENCE[rule]}


def sentences(text):
    """Count sentences in text, ignoring tags."""
    bare = TAG.sub(" ", text).strip()
    if not bare:
        return 0
    n = len(SENT_END.findall(bare))
    tail = SENT_END.split(bare)[-1].strip()
    return n + (1 if tail and re.search(r"\w", tail) else 0)


def lint(text):
    out = []
    if len(text) > MAX_CHARS:
        out.append(_f("too_long", "error", MAX_CHARS, len(text), "",
                      f"{len(text)} characters; split it into requests of at most {MAX_CHARS}."))
    emo_tags = []
    for m in TAG.finditer(text):
        s, e, raw = m.start(), m.end(), m.group(0)
        if m.group(2) is not None:  # <...>
            closing, name = m.group(1), m.group(2)
            low = name.lower()
            if low in SSML:
                out.append(_f("ssml", "error", s, e, raw, f"{raw} is SSML; remove it."))
            elif low not in EMOTIONS:
                out.append(_f("unknown_tag", "error", s, e, raw,
                              f"{raw} is not one of the 8 emotion tags: {', '.join(sorted(EMOTIONS))}."))
            elif closing:
                out.append(_f("unknown_tag", "error", s, e, raw,
                              f"{raw}: emotion tags are not closed; the next emotion tag replaces it."))
            else:
                emo_tags.append((s, e, low))
        else:  # [...]
            closing, name = m.group(3), m.group(4)
            if closing:
                out.append(_f("closed_sound", "error", s, e, raw, f"{raw}: sound tags are single, never closed."))
            elif name.upper() not in SOUNDS:
                out.append(_f("unknown_tag", "error", s, e, raw,
                              f"{raw} is not one of the 4 sound tags: {', '.join(sorted(SOUNDS))}."))
            elif name != name.upper():
                out.append(_f("sound_case", "warning", s, e, raw, f"Write it as [{name.upper()}]."))
    for m in PAREN.finditer(text):
        if m.group(1).lower() in STAGE_WORDS:
            out.append(_f("stage_direction", "error", m.start(), m.end(), m.group(0),
                          f"{m.group(0)} will be spoken. Use an emotion tag instead."))
    for m in SLASH_DATE.finditer(text):
        out.append(_f("slash_date", "warning", m.start(), m.end(), m.group(0),
                      f"'{m.group(0)}' may be read as a fraction (\"by\"). Write the date in words."))
    for i, (s, e, name) in enumerate(emo_tags):
        stop = emo_tags[i + 1][0] if i + 1 < len(emo_tags) else len(text)
        n = sentences(text[e:stop])
        if n > 1:
            rule = "whisper_fade" if name == "whisper" else "emotion_fade"
            out.append(_f(rule, "warning", s, e, text[s:e],
                          f"<{name}> covers {n} sentences and may fade after the first. "
                          f"Send each sentence as its own request."))
    out.sort(key=lambda f: (f["start"], f["rule"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("text", nargs="?", help="script text (or use -f / stdin)")
    ap.add_argument("-f", "--file")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args(argv)
    if a.file:
        text = open(a.file, encoding="utf-8").read()
    elif a.text is not None:
        text = a.text
    else:
        text = sys.stdin.read()
    text = text.rstrip("\n")
    found = lint(text)
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    elif not found:
        print("No problems found.")
    else:
        for f in found:
            print(f"{f['level'].upper():7} {f['rule']:15} {f['message']}\n        {f['evidence']}")
    return 1 if any(f["level"] == "error" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main())
