"""Audio layer (Layer G): local faster-whisper transcription + parselmouth prosody.

Usage: python scripts/audio_prosody.py <audio_file> <call_id> [--model small] [--device auto]
Writes data/processed/audio/<call_id>.json (words with timestamps + span metrics).
All metrics are 'inferred' (derived), and stress_0_100 is an uncalibrated heuristic:
voice is a weak signal, it needs corroboration from text/fundamentals.
"""
import json, re, sys, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILLERS = {"um", "umm", "uh", "uhh", "er", "erm", "ah", "hmm", "mm"}
PAUSE_THRESHOLDS = (1.0, 2.0, 5.0)


def ffmpeg_bin():
    import shutil, glob, os
    found = shutil.which("ffmpeg") or next(iter(glob.glob(os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\ffmpeg.exe"))), None)
    if not found:
        raise RuntimeError("ffmpeg not found: winget install Gyan.FFmpeg")
    return found


def to_wav16k(path):
    """Decode any audio to 16 kHz mono WAV next to the source (kept local). Re-uses an existing WAV."""
    import subprocess
    dst = Path(path).with_suffix(".16k.wav")
    if not dst.exists():
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", str(path), "-ac", "1", "-ar", "16000", str(dst)], check=True)
    return dst


def transcribe(path, model="small", device="auto"):
    """path must be a 16 kHz mono WAV (see to_wav16k)."""
    import wave, numpy as np
    from faster_whisper import WhisperModel
    with wave.open(str(path)) as w:  # pass samples directly: faster-whisper's PyAV decoder breaks on av>=17
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    _add_cuda_dlls()

    def run(dev):
        m = WhisperModel(model, device=dev, compute_type="int8" if dev == "cpu" else "default")
        # the prompt nudges Whisper to keep fillers, which it otherwise drops
        segs, info = m.transcribe(audio, word_timestamps=True, vad_filter=False,
                                  initial_prompt="Umm, uh, so, er, we, uh, think...")
        # segments are lazy: CUDA errors surface while iterating, so materialise inside the try
        return [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)}
                for seg in segs for w in (seg.words or [])], info, dev

    try:
        words, info, used = run(device)
    except RuntimeError as e:  # missing cuBLAS/cuDNN or no GPU -> CPU, and say so
        if device == "cpu":
            raise
        print(f"GPU failed ({e}); falling back to CPU", file=sys.stderr)
        words, info, used = run("cpu")
    return words, {"language": info.language, "duration_s": round(info.duration, 3), "model": model, "device": used}


def _add_cuda_dlls():
    """Make pip-installed nvidia-cublas/cudnn DLLs visible to ctranslate2 on Windows."""
    import os, importlib.util
    for pkg in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(pkg)
        except ModuleNotFoundError:
            continue
        for base in (spec.submodule_search_locations or []) if spec else []:
            b = Path(base) / "bin"
            if b.is_dir():
                os.add_dll_directory(str(b))
                os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


def syllables(word):
    return max(1, len(re.findall(r"[aeiouy]+", word.lower())))


def text_timing_metrics(words, t0, t1):
    """Pause / rate / hesitation metrics from word timestamps inside [t0, t1]."""
    ws = [w for w in words if w["s"] >= t0 and w["e"] <= t1]
    span = max(t1 - t0, 1e-6)
    out = {"n_words": len(ws), "span_s": round(span, 3)}
    if not ws:
        return out
    gaps = [b["s"] - a["e"] for a, b in zip(ws, ws[1:])]
    speech = sum(w["e"] - w["s"] for w in ws)
    fillers = sum(re.sub(r"[^a-z]", "", w["w"].lower()) in FILLERS for w in ws)
    long1 = int(sum(g > 1.0 for g in gaps))
    out.update({
        "pre_speech_latency_s": round(ws[0]["s"] - t0, 3),
        "pauses_per_min": round(int(sum(g > 0.25 for g in gaps)) / span * 60, 2),
        **{f"long_pause_{int(t)}s": int(sum(g > t for g in gaps)) for t in PAUSE_THRESHOLDS},
        "max_pause_s": round(float(max(gaps, default=0)), 3),
        "voiced_pct_words": round(100 * speech / span, 1),
        "wpm": round(len(ws) / span * 60, 1),
        "syll_per_s": round(sum(syllables(w["w"]) for w in ws) / speech, 2) if speech else None,
        "fillers": fillers,
        "hesitation_per_100w": round(100 * (fillers + long1) / len(ws), 2),
    })
    return out


def acoustic_metrics(path, t0=None, t1=None):
    """F0, jitter, shimmer, HNR, voiced-frame fraction via Praat (parselmouth)."""
    import parselmouth
    from parselmouth.praat import call
    snd = parselmouth.Sound(str(path))
    if t0 is not None:
        snd = snd.extract_part(from_time=t0, to_time=t1, preserve_times=False)
    pitch = snd.to_pitch(pitch_floor=75, pitch_ceiling=500)
    f0 = pitch.selected_array["frequency"]
    voiced = f0[f0 > 0]
    pp = call(snd, "To PointProcess (periodic, cc)", 75, 500)
    hnr = call(snd.to_harmonicity_cc(), "Get mean", 0, 0)
    import numpy as np
    return {
        "f0_median_hz": round(float(np.median(voiced)), 1) if voiced.size else None,
        "f0_sd_hz": round(float(np.std(voiced)), 1) if voiced.size else None,
        "voiced_frame_frac": round(float(voiced.size / max(f0.size, 1)), 3),
        "jitter_local_pct": round(100 * call(pp, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3), 3),
        "shimmer_local_pct": round(100 * call([snd, pp], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6), 3),
        "hnr_db": round(hnr, 2),
    }


def _scale(x, lo, hi):
    return None if x is None else max(0.0, min(100.0, 100 * (x - lo) / (hi - lo)))


def stress_score(m):
    """0-100 composite of jitter, hesitation and (low) voiced fraction.
    shortcut: fixed anchor ranges, uncalibrated; replace with per-speaker baselines once >=8 calls per speaker exist."""
    parts = [_scale(m.get("jitter_local_pct"), 0.3, 2.0),
             _scale(m.get("hesitation_per_100w"), 0.0, 10.0),
             _scale(None if m.get("voiced_frame_frac") is None else 1 - m["voiced_frame_frac"], 0.3, 0.7)]
    parts = [p for p in parts if p is not None]
    return round(sum(parts) / len(parts), 1) if parts else None


def analyse(path, call_id, model="small", device="auto"):
    wav = to_wav16k(path)
    words, info = transcribe(wav, model, device)
    m = {**text_timing_metrics(words, 0.0, info["duration_s"]), **acoustic_metrics(wav)}
    m["stress_0_100"] = stress_score(m)
    out = {"call_id": call_id, "audio_path": str(path), "pipeline": f"faster-whisper-{model}+parselmouth",
           "verification": "inferred", "info": {k: str(v) for k, v in info.items()},
           "scope": {"call": m}, "words": words,
           "pending": "speaker labels via transcript alignment; per-answer scopes need concall_qa rows"}
    dst = ROOT / "data" / "processed" / "audio" / f"{call_id}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out, dst


QA_START = re.compile(r"(?:first|next) question (?:is|comes) from|question (?:is|comes) from the line of|unmute the line of", re.I)
HANDOVER = re.compile(r"(?:hand|handing|turn)(?:\s+\w+){0,4}\s+over to|over to you", re.I)
MIN_PREPARED_S = 300


def seams(words):
    """(prepared_t0, qa_t0) from moderator phrases in the Whisper words, or None.
    prepared = after the moderator's first hand-over (searched in the first 15% of the call) up to the first
    'question is from the line of'; that span is management only, scripted. Q&A after it mixes analysts and management."""
    if not words:
        return None
    txt, pos = "", []
    for i, w in enumerate(words):
        pos.append(len(txt)); txt += w["w"] + " "
    at = lambda c: next(i for i, p in enumerate(pos) if p >= c) if c < len(txt) else len(words) - 1
    q = QA_START.search(txt)
    if not q:
        return None
    h = HANDOVER.search(txt, 0, int(len(txt) * 0.15))
    t0 = words[at(h.end())]["s"] if h and h.end() < q.start() else 0.0
    t1 = words[max(at(q.start()) - 1, 0)]["e"]
    return (t0, t1) if t1 - t0 >= MIN_PREPARED_S else None


def add_scopes(call_id, wav):
    """Adds scope 'prepared' and 'qa' to an existing data/processed/audio/<call_id>.json (no re-transcription). Idempotent."""
    f = ROOT / "data" / "processed" / "audio" / f"{call_id}.json"
    j = json.loads(f.read_text(encoding="utf-8"))
    j["scope"] = {k: v for k, v in j["scope"].items() if k == "call"}
    sm = seams(j["words"])
    if sm:
        end = float(j["words"][-1]["e"])
        for name, (a, b) in (("prepared", sm), ("qa", (sm[1], end))):
            m = {**text_timing_metrics(j["words"], a, b), **acoustic_metrics(wav, a, b)}
            m["stress_0_100"] = stress_score(m)
            j["scope"][name] = m
        j["seams"] = {"prepared_start_s": round(sm[0], 1), "qa_start_s": round(sm[1], 1), "method": "moderator phrases in Whisper text"}
    else:
        j["seams"] = {"prepared_start_s": None, "qa_start_s": None, "method": f"no Q&A seam found or prepared span < {MIN_PREPARED_S}s"}
    f.write_text(json.dumps(j, indent=1), encoding="utf-8")
    return j["seams"]


def _selftest():
    W = lambda text, step=1.0: [{"w": t, "s": i * step, "e": i * step + 0.5, "p": 1} for i, t in enumerate(text.split())]
    ws = W("Good morning I now hand the conference over to Mr Rao thank you " + "revenue grew " * 200 + "The first question is from the line of A", 1.0)
    a, b = seams(ws)
    assert 8 <= a <= 9 and 400 < b < 420, (a, b)
    assert seams(W("hand over to you " + "x " * 50 + "first question is from the line of B")) is None   # prepared too short

    w = [{"w": "So", "s": 0.5, "e": 0.7}, {"w": "uh", "s": 0.8, "e": 1.0},
         {"w": "revenue", "s": 3.5, "e": 4.0}, {"w": "grew", "s": 4.1, "e": 4.4}]
    m = text_timing_metrics(w, 0.0, 6.0)
    assert m["pre_speech_latency_s"] == 0.5 and m["long_pause_2s"] == 1 and m["long_pause_5s"] == 0
    assert m["fillers"] == 1 and m["hesitation_per_100w"] == 50.0  # 1 filler + 1 pause >1s over 4 words
    assert stress_score({"jitter_local_pct": 0.3, "hesitation_per_100w": 0, "voiced_frame_frac": 0.7}) == 0
    assert stress_score({"jitter_local_pct": 2.0, "hesitation_per_100w": 10, "voiced_frame_frac": 0.3}) == 100


if __name__ == "__main__":
    _selftest()
    a = argparse.ArgumentParser()
    a.add_argument("audio"); a.add_argument("call_id")
    a.add_argument("--model", default="small"); a.add_argument("--device", default="auto")
    args = a.parse_args()
    out, dst = analyse(Path(args.audio), args.call_id, args.model, args.device)
    print(json.dumps({"info": out["info"], "metrics": out["scope"]["call"]}, indent=1))
    print("transcript:", " ".join(w["w"] for w in out["words"])[:400])
    print("saved", dst)
