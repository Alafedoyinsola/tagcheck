"""Thin REST client for the four Sarvam APIs the harness uses.

- Bulbul text to speech   POST /text-to-speech
- Saaras speech to text   POST /speech-to-text
- Sarvam Prism decisions  POST /v2/systemone
- Sarvam Translate        POST /translate

The key comes from SARVAM_API_KEY. The TTS model id comes from TTS_MODEL, so
the beta model's name never appears in this public repo.
"""
import base64
import json
import os
import time

import requests

BASE = "https://api.sarvam.ai"


class SarvamError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


class Sarvam:
    def __init__(self, key=None, tts_model=None, stt_model=None):
        self.key = key or os.environ.get("SARVAM_API_KEY", "")
        self.tts_model = tts_model or os.environ.get("TTS_MODEL", "")
        self.stt_model = stt_model or os.environ.get("STT_MODEL", "saaras:v4")
        if not self.key:
            raise SystemExit("SARVAM_API_KEY is not set. Put it in .env (see .env.example).")
        if not self.tts_model:
            raise SystemExit("TTS_MODEL is not set. Put the model id from your access email in .env.")
        self.s = requests.Session()
        self.s.headers["api-subscription-key"] = self.key

    def _post(self, path, retries=3, **kw):
        for attempt in range(retries + 1):
            t0 = time.time()
            r = self.s.post(BASE + path, timeout=120, **kw)
            dt = round(time.time() - t0, 2)
            if r.status_code in (429, 503, 504) and attempt < retries:
                time.sleep(float(r.headers.get("Retry-After", 2 * (attempt + 1))))
                continue
            if r.status_code != 200:
                raise SarvamError(r.status_code, r.text)
            return r, dt

    def tts(self, text, lang, voice):
        r, dt = self._post("/text-to-speech", json={
            "model": self.tts_model, "text": text, "language_code": lang,
            "speaker": voice, "output_audio_codec": "wav",
        })
        body = r.json()
        return {
            "wav": base64.b64decode("".join(body["audios"])),
            "request_id": body.get("request_id"),
            "warnings": body.get("warnings") or [],
            "latency_s": dt,
            "chars": len(text),
        }

    def stt(self, wav, lang):
        r, dt = self._post("/speech-to-text", files={"file": ("clip.wav", wav, "audio/wav")}, data={
            "model": self.stt_model, "mode": "verbatim", "language_code": lang,
            "timestamp_granularity": "word",
        })
        body = r.json()
        return {
            "transcript": body.get("transcript", ""),
            "words": body.get("words") or [],
            "request_id": body.get("request_id"),
            "latency_s": dt,
        }

    def decide(self, state, questions):
        r, _ = self._post("/v2/systemone", json={
            "model": "sarvam-prism", "state": state, "questions": questions,
        })
        return r.json()["answers"]

    def translate(self, text, target):
        r, _ = self._post("/translate", json={
            "input": text, "source_language_code": "en-IN", "target_language_code": target,
            "model": "sarvam-translate:v1",
        })
        return r.json()["translated_text"]


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
