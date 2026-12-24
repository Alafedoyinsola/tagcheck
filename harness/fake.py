"""Offline stand-in for the Sarvam client, for --dry-run.

It makes synthetic tones, not speech, so the pipeline and report can be
tested without a key or credits. Reports from it are stamped DRY RUN.
"""
import io
import random
import re

import numpy as np
import soundfile as sf

from textscore import strip_tags


class FakeSarvam:
    tts_model = "dry-run"
    stt_model = "dry-run"

    def __init__(self, seed=1):
        self.rng = random.Random(seed)

    def tts(self, text, lang, voice):
        sr = 22050
        words = strip_tags(text).split()
        amp, f0 = 0.3, 180.0
        if "<whisper>" in text:
            amp = 0.05
        if "<shout>" in text or "<angry>" in text:
            amp, f0 = 0.7, 230.0
        if "<happy>" in text:
            f0 = 210.0
        parts = []
        for w in words:
            n = int(sr * (0.12 + 0.03 * len(w)))
            t = np.arange(n) / sr
            parts.append(amp * np.sin(2 * np.pi * f0 * t) * np.hanning(n))
            parts.append(np.zeros(int(sr * 0.08)))
        x = np.concatenate(parts or [np.zeros(sr)]).astype("float32")
        buf = io.BytesIO()
        sf.write(buf, x, sr, format="WAV")
        return {"wav": buf.getvalue(), "request_id": "dry", "warnings": [], "latency_s": 0.0, "chars": len(text)}

    def stt(self, wav, lang):
        raise RuntimeError("use stt_for")

    def stt_for(self, case_text, wav):
        words = strip_tags(case_text).split()
        if self.rng.random() < 0.2 and words:
            words[self.rng.randrange(len(words))] = "xyz"
        t, out = 0.0, []
        for w in words:
            d = 0.12 + 0.03 * len(w)
            out.append({"text": w, "start": round(t, 3), "end": round(t + d, 3)})
            t += d + 0.08
        return {"transcript": " ".join(words), "words": out, "request_id": "dry", "latency_s": 0.0}

    def decide(self, state, questions):
        ans = {}
        for k, q in questions.items():
            if q["type"] == "noul":
                ans[k] = {"type": "noul", "noul": round(self.rng.random(), 3)}
            else:
                n = len(q["criteria"])
                s = self.rng.randrange(n)
                ans[k] = {"type": "score", "score": str(s), "confidence": 0.5,
                          "legend": {str(i): c for i, c in enumerate(q["criteria"])}}
        return ans

    def translate(self, text, target):
        return re.sub(r"\w", "a", text)
