"""Audio to video: bring your own voiceover or podcast clip.

The audio is converted by the hardened ffmpeg to 16 kHz mono, transcribed locally with
faster-whisper (extra: align), planned into scenes, and rendered with captions timed to
what was actually said. Your original audio is the soundtrack. Nothing leaves the machine
except the one-time download of the Whisper model from the Hugging Face hub.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .safe_ffmpeg import run
from .segment import Scene, _make, plan
from .timing import Word

SUFFIXES = {".wav", ".mp3"}
MAX_BYTES = 200 * 1024 * 1024
MAX_SECONDS = 600
MAX_WORDS_PER_SCENE = 28


def stage_audio(src: str | Path, work: Path) -> tuple[str, Path]:
    """Copy the audio into work as voice.<ext> and make a 16 kHz mono wav next to it."""
    p = Path(src)
    if p.suffix.lower() not in SUFFIXES:
        raise ValueError("audio must be an .mp3 or .wav file")
    if not p.is_file() or p.stat().st_size > MAX_BYTES:
        raise ValueError("audio file missing or larger than 200 MB")
    # Decode at most one second beyond the limit so oversized audio is bounded.
    # Check decoded duration before invoking the recognizer.
    voice = f"voice{p.suffix.lower()}"
    shutil.copyfile(p, work / voice)
    try:
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file", "-i", voice,
             "-ac", "1", "-ar", "16000", "-vn", "-t", str(MAX_SECONDS + 1), "speech16k.wav"], cwd=work)
    except subprocess.CalledProcessError:
        raise ValueError("could not decode the audio file (empty, corrupt or not really an mp3/wav)") from None
    import wave

    with wave.open(str(work / "speech16k.wav"), "rb") as decoded:
        if decoded.getnframes() > MAX_SECONDS * decoded.getframerate():
            raise ValueError(f"audio exceeds the {MAX_SECONDS}s limit")
    return voice, work / "speech16k.wav"


def scenes_from_words(words: list[Word], total: float) -> tuple[list[Scene], list[float]]:
    """Plan scenes from the transcript and give each the span of audio it covers.
    Scene boundaries are word counts, so captions and scenes stay locked to the speech."""
    text = " ".join(w.text for w in words)
    scenes: list[Scene] = []
    for sc in plan(text):
        toks = sc.text.split()
        if sc.kind == "text" and len(toks) > MAX_WORDS_PER_SCENE:
            scenes += [_make("text", " ".join(toks[i:i + MAX_WORDS_PER_SCENE]))
                       for i in range(0, len(toks), MAX_WORDS_PER_SCENE)]
        else:
            scenes.append(sc)
    starts, k = [], 0
    for sc in scenes:
        starts.append(0.0 if not starts else words[min(k, len(words) - 1)].start)
        k += len(sc.text.split())
    # Merge very short scenes instead of extending the original audio timeline.
    merged, boundaries = [], []
    for scene, start in zip(scenes, starts):
        if merged and start - boundaries[-1] < 0.5:
            merged[-1] = _make("text", merged[-1].text + " " + scene.text)
        else:
            merged.append(scene)
            boundaries.append(start)
    if len(merged) > 1 and total - boundaries[-1] < 0.5:
        last = merged.pop()
        boundaries.pop()
        merged[-1] = _make("text", merged[-1].text + " " + last.text)
    ends = boundaries[1:] + [total]
    return merged, [e - s for s, e in zip(boundaries, ends)]


def make(src: str | Path, workdir: str | Path, language: str | None = "en", out_name: str = "out.mp4",
         burn: bool = True, highlight: bool = True, music: str | Path | None = None,
         music_volume: float = 0.12, presenter: str | None = None, lipsync: str = "auto",
         presenter_side: str = "right"):
    """Transcribe src and render a captioned vertical video. presenter adds a talking presenter
    lip synced to your recording (see tokenreel.lipsync). Returns (mp4, srt)."""
    from . import align
    from .render import render

    work = Path(workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    voice, wav = stage_audio(src, work)
    words, total = align.transcribe(wav, language)
    if total > MAX_SECONDS:
        raise ValueError(f"audio is {total:.0f}s, longer than the {MAX_SECONDS}s limit")
    if not words:
        raise ValueError("no speech was recognized in the audio")
    scenes, durs = scenes_from_words(words, total)
    return render(scenes, work, out_name, burn=burn, highlight=highlight, music=music,
                  music_volume=music_volume, timed=(durs, words, voice), presenter=presenter,
                  lipsync=lipsync, presenter_side=presenter_side)
