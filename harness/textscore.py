"""Compare what we asked the model to say with what speech-to-text heard."""
import re
import unicodedata

TAG_RE = re.compile(r"</?[a-zA-Z]+>|\[/?[A-Z]+\]")

# English words that would mean a tag was read aloud, plus Devanagari
# spellings a Hindi transcript might use for them.
TAG_WORDS = {
    "happy": ["happy", "हैप्पी"], "sad": ["sad", "सैड"], "angry": ["angry", "एंग्री"],
    "fear": ["fear", "फियर"], "confused": ["confused", "कन्फ्यूज़्ड", "कन्फ्यूज्ड"],
    "lust": ["lust", "लस्ट"], "whisper": ["whisper", "व्हिस्पर"], "shout": ["shout", "शाउट"],
    "laugh": ["laugh", "लाफ"], "cry": ["cry", "क्राई"], "sigh": ["sigh", "साई"],
    "cough": ["cough", "कफ"], "yawn": ["yawn"], "speak": ["speak"],
    "whispering": ["whispering"], "excited": ["excited"],
}


PAREN_RE = re.compile(r"\([a-z]+\)")


def strip_tags(text):
    """The words a correct engine should say: no tags, no (stage directions)."""
    return " ".join(PAREN_RE.sub(" ", TAG_RE.sub(" ", text)).split())


def normalize(text):
    text = unicodedata.normalize("NFC", text).lower()
    text = text.replace("'", "").replace("\u2019", "")  # it's -> its
    # Drop punctuation and symbols only. Python's \w would also drop Indic
    # vowel signs (category M), which split Hindi words in two.
    text = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in text)
    return text.split()


def _edits(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wer(ref, hyp):
    r, h = normalize(ref), normalize(hyp)
    return round(_edits(r, h) / max(len(r), 1), 3)


def cer(ref, hyp):
    r, h = "".join(normalize(ref)), "".join(normalize(hyp))
    return round(_edits(list(r), list(h)) / max(len(r), 1), 3)


def leaked_tags(case_text, spoken_ref, transcript):
    """Tag words heard in the transcript that are not part of the real words."""
    names = [t.strip("<>[]/").lower() for t in TAG_RE.findall(case_text)]
    names += [w.lower() for w in re.findall(r"\(([a-z]+)\)", case_text)]
    heard = set(normalize(transcript))
    real = set(normalize(strip_tags(spoken_ref)))
    found = []
    for n in dict.fromkeys(names):
        for w in TAG_WORDS.get(n, [n]):
            if w in heard and w not in real:
                found.append(n)
                break
    return found
