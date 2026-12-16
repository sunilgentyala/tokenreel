"""Narration engines. Default: local, offline TTS through kokoro-onnx (extra: tts), and no
text leaves the machine. Optional: a cloud voice from tokenreel.cloud_tts, chosen with
TOKENREEL_TTS (or --tts), which sends each scene's spoken text to that service.

kokoro-onnx on PyPI (0.4.7 at time of writing) returns audio only, no word timings, so
timings are calibrated: the estimated word weights are scaled to the true clip length.
That keeps captions in step with the audio per scene. For exact word times, run a forced
aligner (WhisperX, extra: align) on the wav and pass its words to to_srt().

Model files (about 350 MB) are downloaded by the user, never fetched silently:
  kokoro-v1.0.onnx and voices-v1.0.bin from the kokoro-onnx model-files-v1.0 release.
"""
from __future__ import annotations

import os
from pathlib import Path

from .timing import Word, estimate_timings

MODEL_DIR = Path(os.environ.get("TOKENREEL_MODELS", Path.home() / ".tokenreel" / "models"))
LOCAL = "kokoro"
_engine = None


def engine_name(engine: str | None = None) -> str:
    """Resolve the narration engine: the argument, else TOKENREEL_TTS, else local Kokoro."""
    from . import cloud_tts

    name = (engine or os.environ.get("TOKENREEL_TTS") or LOCAL).strip().lower()
    if name != LOCAL and name not in cloud_tts.PROVIDERS:
        raise ValueError(f"unknown TTS engine {name!r}; choose {LOCAL} or one of: {', '.join(cloud_tts.names())}")
    return name


def is_cloud(engine: str | None = None) -> bool:
    return engine_name(engine) != LOCAL


def available(engine: str | None = None) -> bool:
    name = engine_name(engine)
    if name == LOCAL:
        return (MODEL_DIR / "kokoro-v1.0.onnx").exists() and (MODEL_DIR / "voices-v1.0.bin").exists()
    from . import cloud_tts

    return cloud_tts.get(name).configured()


def _kokoro():
    global _engine
    if _engine is None:
        from kokoro_onnx import Kokoro  # lazy: optional dependency

        _engine = Kokoro(str(MODEL_DIR / "kokoro-v1.0.onnx"), str(MODEL_DIR / "voices-v1.0.bin"))
    return _engine


def synth(spoken_text: str, out_wav: Path, voice: str | None = None, speed: float = 1.0,
          engine: str | None = None) -> float:
    """Write a wav, return its duration in seconds. voice defaults to TOKENREEL_TTS_VOICE,
    then the engine's own default (af_heart for Kokoro)."""
    name = engine_name(engine)
    voice = voice or os.environ.get("TOKENREEL_TTS_VOICE") or None
    if name != LOCAL:
        from . import cloud_tts

        return cloud_tts.get(name).synth(spoken_text, out_wav, voice=voice, speed=speed)
    import soundfile as sf

    samples, rate = _kokoro().create(spoken_text, voice=voice or "af_heart", speed=speed, lang="en-us")
    sf.write(str(out_wav), samples, rate)
    return len(samples) / rate


def calibrated_words(spoken_text: str, duration: float, offset: float = 0.0) -> list[Word]:
    words = estimate_timings(spoken_text)
    if not words:
        return []
    scale = duration / words[-1].end
    return [Word(w.text, round(offset + w.start * scale, 3), round(offset + w.end * scale, 3)) for w in words]
