"""Does Dictate still catch spoken directions in a noisy room?

    python harness/dictate_noise_eval.py      # needs the clips from dictate_eval.py and noise_eval.py; writes docs/dictate_noise_eval.json

The 8 held-out scripts of dictate_eval.py, plus 3 new ones, each read by three AI voices, are sent clean and with
noise added: a fan (low rumble) or a TV in the next room (one muffled voice), 10 or 5 dB below the speech. The noise is made by code, not
recorded in a room, and the voices are not real people. The noise levels and the scoring were fixed before the first run.
Scoring is strict: the words must match, so "ten" for "10" counts as a miss. Finished rows are kept, so a rerun only fills gaps.
"""
import json
import sys
import wave
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "harness"))
from sarvam import Sarvam  # noqa: E402
import cases as C  # noqa: E402
import dictate as DI  # noqa: E402
import dictate_eval as DE  # noqa: E402

H = R / "runs/noisy"
DE.NOT.update({"let's": "let us", "practiced": "practised"})   # same words, other spelling
NEW = [
 dict(id="kemi_party", lang="en", set="new", names=["Kemi"], say="Whispering. The guests are already in the garden. Now shouting. Surprise, Kemi! Then she laughs. I knew you were all hiding.",
  want=[["whispering","The guests are already in the garden"],["shouting","Surprise, Kemi"],["laughs","I knew you were all hiding"]]),
 dict(id="kitchen", lang="en", set="new", say="In an angry voice. Who finished the rice? Then, softly. I am sorry, it smelled so good. Now excited. Let us cook another pot together.",
  want=[["angry","Who finished the rice"],["softly","I am sorry, it smelled so good"],["excited","Let us cook another pot together"]]),
 dict(id="team", lang="en", set="new", say="The coach told us to stop shouting. Now nervous. What if we lose tomorrow? Then, cheerfully. We have practised all year.",
  want=[[None,"The coach told us to stop shouting"],["nervous","What if we lose tomorrow"],["cheerfully","We have practised all year"]])]
CASES = [c for c in DE.CASES if c["set"] == "held_out"] + NEW
CONDS = {"clean": None, "fan_10": ("fan", 10), "fan_5": ("fan", 5), "tv_10": ("tv", 10), "tv_5": ("tv", 5)}

def read(p):
    with wave.open(str(p)) as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1, p
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float)/32768, w.getframerate()
def write(p, x, sr):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x,-1,1)*32767).astype("<i2").tobytes())
def speech_rms(x, sr):
    n = sr//50; f = np.sqrt((x[:len(x)//n*n].reshape(-1, n)**2).mean(1)); return np.sqrt((f[f > f.max()*0.05]**2).mean())
def shape(x, sr, gain):
    F = np.fft.rfft(x); return np.fft.irfft(F*gain(np.fft.rfftfreq(len(x), 1/sr)), len(x))
TV = sorted((R/"runs/noise").glob("*_plain_*.wav"))
def mix(x, sr, kind, snr, seed):
    rng = np.random.default_rng(seed)
    if kind == "fan":      # low rumble falling off with frequency
        n = shape(rng.standard_normal(len(x)), sr, lambda f: 1/np.maximum(f, 60))
    else:                  # one voice talking without a break, muffled as if from the next room
        parts, size = [], 0
        while size < len(x):
            y, s = read(TV[rng.integers(len(TV))]); assert s == sr
            parts.append(y); size += len(y)
        n = shape(np.concatenate(parts)[:len(x)], sr, lambda f: 1/np.sqrt(1+(f/1500)**4))
    n *= speech_rms(x, sr)/speech_rms(n, sr)/10**(snr/20)
    y = x+n; return y*min(1, 0.95/np.abs(y).max())

def base(job):
    c, v = job; code, own = C.LANGUAGES[c["lang"]][:2]
    p = R/"runs/spoken"/f"{c['id']}_{v}.wav" if c["set"] == "held_out" else H/f"{c['id']}_{v}.wav"
    if not p.exists():
        assert c["set"] == "new", p
        p.write_bytes(Sarvam().tts(c["say"], code, DE.VOICES[v] or own)["wav"])
    x, sr = read(p); out = {}
    for name, k in CONDS.items():
        q = H/f"{c['id']}_{v}_{name}.wav"
        write(q, x if k is None else mix(x, sr, *k, zlib.crc32(q.name.encode())), sr); out[name] = q
    return out
def one(job):
    c, v, cond, q = job
    try: o = DI.listen(Sarvam(), q, names=c.get("names", ()))
    except Exception as e: return dict(id=c["id"], set=c["set"], voice=v, cond=cond, error=f"{type(e).__name__}: {str(e)[:200]}")
    return dict(id=c["id"], set=c["set"], voice=v, cond=cond, score=DE.score(c, o["script"]), **o)


def main():
    from dotenv import load_dotenv
    load_dotenv(R / ".env")
    H.mkdir(parents=True, exist_ok=True)
    saved = H / "result.json"
    done = {(r["id"], r["voice"], r["cond"]): r for r in json.loads(saved.read_text(encoding="utf-8")) if "error" not in r} if saved.exists() else {}
    jobs = [(c, v) for c in CASES for v in range(3)]
    with ThreadPoolExecutor(3) as pool:
        files = list(pool.map(base, jobs))
        rows = list(pool.map(lambda j: done.get((j[0]["id"], j[1], j[2])) or one(j), [(c, v, k, q) for (c, v), f in zip(jobs, files) for k, q in f.items()]))
    saved.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = [r for r in rows if "error" in r]
    if failed:
        sys.exit(f"{len(failed)} requests failed, run again: {failed[0]['error']}")
    summary = {}
    for part in ("held_out", "new"):
        for cond in CONDS:
            flat = [ok for r in rows if r["set"] == part and r["cond"] == cond for _, ok in r["score"]]
            summary.setdefault(part, {})[cond] = dict(lines=len(flat), right=sum(flat))
    print(json.dumps(summary, indent=1))
    (R / "docs/dictate_noise_eval.json").write_text(json.dumps(dict(summary=summary, rows=rows), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
