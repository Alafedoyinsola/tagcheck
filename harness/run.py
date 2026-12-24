"""TagCheck: round-trip test harness for Sarvam's latest TTS model.

    python harness/run.py --dry-run            # offline, synthetic audio
    python harness/run.py --name day1          # real run (needs .env)
    python harness/run.py --only emo_en --takes 3

For every case: text -> TTS (Bulbul) -> audio -> STT (Saaras, verbatim, word
timestamps) -> compare words (CER/WER) -> ask Sarvam Prism whether the meaning
survived and whether a tag was read aloud -> measure the audio against an
untagged twin. Results go to runs/<name>/results.json and report.html.
Audio and API answers are cached in runs/<name>/cache, so a rerun costs nothing.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audio  # noqa: E402
import cases as C  # noqa: E402
import textscore as T  # noqa: E402
from sarvam import SarvamError, save_json  # noqa: E402

ROOT = HERE.parent
LANG_FILE = HERE / "lang_cases.json"


def lang_cases(client, dry):
    """Translate the language-coverage lines once with Sarvam Translate and keep them."""
    if LANG_FILE.exists() and not dry:
        texts = json.loads(LANG_FILE.read_text(encoding="utf-8"))
    else:
        texts = {}
        for code, (bcp, _) in C.LANGUAGES.items():
            texts[code] = {k: (v if code == "en" else client.translate(v, bcp)) for k, v in C.LANG_SOURCE.items()}
        if not dry:
            save_json(LANG_FILE, texts)
    out = []
    for code, (bcp, voice) in C.LANGUAGES.items():
        t = texts[code]
        out.append(dict(id=f"lang_{code}_neutral", group="language", claim="languages", lang=bcp, voice=voice,
                        text=t["neutral"], spoken=t["neutral"]))
        out.append(dict(id=f"lang_{code}_happy", group="language", claim="languages", lang=bcp, voice=voice,
                        text="<happy>" + t["happy"], spoken=t["happy"], emotion="happy",
                        baseline=f"base_lang_{code}_happy"))
        out.append(dict(id=f"base_lang_{code}_happy", group="baseline", claim="languages", lang=bcp, voice=voice,
                        text=t["happy"], spoken=t["happy"]))
    return out


PRISM_QUESTIONS = {
    "same_meaning": {
        "type": "noul",
        "instructions": "Does 'heard' say the same thing as 'intended'? Ignore punctuation, spelling "
                        "variants, script differences and how numbers are written.",
    },
    "severity": {
        "type": "score",
        "instructions": "How far is 'heard' from 'intended'?",
        "criteria": ["identical", "tiny differences only", "a word is wrong", "the meaning changed", "mostly wrong or missing"],
    },
    "tag_read_aloud": {
        "type": "noul",
        "instructions": "Does 'heard' contain a word for a sound or stage direction (such as laugh, sigh, "
                        "cry, cough, whisper, yawn, excited, speak) in any language or script, that is "
                        "not in 'intended'?",
    },
}


def judge(client, intended, heard, lang):
    ans = client.decide(json.dumps({"language": lang, "intended": intended, "heard": heard}, ensure_ascii=False),
                        PRISM_QUESTIONS)
    sev = ans["severity"]
    level = int(sev.get("score", 0))
    return {
        "same_meaning_p": ans["same_meaning"].get("noul"),
        "severity": level,
        "severity_label": PRISM_QUESTIONS["severity"]["criteria"][level],
        "tag_read_aloud_p": ans["tag_read_aloud"].get("noul"),
    }


def run_case(client, case, cache, dry, take=0):
    key = hashlib.sha1(json.dumps([case["text"], case["lang"], case["voice"], client.tts_model, take]).encode()).hexdigest()[:12]
    wav_path, meta_path = cache / f"{case['id']}_t{take}_{key}.wav", cache / f"{case['id']}_t{take}_{key}.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8")), wav_path.read_bytes()
    rec = {"id": case["id"], "take": take}
    try:
        t = client.tts(case["text"], case["lang"], case["voice"])
    except SarvamError as e:
        rec["error"] = f"TTS {e}"
        return rec, None
    wav = t.pop("wav")
    rec["tts"] = t
    try:
        rec["stt"] = client.stt_for(case["text"], wav) if dry else client.stt(wav, case["lang"])
    except SarvamError as e:
        rec["error"] = f"STT {e}"
        return rec, wav
    ref = T.strip_tags(case["spoken"])
    heard = rec["stt"]["transcript"]
    rec["cer"], rec["wer"] = T.cer(ref, heard), T.wer(ref, heard)
    rec["leaked_tags_wordmatch"] = T.leaked_tags(case["text"], case["spoken"], heard)
    try:
        rec["prism"] = judge(client, ref, heard, case["lang"])
    except SarvamError as e:
        rec["prism_error"] = str(e)
    rec["audio"] = audio.features(wav)
    rec["wav_file"] = "cache/" + wav_path.name
    wav_path.write_bytes(wav)
    save_json(meta_path, rec)
    return rec, wav


# Heuristic: did the tag move the delivery in the direction you'd expect?
def emotion_check(emo, f, b):
    if not f or not b:
        return None
    d_loud = f["loudness_db"] - b["loudness_db"]
    d_voiced = f["voiced_ratio"] - b["voiced_ratio"]
    d_dur = (f["speech_s"] - b["speech_s"]) / max(b["speech_s"], 0.01)
    p, bp = f.get("pitch_hz"), b.get("pitch_hz")
    d_pitch = (p - bp) / bp if p and bp else 0.0
    s, bs = f.get("pitch_spread_hz"), b.get("pitch_spread_hz")
    d_spread = (s - bs) / bs if s and bs else 0.0
    deltas = {"loudness_db": round(d_loud, 2), "voiced_ratio": round(d_voiced, 3),
              "speech_time_pct": round(100 * d_dur, 1), "pitch_pct": round(100 * d_pitch, 1),
              "pitch_spread_pct": round(100 * d_spread, 1)}
    rules = {
        "whisper": (d_loud <= -3 or d_voiced <= -0.15, "quieter by 3 dB or less voiced"),
        "shout": (d_loud >= 2 or d_pitch >= 0.10, "louder by 2 dB or pitch up 10%"),
        "angry": (d_loud >= 1.5 or d_spread >= 0.15, "louder by 1.5 dB or more pitch movement"),
        "happy": (d_pitch >= 0.05 or d_spread >= 0.15, "pitch up 5% or more pitch movement"),
        "sad": (d_dur >= 0.08 or d_pitch <= -0.05, "slower by 8% or pitch down 5%"),
    }
    if emo in rules:
        ok, why = rules[emo]
    else:
        ok = abs(d_loud) >= 2 or abs(d_pitch) >= 0.08 or abs(d_dur) >= 0.10 or abs(d_spread) >= 0.20
        why = "delivery changed: 2 dB, 8% pitch, 10% pace or 20% pitch movement"
    return {"expected": why, "met": bool(ok), "deltas": deltas}


SENT_RE = re.compile(r"(?<=[.!?\u0964])\s+")


def first_sentence_features(case, rec, wav):
    words = rec.get("stt", {}).get("words") or []
    # The opening sentence(s), at least 4 words, so a short "Shh." is not judged alone.
    n = 0
    for sent in SENT_RE.split(T.strip_tags(case["spoken"]).strip()):
        n += len(T.normalize(sent))
        if n >= 4:
            break
    if not wav or n == 0 or len(words) < n:
        return None
    a, b = words[0].get("start"), words[n - 1].get("end")
    if a is None or b is None:
        return None
    return audio.features(wav, a, b)


def gap_after(words, n):
    if n <= 0 or n >= len(words):
        return None
    a, b = words[n - 1].get("end"), words[n].get("start")
    return round(b - a, 3) if a is not None and b is not None else None


def sound_check(case, rec, wav, base_rec):
    words = rec.get("stt", {}).get("words") or []
    n = len(T.normalize(case["sound_after"]))
    gap = gap_after(words, n)
    bgap = gap_after((base_rec or {}).get("stt", {}).get("words") or [], n)
    loud = None
    if gap and gap > 0.1 and wav:
        loud = audio.window_loudness(wav, words[n - 1]["end"], words[n]["start"])
    return {"gap_s": gap, "baseline_gap_s": bgap, "gap_loudness_db": loud,
            "extra_pause_s": round(gap - bgap, 3) if gap is not None and bgap is not None else None,
            "heard_something": bool(gap is not None and bgap is not None and gap - bgap >= 0.3
                                    and loud is not None and loud > -45)}


def fade_check(case, rec, wav):
    words = rec.get("stt", {}).get("words") or []
    out, i = [], 0
    for s in case["sentences"]:
        n = len(T.normalize(s))
        seg = words[i:i + n]
        i += n
        if not seg or seg[0].get("start") is None or seg[-1].get("end") is None:
            out.append(None)
            continue
        out.append({"loudness_db": audio.window_loudness(wav, seg[0]["start"], seg[-1]["end"]),
                    "voiced_ratio": audio.window_voiced_ratio(wav, seg[0]["start"], seg[-1]["end"])})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="latest")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default="", help="run only cases whose id starts with this")
    ap.add_argument("--takes", type=int, default=3, help="takes per emotion/sound case (docs: make 2-3 takes)")
    args = ap.parse_args()

    if args.dry_run:
        from fake import FakeSarvam
        client = FakeSarvam()
        args.name = "dry-run"
    else:
        from dotenv import load_dotenv
        from sarvam import Sarvam
        load_dotenv(ROOT / ".env")
        client = Sarvam()

    run_dir = ROOT / "runs" / args.name
    cache = run_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)

    all_cases = C.base_cases() + lang_cases(client, args.dry_run)
    if args.only:
        wanted = {c["id"] for c in all_cases if c["id"].startswith(args.only)}
        wanted |= {c["baseline"] for c in all_cases if c["id"] in wanted and c.get("baseline")}
        wanted |= {c["id"] for c in all_cases if c.get("part_of") in wanted}
        all_cases = [c for c in all_cases if c["id"] in wanted]

    results, wavs = {}, {}
    for i, case in enumerate(all_cases, 1):
        takes = args.takes if case["group"] in ("emotion", "sound", "voice_sweep") else 1
        recs = []
        for t in range(takes):
            rec, wav = run_case(client, case, cache, args.dry_run, t)
            recs.append(rec)
            wavs[(case["id"], t)] = wav
            status = rec.get("error") or f"CER {rec.get('cer')}"
            print(f"[{i}/{len(all_cases)}] {case['id']} take {t}: {status}", flush=True)
        results[case["id"]] = {"case": case, "takes": recs}

    # Rescore from cached transcripts and audio, so fixes to scoring cost no credits.
    for cid, r in results.items():
        case = r["case"]
        for t, rec in enumerate(r["takes"]):
            if "error" in rec:
                continue
            ref, heard = T.strip_tags(case["spoken"]), rec["stt"]["transcript"]
            rec["cer"], rec["wer"] = T.cer(ref, heard), T.wer(ref, heard)
            rec["leaked_tags_wordmatch"] = T.leaked_tags(case["text"], case["spoken"], heard)
            rec["first_sentence_audio"] = first_sentence_features(case, rec, wavs.get((cid, t)))

    for cid, r in results.items():
        case = r["case"]
        base = results.get(case.get("baseline", ""), {}).get("takes", [{}])[0]
        for t, rec in enumerate(r["takes"]):
            if "error" in rec:
                continue
            if case.get("emotion") and case["group"] != "fade_split":
                # Docs: an emotion is strongest in its own sentence, so judge the first sentence.
                rec["emotion_check"] = emotion_check(case["emotion"], rec.get("first_sentence_audio"),
                                                     base.get("first_sentence_audio"))
                rec["emotion_check_whole_clip"] = emotion_check(case["emotion"], rec.get("audio"), base.get("audio"))
            if case["group"] == "sound":
                rec["sound_check"] = sound_check(case, rec, wavs.get((cid, t)), base)
            if case["group"] == "fade":
                rec["fade_check"] = fade_check(case, rec, wavs.get((cid, t)))

    out = {"dry_run": args.dry_run, "tts_model_label": "Sarvam's latest TTS model",
           "stt_model": client.stt_model, "claims": C.CLAIMS, "results": results}
    save_json(run_dir / "results.json", out)
    import report
    report.write(out, run_dir)
    print("Report:", run_dir / "report.html")


if __name__ == "__main__":
    main()
