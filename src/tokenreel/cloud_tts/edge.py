"""Microsoft Edge read-aloud voices through the optional `edge-tts` package (extra: edge).

No API key is needed, which makes this the easiest route to many languages, Telugu included
(te-IN-ShrutiNeural, te-IN-MohanNeural). The trade-off is the same as every cloud voice: each
scene's spoken text is sent to Microsoft's service. The package is imported only when this voice
is used, and its mp3 output is decoded to 24 kHz mono PCM by the hardened ffmpeg wrapper.
"""
from __future__ import annotations

import asyncio
import re
import subprocess

from ._http import CloudTTSError
from .base import RATE, Provider

_VOICE = re.compile(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z]{2,30}Neural")


class Edge(Provider):
    name = "edge"
    key_env = ""
    default_voice = "en-US-AriaNeural"
    max_chars = 4000

    def missing(self) -> list[str]:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return ['the "edge-tts" package (pip install "tokenreel[edge]")']
        return []

    def _mp3(self, text: str, voice: str, speed: float) -> bytes:
        import edge_tts

        rate = f"{round((speed - 1) * 100):+d}%"

        async def go() -> bytes:
            out = bytearray()
            async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
                if chunk.get("type") == "audio":
                    out += chunk["data"]
                    if len(out) > 25 * 1024 * 1024:
                        raise CloudTTSError("edge: response larger than 25 MB")
            return bytes(out)

        try:
            return asyncio.run(asyncio.wait_for(go(), 60))
        except CloudTTSError:
            raise
        except Exception as exc:  # noqa: BLE001 - network and service errors vary by version
            raise CloudTTSError(f"edge: could not synthesize ({type(exc).__name__})") from None

    def request(self, text: str, voice: str, speed: float) -> tuple[bytes, int]:
        if not _VOICE.fullmatch(voice):
            raise CloudTTSError("edge: voice must look like te-IN-ShrutiNeural")
        mp3 = self._mp3(text, voice, speed)
        if not mp3:
            raise CloudTTSError("the service returned no audio")
        try:
            done = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-f", "mp3", "-i", "pipe:0",
                 "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
                input=mp3, check=True, capture_output=True, timeout=120, shell=False)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise CloudTTSError("edge: could not decode the returned audio") from None
        return done.stdout, RATE
