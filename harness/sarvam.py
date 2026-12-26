"""Thin REST client for the nine Sarvam APIs the harness uses.

- Bulbul text to speech   POST /text-to-speech
- Saaras speech to text   POST /speech-to-text
- Sarvam Prism decisions  POST /v2/systemone
- Sarvam Translate        POST /translate
- Sarvam 105B chat        POST /v2/chat/completions
- Token Factory chat      POST /v2/chat/completions, with an open-weight model
- Document AI Parse       POST /doc-ai/v1/job/parse, then poll
- Dictate                 POST /v2/dictate
- Dubbing                 POST /dubbing/jobs, upload, start, then poll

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

    def _post(self, path, retries=3, ok=(200,), **kw):
        for attempt in range(retries + 1):
            t0 = time.time()
            r = self.s.post(BASE + path, timeout=120, **kw)
            dt = round(time.time() - t0, 2)
            if r.status_code in (429, 503, 504) and attempt < retries:
                time.sleep(float(r.headers.get("Retry-After", 2 * (attempt + 1))))
                continue
            if r.status_code not in ok:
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

    def dictate(self, name, data, lang, rules, names=()):
        """Dictate: a recording of up to 30 seconds becomes finished text. Returns the JSON answer."""
        r, _ = self._post("/v2/dictate", files={"file": (name, data)},
                          data={"style": json.dumps({"rules": rules}), **({"language_code": lang} if lang else {}),
                                **({"vocabulary": json.dumps([{"word": n} for n in names])} if names else {})})
        return r.json()

    def chat(self, messages, schema, temperature=0, model="sarvam-105b"):
        """Sarvam 105B, or an open-weight model on Token Factory, answering as JSON that follows schema.
        Returns the raw text."""
        # Seen in testing: after the last array 105B's JSON can run on as blank lines until max_tokens.
        extra = {"stop": ["\n\n", "\n  \n"]} if model == "sarvam-105b" else {}
        r, _ = self._post("/v2/chat/completions", json={
            "model": model, "messages": messages, "temperature": temperature, **extra,
            "reasoning_effort": "low", "max_tokens": 4096,  # reasoning counts toward the limit
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "labels", "schema": schema, "strict": True}},
        })
        body = r.json()
        self.last_usage = body.get("usage") or {}
        return body["choices"][0]["message"].get("content") or ""

    def parse_document(self, name, data, mime, lang, kind="printed", wait=180):
        """Document AI Parse: submit, poll, return the JSON results."""
        r, _ = self._post("/doc-ai/v1/job/parse", files={"file": (name, data, mime)},
                          data={"language": lang, "content_type": kind, "output_format": "json"}, ok=(200, 201, 202))
        job, t0 = r.json()["job_id"], time.time()
        while True:
            st = self._get(f"/doc-ai/v1/job/{job}/status")
            if st["status"] in ("completed", "partially_completed"):
                return self._get(f"/doc-ai/v1/job/{job}/results")
            if st["status"] in ("failed", "rejected"):
                raise SarvamError(200, f"Document AI job {st['status']}: {json.dumps(st)}")
            if time.time() - t0 > wait:
                raise SarvamError(200, f"Document AI job {job} still {st['status']} after {wait}s")
            time.sleep(2)

    def start_dub(self, name, wav, source, targets):
        """Content Studio's Dubbing API, cloning the speaker. Returns the job id; keep it, because starting
        is what costs: per second of audio, once for each target language."""
        r, _ = self._post("/dubbing/jobs", ok=(200, 201), json={
            "src_lang": source, "target_langs": targets, "export_options": ["audio"], "voice_cloning": True,
            "num_speakers": 1, "job_name": name})
        job = r.json()["data"]
        # The upload address is a signed storage link: the API key must not be sent there.
        up = requests.put(job["upload_url"], data=wav, timeout=120,
                          headers={"Content-Type": "audio/wav", "x-ms-blob-type": "BlockBlob"})
        if up.status_code not in (200, 201):
            raise SarvamError(up.status_code, "upload failed")
        self._post(f"/dubbing/jobs/{job['job_id']}/start", ok=(200, 201, 202))
        return job["job_id"]

    def finish_dub(self, job, targets, wait=1200):
        """Wait for a dubbing job and download it. Returns {target language: wav}."""
        path, t0 = f"/dubbing/jobs/{job}", time.time()
        while True:
            st = self._get(path + "/live-status")["data"]
            if st["status"] in ("failed", "deleted"):
                raise SarvamError(200, f"dubbing {st['status']}: {st.get('error_message')}")
            if st["status"] in ("completed", "partial_failure"):
                files = self._get(path + "/export-status?limit=100")["data"]["exports"]
                ready = {f["target_language"]: f["download_url"] for f in files
                         if f["export_type"] == "audio" and f["status"] == "completed" and f.get("download_url")}
                if set(targets) <= set(ready):
                    return {t: self._download(ready[t]) for t in targets}
                if st["status"] == "partial_failure" or any(f["status"] == "failed" for f in files):
                    raise SarvamError(200, f"dubbing job {job}: no audio for {sorted(set(targets) - set(ready))}")
            if time.time() - t0 > wait:
                raise SarvamError(200, f"dubbing job {job} still {st['status']} after {wait}s")
            time.sleep(8)

    def _download(self, url, retries=4):
        """A signed link: no API key in the request, and no link in the error."""
        for attempt in range(retries + 1):
            try:
                r = requests.get(url, timeout=120)
                if r.status_code == 200:
                    return r.content
                why = f"HTTP {r.status_code}"
            except requests.RequestException as e:
                why = type(e).__name__
            time.sleep(3 * (attempt + 1))
        raise SarvamError(200, f"download failed: {why}")

    def _get(self, path, retries=3):
        for attempt in range(retries + 1):
            r = self.s.get(BASE + path, timeout=60)
            if r.status_code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(float(r.headers.get("Retry-After", 2 * (attempt + 1))))
                continue
            if r.status_code != 200:
                raise SarvamError(r.status_code, r.text)
            return r.json()


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
