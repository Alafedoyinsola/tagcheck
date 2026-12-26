"""Rewrite a script so the checker has nothing to say, and split it into requests.

    python harness/fix.py "<excited>We won! (laughing) See you on 3/11. Bye."
    python harness/fix.py -f script.txt --json

What it does, each step backed by a TagCheck result (see lint.py):
- removes SSML and closing tags, which were read out as words
- turns stage directions and unknown tags into the nearest supported tag,
  e.g. (whispering) -> <whisper>, <excited> -> <happy>, [CHUCKLE] -> [LAUGH];
  drops tags with no equivalent, e.g. [YAWN]
- writes slash dates in words, as day/month (Indian and British order):
  3/11 -> 3 November, or 3 नवंबर in Devanagari text
- splits the script into requests: one sentence per request after an emotion
  tag (the docs' fix for fading; 41 of 42 one-sentence whispers passed), the
  tag repeated on each, and no request over 500 characters

The same code runs in the browser (harness/web/lint.js); tests keep them equal.
"""
import argparse
import json
import re
import sys

import lint as L

EMOTION_ALIASES = {
    "excited": "happy", "joyful": "happy", "cheerful": "happy", "glad": "happy", "joy": "happy",
    "scared": "fear", "afraid": "fear", "nervous": "fear", "terrified": "fear", "fearful": "fear",
    "furious": "angry", "mad": "angry", "annoyed": "angry", "anger": "angry",
    "unhappy": "sad", "sorrow": "sad", "sadness": "sad",
    "puzzled": "confused", "unsure": "confused",
    "yell": "shout", "yelling": "shout", "scream": "shout", "screaming": "shout", "shouting": "shout",
    "whispering": "whisper", "soft": "whisper", "softly": "whisper", "quiet": "whisper",
    "seductive": "lust", "flirty": "lust",
    "angrily": "angry", "sadly": "sad", "happily": "happy",
}
SOUND_ALIASES = {
    "CHUCKLE": "LAUGH", "GIGGLE": "LAUGH", "LAUGHS": "LAUGH", "LAUGHING": "LAUGH", "LAUGHTER": "LAUGH",
    "SOB": "CRY", "SOBS": "CRY", "CRYING": "CRY", "WEEP": "CRY",
    "SIGHS": "SIGH", "SIGHING": "SIGH", "COUGHS": "COUGH", "COUGHING": "COUGH",
}
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त",
             "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
OTHER_SCRIPT = re.compile(r"[^\x00-\u024F\u0900-\u097F\u2000-\u206F\s]")


def _tag_for(word):
    """Nearest supported tag for a word, as text ('<happy>' / '[LAUGH]'), or ''."""
    low, up = word.lower(), word.upper()
    if low in L.EMOTIONS:
        return f"<{low}>"
    if up in L.SOUNDS:
        return f"[{up}]"
    if low in EMOTION_ALIASES:
        return f"<{EMOTION_ALIASES[low]}>"
    if up in SOUND_ALIASES:
        return f"[{SOUND_ALIASES[up]}]"
    return ""


def _date(m, text):
    d, mo = int(m.group(1)), int(m.group(2))
    y = m.group(3)
    if not (1 <= d <= 31 and 1 <= mo <= 12):
        return None
    if DEVANAGARI.search(text):
        out = f"{d} {MONTHS_HI[mo - 1]}"
    elif OTHER_SCRIPT.search(text):
        return None  # no month names for this script; leave it and keep the warning
    else:
        out = f"{d} {MONTHS_EN[mo - 1]}"
    if y:
        out += " " + (y if len(y) == 4 else "20" + y)
    return out


def clean(text):
    """Fix tags and dates in place. Returns (text, changes)."""
    changes = []

    def note(rule, before, after):
        changes.append({"rule": rule, "before": before, "after": after})

    def tag_sub(m):
        raw = m.group(0)
        if m.group(2) is not None:
            closing, name = m.group(1), m.group(2)
            low = name.lower()
            if low in L.SSML:
                note("ssml", raw, "")
                return " "
            if closing:
                note("unknown_tag", raw, "")
                return " "
            if low in L.EMOTIONS:
                return raw if raw == f"<{low}>" else f"<{low}>"
            new = _tag_for(name)
            note("unknown_tag", raw, new)
            return f" {new} " if new else " "
        closing, name = m.group(3), m.group(4)
        if closing:
            note("closed_sound", raw, "")
            return " "
        if name.upper() in L.SOUNDS:
            if name != name.upper():
                note("sound_case", raw, f"[{name.upper()}]")
            return f"[{name.upper()}]"
        new = _tag_for(name)
        note("unknown_tag", raw, new)
        return f" {new} " if new else " "

    text = L.TAG.sub(tag_sub, text)

    def paren_sub(m):
        word = m.group(1)
        if word.lower() not in L.STAGE_WORDS:
            return m.group(0)
        new = _tag_for(word)
        note("stage_direction", m.group(0), new)
        return f" {new} " if new else " "

    text = L.PAREN.sub(paren_sub, text)
    original = text

    def date_sub(m):
        new = _date(m, original)
        if new is None:
            return m.group(0)
        note("slash_date", m.group(0), new)
        return new

    text = re.sub(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?(?![\d/])", date_sub, text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +([.,!?\u0964])", r"\1", text)
    return text.strip(), changes


def _sentences(text):
    """Split into sentences, keeping the end punctuation and any sound tags."""
    parts, start = [], 0
    for m in L.SENT_END.finditer(text):
        parts.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return [p for p in parts if p]


LONE_SOUND = re.compile(r"(?:\s*\[[A-Z]+\])+[\s.,!?\u0964]*")


def _attach_sounds(sents):
    """A sound tag with no words of its own joins the sentence before it."""
    out = []
    for s in sents:
        if out and LONE_SOUND.fullmatch(s):
            out[-1] += " " + " ".join(re.findall(r"\[[A-Z]+\]", s))
        else:
            out.append(s)
    return out


def _cap(chunk, limit=L.MAX_CHARS):
    """Break one over-long piece at commas, then spaces."""
    if len(chunk) <= limit:
        return [chunk]
    out, cur = [], ""
    for piece in re.split(r"(?<=,)\s+|\s+", chunk):
        if cur and len(cur) + 1 + len(piece) > limit:
            out.append(cur)
            cur = piece
        else:
            cur = f"{cur} {piece}".strip()
    if cur:
        out.append(cur)
    return out


def split_requests(text):
    """One request per sentence after an emotion tag (tag repeated); untagged
    sentences grouped up to the length limit."""
    segs, last, tag = [], 0, None
    for m in re.finditer(r"<(" + "|".join(sorted(L.EMOTIONS)) + r")>", text):
        segs.append((tag, text[last:m.start()]))
        tag, last = m.group(1), m.end()
    segs.append((tag, text[last:]))
    reqs = []
    for tag, body in segs:
        sents = _attach_sounds(_sentences(body))
        if not sents:
            continue
        if tag:
            for s in sents:
                prefix = f"<{tag}> "
                reqs += [prefix + c for c in _cap(s, L.MAX_CHARS - len(prefix))]
        else:
            cur = ""
            for s in sents:
                for c in _cap(s):
                    if cur and len(cur) + 1 + len(c) > L.MAX_CHARS:
                        reqs.append(cur)
                        cur = c
                    else:
                        cur = f"{cur} {c}".strip()
            if cur:
                reqs.append(cur)
    return reqs


WHISPER_ADVICE = ("Whispers need a soft voice. In TagCheck's voice sweep, roopa_hi_narration whispered in 6 of 6 takes "
                  "(English and Hindi); of the English-only voices, chandrika_en_stories was strongest. "
                  "Default companion voices are less consistent.")


def fix(text):
    fixed, changes = clean(text)
    reqs = split_requests(fixed)
    left = [f for r in reqs for f in L.lint(r)]
    advice = [WHISPER_ADVICE] if any(r.startswith("<whisper>") for r in reqs) else []
    return {"fixed": fixed, "requests": reqs, "changes": changes, "remaining": left, "advice": advice}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("text", nargs="?")
    ap.add_argument("-f", "--file")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    text = open(a.file, encoding="utf-8").read() if a.file else a.text if a.text is not None else sys.stdin.read()
    out = fix(text.rstrip("\n"))
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    for c in out["changes"]:
        print(f"fixed  {c['rule']:15} {c['before']!r} -> {c['after']!r}" if c["after"] else
              f"fixed  {c['rule']:15} removed {c['before']!r}")
    print(f"\n{len(out['requests'])} request(s):")
    for i, r in enumerate(out["requests"], 1):
        print(f"  {i}. {r}")
    for f in out["remaining"]:
        print(f"still  {f['rule']:15} {f['message']}")
    for tip in out["advice"]:
        print(f"tip    {tip}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
