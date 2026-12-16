import itertools
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave

import pytest

from tokenreel import lipsync as ls
from tokenreel.timing import Word, to_ass


def _wav(path, seconds=1.0, rate=24000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 20))) for i in range(int(seconds * rate))))
    return path


def test_word_shapes_follow_the_mouth_chart():
    assert [s for s, _ in ls.word_shapes("mop")] == ["A", "E", "A"]
    assert [s for s, _ in ls.word_shapes("five")] == ["G", "C", "G"]  # silent final e dropped
    assert [s for s, _ in ls.word_shapes("will")] == ["F", "C", "H"]
    assert [s for s, _ in ls.word_shapes("Food!")] == ["G", "F", "B"]
    assert ls.word_shapes("123") == []
    assert all(shape in ls.SHAPES for w in ["throughput", "queue", "equals"] for shape, _ in ls.word_shapes(w))


def test_cues_cover_the_timeline_with_rests():
    words = [Word("map", 0.5, 0.9), Word("five", 0.95, 1.4), Word("bob", 2.0, 2.4)]
    cues = ls.cues_from_words(words, 3.0)
    assert cues[0].start == 0 and cues[0].shape == "X"
    assert cues[-1].end == pytest.approx(3.0) and cues[-1].shape == "X"
    assert all(a.end == pytest.approx(b.start) for a, b in itertools.pairwise(cues))
    assert all(a.shape != b.shape for a, b in itertools.pairwise(cues))
    assert all(c.end - c.start >= ls.MIN_CUE - 1e-9 for c in cues)
    # the 0.6 s pause before "bob" rests
    assert any(c.shape == "X" and c.start <= 1.5 <= c.end for c in cues)


def test_cues_from_no_words_rest():
    assert [(c.start, c.end, c.shape) for c in ls.cues_from_words([], 2.0)] == [(0.0, 2.0, "X")]


def test_parse_rhubarb_json_with_offset():
    data = json.dumps({"metadata": {"duration": 0.5}, "mouthCues": [
        {"start": 0.0, "end": 0.05, "value": "X"}, {"start": 0.05, "end": 0.27, "value": "D"}]})
    cues = ls.parse_rhubarb(data, offset=10)
    assert [(c.start, c.end, c.shape) for c in cues] == [(10.0, 10.05, "X"), (10.05, 10.27, "D")]
    with pytest.raises(ls.LipSyncError):
        ls.parse_rhubarb({"mouthCues": [{"start": 0, "end": 1, "value": "Q"}]})


def test_stitch_fills_gaps_and_clips():
    cues = ls.stitch([ls.Cue(0.5, 1.0, "D"), ls.Cue(1.5, 3.0, "A")], 2.0)
    assert [(c.start, c.end, c.shape) for c in cues] == [(0.0, 0.5, "X"), (0.5, 1.0, "D"), (1.0, 1.5, "X"),
                                                          (1.5, 2.0, "A")]


def test_mode_resolution(monkeypatch, tmp_path):
    monkeypatch.setenv("TOKENREEL_RHUBARB", str(tmp_path / "missing"))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert ls.resolve_mode("auto") == "words"
    assert ls.resolve_mode("words") == "words"
    with pytest.raises(ls.LipSyncError, match="rhubarb was not found"):
        ls.resolve_mode("rhubarb")
    with pytest.raises(ls.LipSyncError):
        ls.resolve_mode("magic")
    fake = tmp_path / "rhubarb"
    fake.write_text("")
    monkeypatch.setenv("TOKENREEL_RHUBARB", str(fake))
    assert ls.resolve_mode("auto") == "rhubarb"


@pytest.mark.skipif(os.name == "nt", reason="uses a shell script as a stand-in for rhubarb")
def test_rhubarb_runner_passes_dialog_and_reads_json(monkeypatch, tmp_path):
    log = tmp_path / "args.txt"
    fake = tmp_path / "rhubarb"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"open({str(log)!r}, 'w').write('\\n'.join(sys.argv[1:]))\n"
        "out = sys.argv[sys.argv.index('-o') + 1]\n"
        "json.dump({'mouthCues': [{'start': 0, 'end': 0.4, 'value': 'B'}]}, open(out, 'w'))\n")
    fake.chmod(0o755)
    monkeypatch.setenv("TOKENREEL_RHUBARB", str(fake))
    wav = _wav(tmp_path / "scene000.wav", 0.5)
    cues = ls.rhubarb_cues(wav, "Hello there", offset=2.0)
    assert [(c.start, c.end, c.shape) for c in cues] == [(2.0, 2.4, "B")]
    args = log.read_text().splitlines()
    assert args[:4] == ["-f", "json", "--extendedShapes", "GHX"]
    assert "-d" in args and (tmp_path / "scene000.dialog.txt").read_text() == "Hello there"
    assert args[-1] == str(wav)
    with pytest.raises(ls.LipSyncError, match="wav"):
        ls.rhubarb_cues(tmp_path / "x.mp3")


def test_timeline_is_frame_exact_and_blinks():
    runs = ls.timeline([ls.Cue(0, 1, "D"), ls.Cue(1, 5, "X")], 5.0)
    assert sum(n for _, _, n in runs) == 150
    assert any(closed for _, closed, _ in runs)
    assert not any(closed for _, closed, _ in ls.timeline([ls.Cue(0, 5, "X")], 5.0, blink=False))


def test_blinks_are_short_and_spaced():
    b = ls.blinks(20)
    assert len(b) >= 4
    assert all(e - s <= 0.14 for s, e in b) and all(b2[0] - b1[1] > 2 for b1, b2 in itertools.pairwise(b))


def test_guide_draws_every_shape():
    pytest.importorskip("PIL")
    imgs = {s: ls.draw_guide(s, size=120) for s in ls.SHAPES}
    assert all(i.size == (120, 120) and i.mode == "RGBA" for i in imgs.values())
    assert imgs["A"].tobytes() != imgs["D"].tobytes()
    assert ls.draw_guide("X", blink=True, size=120).tobytes() != imgs["X"].tobytes()
    with pytest.raises(ls.LipSyncError):
        ls.draw_guide("Q")


def test_sprite_folder(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    for k, s in enumerate("ABCDEF"):
        Image.new("RGBA", (64, 32), (k * 40, 0, 0, 255)).save(tmp_path / f"{s.lower()}.png")
    sprites = ls.load_sprites(tmp_path, size=100)
    assert set(sprites) == set(ls.SHAPES)
    assert sprites["G"] is sprites["B"] and sprites["X"] is sprites["A"] and sprites["H"] is sprites["C"]
    assert sprites["A"].size == (100, 100)
    (tmp_path / "F.png").unlink() if (tmp_path / "F.png").exists() else (tmp_path / "f.png").unlink()
    with pytest.raises(ls.LipSyncError, match="F.png"):
        ls.load_sprites(tmp_path)
    (tmp_path / "f.png").write_bytes(b"not an image")
    with pytest.raises(ls.LipSyncError, match="readable"):
        ls.load_sprites(tmp_path)
    with pytest.raises(ls.LipSyncError, match="not found"):
        ls.load_sprites(tmp_path / "nope")


def test_track_list_matches_the_timeline(tmp_path):
    pytest.importorskip("PIL")
    name = ls.write_track(ls.cues_from_words([Word("hello", 0.2, 0.8)], 2.0), 2.0, tmp_path, size=64)
    lines = (tmp_path / name).read_text().splitlines()
    files = {ln.split("'")[1] for ln in lines if ln.startswith("file")}
    assert all((tmp_path / f).is_file() for f in files)
    total = sum(float(ln.split()[1]) for ln in lines if ln.startswith("duration"))
    assert total == pytest.approx(2.0, abs=1e-3)
    assert lines[-1] == lines[-3]  # last file repeated for the concat demuxer


def test_presenter_position_and_caption_margins():
    assert ls.presenter_position(320, "right") == (1080 - 360, 1920 - 650)
    assert ls.presenter_position(320, "left")[0] == 40
    with pytest.raises(ls.LipSyncError):
        ls.presenter_position(320, "top")
    assert ",80,400,400,1\n" in to_ass([Word("hi", 0, 1)], margin_r=400)


def test_render_rejects_bad_presenter(tmp_path):
    from tokenreel.render import render
    from tokenreel.segment import Scene

    with pytest.raises(ValueError, match="presenter"):
        render([Scene("text", "Hi.")], tmp_path, presenter=str(tmp_path / "missing"), lipsync="words")
    with pytest.raises(ValueError, match="side"):
        render([Scene("text", "Hi.")], tmp_path, presenter="builtin", presenter_side="top", lipsync="words")


ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg")


def _streams(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                                   "-of", "csv=p=0", str(path)], text=True)
    return sorted(out.split())


@ffmpeg
def test_silent_render_with_presenter(tmp_path):
    pytest.importorskip("PIL")
    from tokenreel.render import render
    from tokenreel.segment import Scene

    video, _ = render([Scene("text", "Hello world, this is the guide.")], tmp_path, burn=True,
                      presenter="builtin", lipsync="words")
    assert _streams(video) == ["video"]
    assert (tmp_path / "mouth.txt").is_file() and list(tmp_path.glob("mouth_*.png"))


@ffmpeg
def test_narrated_render_with_presenter_and_music(tmp_path, monkeypatch):
    """Narration is mocked with a tone, so this runs offline without Kokoro."""
    pytest.importorskip("PIL")
    from tokenreel import tts
    from tokenreel.render import render
    from tokenreel.segment import Scene

    def fake_synth(text, out_wav, voice=None, speed=1.0, engine=None):
        _wav(out_wav, 1.2)
        return 1.2

    monkeypatch.setattr(tts, "synth", fake_synth)
    monkeypatch.setattr(tts, "available", lambda engine=None: True)
    music = _wav(tmp_path / "beat.wav", 0.5)
    video, _ = render([Scene("text", "Hello there."), Scene("text", "Second scene.")], tmp_path / "out",
                      audio=True, burn=True, music=music, presenter="builtin", lipsync="words", tts_engine="kokoro")
    assert _streams(video) == ["audio", "video"]


@ffmpeg
def test_lipsync_clip_from_text(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "faster_whisper" else real(name, *a))
    voice = _wav(tmp_path / "voice.wav", 1.5)
    out = ls.make_clip(voice, tmp_path / "talk.mp4", text="Hello there, friend.", mode="words", size=240)
    assert _streams(out) == ["audio", "video"]
    with pytest.raises(ls.LipSyncError, match="new"):
        ls.make_clip(voice, out, text="again", mode="words")
    with pytest.raises(ls.LipSyncError, match="timings"):
        ls.make_clip(voice, tmp_path / "b.mp4", mode="words", size=240)
    with pytest.raises(ls.LipSyncError, match="hex"):
        ls.make_clip(voice, tmp_path / "c.mp4", text="x", mode="words", background="green")


def test_cli_lipsync_reports_errors(tmp_path, capsys):
    from tokenreel.cli import main

    assert main(["lipsync", str(tmp_path / "none.wav"), "--out", str(tmp_path / "o.mp4"), "--lipsync", "words",
                 "--text", str(tmp_path / "missing.txt")]) == 2
    assert "lipsync:" in capsys.readouterr().err
