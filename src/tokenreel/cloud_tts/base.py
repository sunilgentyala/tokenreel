"""The provider interface every cloud voice implements."""
from __future__ import annotations

import io
import os
import wave
from pathlib import Path

from ._http import CloudTTSError

RATE = 24_000  # every provider is asked for 24 kHz, 16-bit, mono PCM so scene clips concatenate cleanly


def write_wav(pcm: bytes, out_wav: Path, rate: int = RATE) -> float:
    """Write 16-bit mono PCM as a wav file and return its duration in seconds."""
    if len(pcm) < 2:
        raise CloudTTSError("the service returned no audio")
    pcm = pcm[: len(pcm) - len(pcm) % 2]
    with wave.open(str(out_wav), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        dst.writeframes(pcm)
    return len(pcm) / 2 / rate


def pcm_from_wav(data: bytes) -> tuple[bytes, int]:
    """Return (pcm, rate) from a 16-bit mono wav held in memory."""
    try:
        with wave.open(io.BytesIO(data), "rb") as src:
            if src.getsampwidth() != 2 or src.getnchannels() != 1:
                raise CloudTTSError("expected 16-bit mono audio")
            return src.readframes(src.getnframes()), src.getframerate()
    except (wave.Error, EOFError) as exc:
        raise CloudTTSError(f"the service returned audio that is not a valid wav ({exc})") from None


class Provider:
    """A cloud text-to-speech service.

    Subclasses set the class attributes and implement request(). Keys are read from the
    environment when a provider is created and are never written to disk or logs.
    To add a service, subclass this and register it in cloud_tts.PROVIDERS.
    """

    name = ""
    key_env = ""  # environment variable that holds the API key
    default_voice = ""
    max_chars = 4000  # longest text the service accepts in one request

    def __init__(self, env: dict[str, str] | None = None):
        self.env = dict(os.environ if env is None else env)

    @property
    def key(self) -> str:
        return self.env.get(self.key_env, "").strip()

    def missing(self) -> list[str]:
        """Environment variables that still need a value before this provider can run."""
        return [] if self.key else [self.key_env]

    def configured(self) -> bool:
        return not self.missing()

    def request(self, text: str, voice: str, speed: float) -> tuple[bytes, int]:
        """Return (16-bit mono pcm, sample rate) for the text."""
        raise NotImplementedError

    def synth(self, text: str, out_wav: str | Path, voice: str | None = None, speed: float = 1.0) -> float:
        """Speak text into out_wav (16-bit mono PCM wav) and return the clip length in seconds."""
        text = text.strip()
        if not text:
            raise CloudTTSError(f"{self.name}: nothing to speak")
        if len(text) > self.max_chars:
            raise CloudTTSError(f"{self.name}: scene text is {len(text)} characters, the limit is {self.max_chars}")
        if not 0.5 <= speed <= 2.0:
            raise CloudTTSError(f"{self.name}: speed must be between 0.5 and 2.0")
        if self.missing():
            raise CloudTTSError(f"{self.name}: set {' and '.join(self.missing())} to use this voice")
        pcm, rate = self.request(text, voice or self.default_voice, speed)
        return write_wav(pcm, Path(out_wav), rate)
