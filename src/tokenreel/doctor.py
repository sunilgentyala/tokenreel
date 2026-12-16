"""`tokenreel doctor`: say what works now and what each optional feature still needs."""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
from pathlib import Path


def _mod(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def checks() -> list[tuple[str, bool, str]]:
    models = Path(os.environ.get("TOKENREEL_MODELS", Path.home() / ".tokenreel" / "models"))
    wan = os.environ.get("TOKENREEL_WAN_DIR", "")
    apple = platform.system() == "Darwin" and platform.machine() == "arm64"
    return [
        ("plan / srt (core)", True, "no dependencies"),
        ("ffmpeg on PATH", shutil.which("ffmpeg") is not None, "install from ffmpeg.org (winget install ffmpeg)"),
        ("render (Pillow)", _mod("PIL"), 'pip install "tokenreel[render]"'),
        ("narration (kokoro-onnx)", _mod("kokoro_onnx"), 'pip install "tokenreel[tts]"'),
        ("voice model files", (models / "kokoro-v1.0.onnx").is_file() and (models / "voices-v1.0.bin").is_file(),
         f"put kokoro-v1.0.onnx and voices-v1.0.bin in {models}"),
        _cloud_voice(),
        ("lip sync: Rhubarb (optional)", _rhubarb(),
         ("optional; the built-in mouth timing works without it. For sound-based mouth shapes install "
         "Rhubarb Lip Sync and put it on PATH or set TOKENREEL_RHUBARB")),
        ("word alignment (faster-whisper)", _mod("faster_whisper"), 'pip install "tokenreel[align]"'),
        ("AI b-roll: Wan2.1 checkout", bool(wan) and Path(wan).is_dir(),
         "optional; set TOKENREEL_WAN_DIR (" + ("wan-mlx fits this Mac" if apple else "wan-cuda needs an NVIDIA GPU; wan-mlx needs Apple Silicon") + ")"),
    ]


def _rhubarb() -> bool:
    from .lipsync import find_rhubarb

    return find_rhubarb() is not None


def _cloud_voice() -> tuple[str, bool, str]:
    """Optional row: which narration engine is chosen and, for a cloud voice, whether its keys are set."""
    from . import cloud_tts

    choice = os.environ.get("TOKENREEL_TTS", "").strip().lower()
    if choice not in cloud_tts.PROVIDERS:
        return ("cloud voice (optional)", False,
                "off; set TOKENREEL_TTS to " + ", ".join(cloud_tts.names()) + " and its API key to narrate in the cloud")
    missing = cloud_tts.get(choice).missing()
    return (f"cloud voice: {choice}", not missing, "set " + " and ".join(missing))


OPTIONAL = ("AI b-roll", "cloud voice (optional)", "lip sync: Rhubarb")


def report() -> int:
    bad = 0
    rows = checks()
    # with a cloud voice chosen, the local Kokoro rows are no longer needed
    optional = OPTIONAL + (("narration (kokoro-onnx)", "voice model files")
                           if any(n.startswith("cloud voice: ") for n, _, _ in rows) else ())
    for name, ok, hint in rows:
        print(f"[{'ok' if ok else '--'}] {name}" + ("" if ok else f"  -> {hint}"))
        bad += 0 if ok or name.startswith(optional) else 1
    return 0 if bad == 0 else 1
