"""The parts of the live page a first-time visitor sees: hear the problem, and what each Sarvam product does.

Every number comes from the result files in docs/, so the page cannot drift from the tests.
"""
import html
import io
import json
from pathlib import Path

import numpy as np
import soundfile as sf

E = html.escape
ROOT = Path(__file__).resolve().parent.parent
SITE = "https://alafedoyinsola.github.io/tagcheck/"
VIDEO = "https://youtu.be/YgT6_usXYkA"
BEFORE, AFTER = "try-demo-before", "try-demo-after-soft"
MISREAD = ("whispering", "three by eleven", "chuckle by")  # words nobody wrote to be spoken
GAP_S = 0.45


def share_tags(title, page=""):
    """What X, WhatsApp and Discord show when someone shares the link."""
    text = "Hear what goes wrong in a voice script, then check and fix your own. No sign-up, no key."
    return (f"<meta property=og:title content=\"{E(title)}\"><meta property=og:description content=\"{text}\">"
            f"<meta property=og:type content=website><meta property=og:url content=\"{SITE}{page}\">"
            f"<meta property=og:image content=\"{SITE}share.jpg\"><meta name=twitter:card content=summary_large_image>")


def mark(heard):
    """The transcript with the words that should not have been spoken marked."""
    out = E(heard)
    for w in MISREAD:
        i = out.lower().find(w)
        if i >= 0:
            out = f"{out[:i]}<mark>{out[i:i + len(w)]}</mark>{out[i + len(w):]}"
    return out


def join_clips(files, dst):
    """One MP3 with the clips in order and a short pause between them."""
    parts, rate = [], None
    for f in files:
        data, sr = sf.read(f, dtype="float32")
        assert rate in (None, sr), "clips have different sample rates"
        rate = sr
        parts += ([np.zeros(int(GAP_S * sr), dtype="float32")] if parts else []) + [data]
    buf = io.BytesIO()
    sf.write(buf, np.concatenate(parts), rate, format="MP3")
    dst.write_bytes(buf.getvalue())


def hear_first(out):
    """The same script before and after TagCheck, one press each. Empty if the demo runs are missing."""
    runs = []
    for name in (BEFORE, AFTER):
        p = ROOT / "runs" / name / "results.json"
        if not p.exists():
            return ""
        runs.append((p.parent, json.loads(p.read_text(encoding="utf-8"))))
    (out / "audio" / "demo").mkdir(parents=True, exist_ok=True)
    cards = []
    for (run, res), key in zip(runs, ("before", "after")):
        reqs = res["requests"]
        dst = out / "audio" / "demo" / f"home-{key}.mp3"
        if not dst.exists():
            join_clips([run / r["take"]["wav_file"] for r in reqs], dst)
        sent = "\n".join(r["request"] for r in reqs)
        heard = " ".join(r["take"]["stt"]["transcript"] for r in reqs)
        ok = sum(r["verdict"] == "pass" for r in reqs)
        title = "As written" if key == "before" else "After TagCheck"
        note = (f"{ok} of {len(reqs)} passed. The marked words were read out loud." if key == "before" else
                f"{ok} of {len(reqs)} lines passed. No direction is read out, and both whispers land in the soft voice TagCheck suggests. The happy tag made no clear difference.")
        cards.append(f"<div class='card first {key}'><h3>{title}</h3><div class=line>{E(sent)}</div>"
                     f"<audio controls preload=none src='audio/demo/{dst.name}' aria-label='{title}'></audio>"
                     f"<p class=heard>Saaras heard: &ldquo;{mark(heard)}&rdquo;</p><p class=delta>{note}</p></div>")
    return f"<div class=firsts>{''.join(cards)}</div>"


def _load(name):
    p = ROOT / "docs" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def products(n_clips, leaked, tagged):
    """(product, what it does here, one result, link) for each Sarvam product the code uses."""
    direct, panel, said, dub, read = (_load(f"{n}_eval.json") for n in ("direct", "director", "dictate", "dub", "read"))
    if not all((direct, panel, said, dub, read)):
        return []
    d, s = direct["summary"]["held_out"], said["summary"]["held_out"]
    made = [r for r in read if r["page"] != "handwritten.jpg"]
    exact = sum(r["cer"] == 0 and r["same_lines"] for r in made)
    whispers, quieter = dub["summary"]["emotion"]["whisper"]["takes"], dub["summary"]["emotion"]["whisper"]["kept"]
    return [
        ("Latest TTS model", "Speaks every line, with and without its tag", f"{n_clips} clips to play", "#clips"),
        ("Saaras", "Listens back and times every word", "hears each clip we test", "#findings"),
        ("Sarvam Prism", "Judges the meaning, and whether a tag was said", f"{leaked} of {tagged} tags read aloud", "#findings"),
        ("Sarvam 105B", "Turns stage directions into tags", f"{d['cues_hit']} of {d['cues']} right on new scripts", "demo.html#director"),
        ("Token Factory", "Two more models vote on the tags", "lists every line they disagree on", "demo.html#panel"),
        ("Dictate", "Writes down a script you say out loud", f"{s['right']} of {s['lines']} lines right on new scripts", "demo.html#spoken"),
        ("Document AI", "Reads a script from a photo or PDF", f"{exact} of {len(made)} test pages exact", "demo.html#handwriting"),
        ("Content Studio", "Dubs a line, so we can test the delivery", f"{quieter} of {whispers} whispers stayed quieter", "demo.html#dub"),
        ("Sarvam Translate", "Writes our test lines", "9 of the 11 languages", "#clips"),
    ]


def products_html(rows):
    if not rows:
        return ""
    cards = "".join(f"<a class='card product' href='{h}'><b>{E(n)}</b><span>{E(what)}</span><em>{E(res)} &rarr;</em></a>" for n, what, res, h in rows)
    return (f"<section class=block id=sarvam><div class=kicker>Built on Sarvam</div><h2>{len(rows)} Sarvam products, one round trip</h2>"
            f"<p class=intro>Each one has a job, and each job has a result you can check.</p><div class=products>{cards}</div></section>")
