"""Audio -> cues with Whisper turbo on the CPU (faster-whisper, int8): the model Miguel used, so the glossary and
Opus fixes that clean his transcripts fit ours too. Greedy decoding and `condition_on_previous_text=False` match
his mlx_whisper run; the VAD filter skips music and silence, where Whisper invents text.

Measured 2026-12-06 on the i7-10510U, 10 minutes of a September live: 1.8x realtime (a 90-minute live takes
~50 minutes), and 97.8% word agreement with Miguel's transcript of the same minutes (beam 5: 1.6x, 97.6%).
"""

import os

MODEL = "turbo"  # faster-whisper alias for mobiuslabsgmbh/faster-whisper-large-v3-turbo
MODEL_TAG = "faster-whisper large-v3-turbo int8"
THREADS = 4  # the laptop's physical cores


def transcribe(audio_path: str) -> list[dict]:
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # the Xet CDN answered 403; plain HTTPS works
    from faster_whisper import WhisperModel

    model = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=THREADS)
    segments, _ = model.transcribe(audio_path, language="en", beam_size=1, condition_on_previous_text=False,
                                   vad_filter=True)
    return [{"t": round(s.start, 2), "e": round(s.end, 2), "text": s.text.strip()} for s in segments if s.text.strip()]


def _ts(s: float) -> str:
    ms = round(s * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    sec, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{sec:02},{ms:03}"


def to_srt(cues: list[dict]) -> str:
    return "".join(f"{i}\n{_ts(c['t'])} --> {_ts(c['e'])}\n{c['text']}\n\n" for i, c in enumerate(cues, 1))
