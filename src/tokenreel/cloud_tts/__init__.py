"""Optional cloud text to speech for narration. Off unless you choose it.

TokenReel narrates offline with Kokoro by default. Choosing a cloud voice sends each scene's
spoken text to that service over https, using an API key you put in the environment.
Nothing is sent unless you pick a provider (TOKENREEL_TTS or --tts).

    from tokenreel import cloud_tts
    seconds = cloud_tts.get("openai").synth("Hello there.", "hello.wav")

Providers: openai (OPENAI_API_KEY), elevenlabs (ELEVENLABS_API_KEY),
azure (AZURE_SPEECH_KEY and AZURE_SPEECH_REGION), google (GOOGLE_TTS_API_KEY),
edge (no key; needs the edge-tts package, extra: edge).
Every provider writes 24 kHz, 16-bit mono PCM wav, the format the renderer pads and joins.
"""
from __future__ import annotations

from ._http import CloudTTSError
from .base import Provider, write_wav
from .edge import Edge
from .providers import Azure, ElevenLabs, Google, OpenAI

PROVIDERS: dict[str, type[Provider]] = {p.name: p for p in (OpenAI, ElevenLabs, Azure, Google, Edge)}

__all__ = ["PROVIDERS", "CloudTTSError", "Provider", "get", "names", "write_wav"]


def names() -> list[str]:
    return list(PROVIDERS)


def get(name: str, env: dict[str, str] | None = None) -> Provider:
    """Return a configured provider. env defaults to os.environ."""
    try:
        cls = PROVIDERS[name.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown cloud voice {name!r}; choose one of: {', '.join(PROVIDERS)}") from None
    return cls(env)
