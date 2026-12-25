"""Simple acoustic measurements with numpy only.

These are rough proxies, not an emotion classifier. We use them to compare a
tagged clip with its untagged twin: is a whisper quieter, is a shout louder,
is sad speech slower? The report labels them as heuristics.
"""
import io

import numpy as np
import soundfile as sf


def load(wav_bytes):
    data, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=True)
    return data.mean(axis=1), sr


def _frames(x, sr, win=0.03, hop=0.01):
    n, h = int(sr * win), int(sr * hop)
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    count = 1 + (len(x) - n) // h
    idx = np.arange(n)[None, :] + h * np.arange(count)[:, None]
    return x[idx], h


def rms_db(x):
    return float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9))


def pitch_track(x, sr, fmin=70, fmax=450):
    """Per-frame f0 by autocorrelation; 0 where the frame is unvoiced or silent."""
    frames, _ = _frames(x, sr, win=0.04, hop=0.01)
    energy = np.sqrt((frames ** 2).mean(axis=1))
    gate = max(energy.max() * 0.1, 1e-4)
    lo, hi = int(sr / fmax), int(sr / fmin)
    f0 = np.zeros(len(frames))
    n = frames.shape[1]
    live = np.flatnonzero(energy >= gate)
    if hi >= n or not len(live):
        return f0, energy
    size = 2 ** int(np.ceil(np.log2(n + hi)))  # long enough that lags up to hi are exact
    for at in range(0, len(live), 64):  # small blocks stay in the CPU cache
        idx = live[at:at + 64]
        fr = frames[idx].astype("float64")
        fr -= fr.mean(axis=1, keepdims=True)
        spec = np.fft.rfft(fr, size, axis=1)
        ac = np.fft.irfft(spec.real ** 2 + spec.imag ** 2, size, axis=1)
        k = ac[:, lo:hi].argmax(axis=1) + lo
        voiced = ac[np.arange(len(k)), k] > 0.35 * np.maximum(ac[:, 0], 1e-12)  # voiced enough
        f0[idx[voiced]] = sr / k[voiced]
    return f0, energy


def features(wav_bytes, start=None, end=None):
    x, sr = load(wav_bytes)
    if start is not None:
        x = x[int(start * sr): int(end * sr)]
        if len(x) < sr * 0.2:
            return None
    frames, hop = _frames(x, sr)
    e = np.sqrt((frames ** 2).mean(axis=1))
    speech = e > max(e.max() * 0.05, 1e-4)
    f0, _ = pitch_track(x, sr)
    voiced = f0[f0 > 0]
    mask = np.zeros(len(x), dtype=bool)
    rep = np.repeat(speech, hop)[: len(x)]
    mask[: len(rep)] = rep
    active = x[mask] if mask.any() else x
    return {
        "duration_s": round(len(x) / sr, 3),
        "speech_s": round(speech.sum() * hop / sr, 3),
        "loudness_db": round(rms_db(active), 2),
        "peak_db": round(float(20 * np.log10(np.abs(x).max() + 1e-9)), 2),
        "pitch_hz": round(float(np.median(voiced)), 1) if len(voiced) else None,
        "pitch_spread_hz": round(float(np.std(voiced)), 1) if len(voiced) > 2 else None,
        # share of speech frames with a clear pitch; whispering has little
        "voiced_ratio": round(float(len(voiced) / max(speech.sum(), 1)), 3),
    }


def window_loudness(wav_bytes, start, end):
    x, sr = load(wav_bytes)
    seg = x[int(start * sr): int(end * sr)]
    return round(rms_db(seg), 2) if len(seg) > sr * 0.05 else None


def window_voiced_ratio(wav_bytes, start, end):
    x, sr = load(wav_bytes)
    seg = x[int(start * sr): int(end * sr)]
    if len(seg) < sr * 0.1:
        return None
    f0, e = pitch_track(seg, sr)
    sp = e > max(e.max() * 0.05, 1e-4)
    return round(float((f0 > 0).sum() / max(sp.sum(), 1)), 3)
