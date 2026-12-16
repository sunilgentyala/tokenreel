"""Cloud voices. Each one asks its service for 24 kHz, 16-bit mono PCM.

Only standard-library HTTP is used, so no SDK is installed and the core stays dependency free.
"""
from __future__ import annotations

import base64
import json
import re
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape, quoteattr

from . import _http
from ._http import CloudTTSError
from .base import RATE, Provider, pcm_from_wav

_JSON = {"Content-Type": "application/json"}


class OpenAI(Provider):
    """OpenAI speech endpoint. TOKENREEL_OPENAI_BASE_URL points it at any compatible https API."""

    name = "openai"
    key_env = "OPENAI_API_KEY"
    default_voice = "alloy"
    max_chars = 4096

    def request(self, text, voice, speed):
        base = self.env.get("TOKENREEL_OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        if urlsplit(base).scheme != "https":
            raise CloudTTSError("openai: TOKENREEL_OPENAI_BASE_URL must use https")
        body = {
            "model": self.env.get("TOKENREEL_OPENAI_MODEL", "gpt-4o-mini-tts"),
            "input": text,
            "voice": voice,
            "response_format": "pcm",  # raw 24 kHz 16-bit little-endian mono
            "speed": speed,
        }
        headers = {**_JSON, "Authorization": f"Bearer {self.key}"}
        return _http.post(self.name, f"{base}/audio/speech", headers, json.dumps(body).encode()), RATE


class ElevenLabs(Provider):
    """ElevenLabs text to speech. The voice is a voice id from your ElevenLabs voice library."""

    name = "elevenlabs"
    key_env = "ELEVENLABS_API_KEY"
    default_voice = "21m00Tcm4TlvDq8ikWAM"  # "Rachel", a premade voice
    max_chars = 5000

    def request(self, text, voice, speed):
        if not re.fullmatch(r"[A-Za-z0-9]{1,64}", voice):
            raise CloudTTSError("elevenlabs: voice must be a voice id (letters and digits)")
        body = {"text": text, "model_id": self.env.get("TOKENREEL_ELEVENLABS_MODEL", "eleven_multilingual_v2")}
        if speed != 1.0:
            body["voice_settings"] = {"speed": speed}
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice)}?output_format=pcm_24000"
        headers = {**_JSON, "xi-api-key": self.key}
        return _http.post(self.name, url, headers, json.dumps(body).encode()), RATE


class Azure(Provider):
    """Azure AI Speech neural voices. Needs the resource key and its region."""

    name = "azure"
    key_env = "AZURE_SPEECH_KEY"
    default_voice = "en-US-AvaMultilingualNeural"
    max_chars = 5000

    def missing(self):
        return super().missing() + ([] if self.env.get("AZURE_SPEECH_REGION", "").strip() else ["AZURE_SPEECH_REGION"])

    def request(self, text, voice, speed):
        region = self.env["AZURE_SPEECH_REGION"].strip().lower()
        if not re.fullmatch(r"[a-z0-9]{2,32}", region):
            raise CloudTTSError("azure: AZURE_SPEECH_REGION must look like eastus or westeurope")
        lang = voice.split("-", 2)
        lang = "-".join(lang[:2]) if len(lang) == 3 else "en-US"
        rate = f"{round((speed - 1) * 100):+d}%"
        ssml = (f"<speak version='1.0' xml:lang={quoteattr(lang)}><voice name={quoteattr(voice)}>"
                f"<prosody rate={quoteattr(rate)}>{escape(text)}</prosody></voice></speak>")
        headers = {
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "raw-24khz-16bit-mono-pcm",
            "Ocp-Apim-Subscription-Key": self.key,
            "User-Agent": "tokenreel",
        }
        url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        return _http.post(self.name, url, headers, ssml.encode("utf-8")), RATE


class Google(Provider):
    """Google Cloud Text-to-Speech with an API key restricted to that API."""

    name = "google"
    key_env = "GOOGLE_TTS_API_KEY"
    default_voice = "en-US-Neural2-F"
    max_chars = 4500  # the service limit is 5000 bytes of input

    def request(self, text, voice, speed):
        if len(text.encode("utf-8")) > 5000:
            raise CloudTTSError("google: scene text is longer than 5000 bytes")
        lang = voice.split("-", 2)
        lang = "-".join(lang[:2]) if len(lang) == 3 else "en-US"
        body = {
            "input": {"text": text},
            "voice": {"languageCode": lang, "name": voice},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": RATE, "speakingRate": speed},
        }
        headers = {**_JSON, "X-Goog-Api-Key": self.key}  # header, so the key stays out of URLs and logs
        raw = _http.post(self.name, "https://texttospeech.googleapis.com/v1/text:synthesize", headers,
                         json.dumps(body).encode())
        try:
            audio = base64.b64decode(json.loads(raw)["audioContent"], validate=True)
        except (ValueError, KeyError, TypeError):
            raise CloudTTSError("google: response did not contain audio") from None
        return pcm_from_wav(audio)  # LINEAR16 arrives with a wav header
