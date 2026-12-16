"""Cloud voices, tested offline: the one network function is replaced by a fake."""
import base64
import io
import json
import shutil
import subprocess
import urllib.error
import wave

import pytest

from tokenreel import cloud_tts, tts
from tokenreel.cloud_tts import CloudTTSError, _http

SECOND = b"\x10\x00" * 24_000  # one second of 24 kHz 16-bit mono PCM

KEYS = {
    "openai": {"OPENAI_API_KEY": "sk-test"},
    "elevenlabs": {"ELEVENLABS_API_KEY": "el-test"},
    "azure": {"AZURE_SPEECH_KEY": "az-test", "AZURE_SPEECH_REGION": "eastus"},
    "google": {"GOOGLE_TTS_API_KEY": "g-test"},
}


def _wav_bytes(pcm: bytes, rate: int = 24_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _payload(provider: str, pcm: bytes = SECOND) -> bytes:
    if provider == "google":
        return json.dumps({"audioContent": base64.b64encode(_wav_bytes(pcm)).decode()}).encode()
    return pcm


@pytest.fixture
def net(monkeypatch):
    """Record requests instead of sending them. Set net.reply to bytes, an exception or a list."""

    class Net:
        def __init__(self):
            self.calls = []
            self.reply = SECOND

        def send(self, req, timeout):
            self.calls.append(req)
            reply = self.reply.pop(0) if isinstance(self.reply, list) else self.reply
            if isinstance(reply, Exception):
                raise reply
            return io.BytesIO(reply)

    n = Net()
    monkeypatch.setattr(_http, "_send", n.send)
    monkeypatch.setattr(_http.time, "sleep", lambda s: None)
    return n


def _http_error(code: int, body: bytes = b"", headers=None):
    return urllib.error.HTTPError("https://x", code, "err", headers or {}, io.BytesIO(body))


def test_registry():
    assert cloud_tts.names() == ["openai", "elevenlabs", "azure", "google", "edge"]
    with pytest.raises(ValueError, match="unknown cloud voice"):
        cloud_tts.get("nope")


@pytest.mark.parametrize("name", list(KEYS))
def test_each_provider_writes_a_24k_mono_wav(name, net, tmp_path):
    net.reply = _payload(name)
    out = tmp_path / "a.wav"
    seconds = cloud_tts.get(name, KEYS[name]).synth("Hello there.", out)
    assert seconds == pytest.approx(1.0)
    with wave.open(str(out), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24_000, 24_000)
    req = net.calls[0]
    assert req.full_url.startswith("https://") and req.get_method() == "POST"
    key = next(v for k, v in KEYS[name].items() if k.endswith("KEY"))
    assert key in {v for _, v in req.header_items()} or f"Bearer {key}" in {v for _, v in req.header_items()}
    assert key not in req.full_url  # keys travel in headers, never in the URL


def test_openai_request_shape(net, tmp_path):
    env = {**KEYS["openai"], "TOKENREEL_OPENAI_MODEL": "tts-1"}
    cloud_tts.get("openai", env).synth("Hi.", tmp_path / "a.wav", voice="nova", speed=1.25)
    req = net.calls[0]
    assert req.full_url == "https://api.openai.com/v1/audio/speech"
    assert req.get_header("Authorization") == "Bearer sk-test"
    body = json.loads(req.data)
    assert body == {"model": "tts-1", "input": "Hi.", "voice": "nova", "response_format": "pcm", "speed": 1.25}


def test_openai_compatible_base_url_must_be_https(net, tmp_path):
    env = {**KEYS["openai"], "TOKENREEL_OPENAI_BASE_URL": "http://example.com/v1"}
    with pytest.raises(CloudTTSError, match="https"):
        cloud_tts.get("openai", env).synth("Hi.", tmp_path / "a.wav")
    assert not net.calls


def test_elevenlabs_rejects_odd_voice_ids(net, tmp_path):
    with pytest.raises(CloudTTSError, match="voice id"):
        cloud_tts.get("elevenlabs", KEYS["elevenlabs"]).synth("Hi.", tmp_path / "a.wav", voice="../admin")
    assert not net.calls


def test_elevenlabs_request_shape(net, tmp_path):
    cloud_tts.get("elevenlabs", KEYS["elevenlabs"]).synth("Hi.", tmp_path / "a.wav", voice="abc123", speed=1.1)
    req = net.calls[0]
    assert req.full_url == "https://api.elevenlabs.io/v1/text-to-speech/abc123?output_format=pcm_24000"
    assert json.loads(req.data)["voice_settings"] == {"speed": 1.1}


def test_azure_escapes_ssml_and_checks_region(net, tmp_path):
    provider = cloud_tts.get("azure", KEYS["azure"])
    provider.synth("a < b & c", tmp_path / "a.wav", voice="en-GB-SoniaNeural", speed=1.2)
    req = net.calls[0]
    ssml = req.data.decode()
    assert req.full_url == "https://eastus.tts.speech.microsoft.com/cognitiveservices/v1"
    assert "a &lt; b &amp; c" in ssml and 'xml:lang="en-GB"' in ssml
    assert "+20%" in ssml
    bad = cloud_tts.get("azure", {**KEYS["azure"], "AZURE_SPEECH_REGION": "evil.com/x"})
    with pytest.raises(CloudTTSError, match="REGION"):
        bad.synth("Hi.", tmp_path / "b.wav")


def test_azure_needs_region():
    assert cloud_tts.get("azure", {"AZURE_SPEECH_KEY": "k"}).missing() == ["AZURE_SPEECH_REGION"]


def test_google_bad_response(net, tmp_path):
    net.reply = b'{"error": "nope"}'
    with pytest.raises(CloudTTSError, match="did not contain audio"):
        cloud_tts.get("google", KEYS["google"]).synth("Hi.", tmp_path / "a.wav")


def test_missing_key_never_calls_the_network(net, tmp_path):
    with pytest.raises(CloudTTSError, match="OPENAI_API_KEY"):
        cloud_tts.get("openai", {}).synth("Hi.", tmp_path / "a.wav")
    assert not net.calls


def test_text_limits(net, tmp_path):
    provider = cloud_tts.get("openai", KEYS["openai"])
    with pytest.raises(CloudTTSError, match="limit"):
        provider.synth("x" * 5000, tmp_path / "a.wav")
    with pytest.raises(CloudTTSError, match="nothing to speak"):
        provider.synth("   ", tmp_path / "a.wav")
    assert not net.calls


def test_retries_rate_limits_then_succeeds(net, tmp_path):
    net.reply = [_http_error(429, headers={"Retry-After": "1"}), _http_error(503), SECOND]
    assert cloud_tts.get("openai", KEYS["openai"]).synth("Hi.", tmp_path / "a.wav") == pytest.approx(1.0)
    assert len(net.calls) == 3


def test_error_reports_status_not_key(net, tmp_path):
    net.reply = _http_error(401, b'{"error": "Incorrect API key provided"}')
    with pytest.raises(CloudTTSError) as err:
        cloud_tts.get("openai", KEYS["openai"]).synth("Hi.", tmp_path / "a.wav")
    assert "HTTP 401" in str(err.value) and "sk-test" not in str(err.value)
    assert len(net.calls) == 1  # auth errors are not retried


def test_unreachable_service(net, tmp_path):
    net.reply = urllib.error.URLError("no route")
    with pytest.raises(CloudTTSError, match="could not reach"):
        cloud_tts.get("openai", KEYS["openai"]).synth("Hi.", tmp_path / "a.wav")
    assert len(net.calls) == _http.RETRIES + 1


def test_response_size_cap(net, tmp_path, monkeypatch):
    monkeypatch.setattr(_http, "MAX_RESPONSE", 100)
    with pytest.raises(CloudTTSError, match="larger than"):
        cloud_tts.get("openai", KEYS["openai"]).synth("Hi.", tmp_path / "a.wav")


def test_redirects_are_refused():
    import urllib.request

    req = urllib.request.Request("https://api.openai.com/v1/audio/speech", headers={"Authorization": "Bearer k"})
    with pytest.raises(CloudTTSError, match="redirect"):
        _http._NoRedirect().redirect_request(req, None, 302, "Found", {}, "https://evil.example/")


def test_http_endpoint_refused():
    with pytest.raises(CloudTTSError, match="https"):
        _http.post("x", "http://example.com", {}, b"")


def test_engine_selection(monkeypatch):
    monkeypatch.delenv("TOKENREEL_TTS", raising=False)
    assert tts.engine_name() == "kokoro" and not tts.is_cloud()
    monkeypatch.setenv("TOKENREEL_TTS", "OpenAI")
    assert tts.engine_name() == "openai" and tts.is_cloud()
    assert tts.engine_name("kokoro") == "kokoro"  # an explicit choice beats the environment
    with pytest.raises(ValueError, match="unknown TTS engine"):
        tts.engine_name("polly")


def test_tts_synth_routes_to_cloud(net, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("TOKENREEL_TTS_VOICE", "echo")
    seconds = tts.synth("Hello.", tmp_path / "a.wav", engine="openai")
    assert seconds == pytest.approx(1.0)
    assert json.loads(net.calls[0].data)["voice"] == "echo"
    assert tts.available("openai")


def test_render_fails_fast_without_key(tmp_path, monkeypatch, net):
    from tokenreel.render import render
    from tokenreel.segment import Scene

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(CloudTTSError, match="OPENAI_API_KEY"):
        render([Scene("text", "Hello world.")], tmp_path / "out", audio=True, tts_engine="openai")
    assert not (tmp_path / "out").exists() and not net.calls


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg and FFprobe")
def test_narrated_render_with_cloud_voice(tmp_path, monkeypatch, net):
    pytest.importorskip("PIL")
    from tokenreel.render import render
    from tokenreel.segment import Scene

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    net.reply = SECOND * 2  # two seconds per scene
    scenes = [Scene("text", "Caches keep hot data close."), Scene("text", "Misses go to the database.")]
    video, captions = render(scenes, tmp_path, audio=True, burn=True, tts_engine="openai")
    assert len(net.calls) == 2
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video)], text=True))
    assert duration == pytest.approx(2 * (2.0 + 0.35), abs=0.2)  # clip plus the renderer's tail per scene
    srt = captions.read_text()
    assert "Caches" in srt and "database" in srt


def test_mcp_checks_the_cloud_key(monkeypatch):
    pytest.importorskip("mcp")
    from tokenreel import mcp_server as m

    monkeypatch.setenv("TOKENREEL_TTS", "elevenlabs")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ELEVENLABS_API_KEY"):
        m._require_extras(narrate=True, exact_timings=False)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-test")
    m._require_extras(narrate=True, exact_timings=False)  # no Kokoro model needed for a cloud voice


def test_doctor_reports_cloud_voice(monkeypatch):
    from tokenreel.doctor import checks

    monkeypatch.delenv("TOKENREEL_TTS", raising=False)
    row = next(r for r in checks() if "cloud voice" in r[0])
    assert row[0] == "cloud voice (optional)" and not row[1]
    monkeypatch.setenv("TOKENREEL_TTS", "azure")
    monkeypatch.setenv("AZURE_SPEECH_KEY", "k")
    monkeypatch.delenv("AZURE_SPEECH_REGION", raising=False)
    name, ok, hint = next(r for r in checks() if "cloud voice" in r[0])
    assert name == "cloud voice: azure" and not ok and "AZURE_SPEECH_REGION" in hint


def test_cli_reports_missing_key(tmp_path, monkeypatch, capsys, net):
    from tokenreel.cli import main

    script = tmp_path / "s.md"
    script.write_text("Hello world.", encoding="utf-8")
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    assert main(["render", str(script), "--out", str(tmp_path / "b"), "--tts", "google"]) == 2
    err = capsys.readouterr().err
    assert "sent to that service" in err and "GOOGLE_TTS_API_KEY" in err
    assert not net.calls
