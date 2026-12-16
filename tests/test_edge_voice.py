"""Edge voice, caption font and alternating voices, tested offline with a fake edge_tts module."""
import shutil
import subprocess
import sys
import types
import wave

import pytest

from tokenreel import cloud_tts
from tokenreel.cloud_tts import CloudTTSError


@pytest.fixture
def fake_edge(monkeypatch, tmp_path):
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not installed")
    mp3 = tmp_path / "t.mp3"
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(mp3)], check=True)
    calls = []

    class Communicate:
        def __init__(self, text, voice, rate="+0%"):
            calls.append((text, voice, rate))

        async def stream(self):
            yield {"type": "WordBoundary"}
            yield {"type": "audio", "data": mp3.read_bytes()}

    mod = types.ModuleType("edge_tts")
    mod.Communicate = Communicate
    monkeypatch.setitem(sys.modules, "edge_tts", mod)
    return calls


def test_edge_is_registered_and_needs_no_key(fake_edge):
    assert "edge" in cloud_tts.names()
    assert cloud_tts.get("edge", {}).configured()


def test_edge_writes_a_24k_mono_wav(fake_edge, tmp_path):
    out = tmp_path / "a.wav"
    secs = cloud_tts.get("edge", {}).synth("ఏవండీ!", out, voice="te-IN-ShrutiNeural", speed=1.2)
    assert 0.8 < secs < 1.3
    with wave.open(str(out)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)
    assert fake_edge == [("ఏవండీ!", "te-IN-ShrutiNeural", "+20%")]


def test_edge_rejects_odd_voice_names(fake_edge, tmp_path):
    with pytest.raises(CloudTTSError):
        cloud_tts.get("edge", {}).synth("hi", tmp_path / "a.wav", voice="../etc/passwd")
    assert fake_edge == []


def test_edge_reports_missing_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "edge_tts", None)
    assert "edge-tts" in cloud_tts.get("edge", {}).missing()[0]


def test_voices_alternate_per_scene_and_caption_font(fake_edge, tmp_path):
    pytest.importorskip("PIL")
    from tokenreel.render import render
    from tokenreel.segment import Scene

    scenes = [Scene("text", "Hello there."), Scene("text", "Hi back."), Scene("text", "Bye now.")]
    render(scenes, tmp_path, audio=True, burn=True, tts_engine="edge", caption_font="Nirmala UI",
           voice="te-IN-ShrutiNeural,te-IN-MohanNeural")
    assert [c[1] for c in fake_edge] == ["te-IN-ShrutiNeural", "te-IN-MohanNeural", "te-IN-ShrutiNeural"]
    assert "Nirmala UI" in (tmp_path / "captions.ass").read_text(encoding="utf-8")
