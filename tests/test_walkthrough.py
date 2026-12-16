import shutil
import subprocess

import pytest

from tokenreel import walkthrough as wt
from tokenreel.segment import needs_files, plan

IMAGE_BLOCK = """Intro sentence here.

```walkthrough images/arch.png
The whole picture.
[10, 20, 30, 15] The client calls the load balancer.
[50 60 40 20] Then the database.
```
"""

CODE_BLOCK = """```walkthrough python
def get(key):
    value = cache.get(key)
    if value is not None:
        return value
    return db.read(key)
---
[2-4] A hit is served from memory.
[lines 5] A miss reads the database.
```
"""


def test_image_walkthrough_parses_steps():
    scenes = plan(IMAGE_BLOCK)
    walk = [s for s in scenes if s.kind == "walk"]
    assert [s.kind for s in scenes] == ["text", "walk", "walk", "walk"]
    assert [s.step for s in walk] == [1, 2, 3] and {s.of for s in walk} == {3}
    assert walk[0].box == [] and walk[1].box == [10, 20, 30, 15] and walk[2].box == [50, 60, 40, 20]
    assert all(s.src == "images/arch.png" for s in walk)
    assert walk[1].text == "The client calls the load balancer."
    assert all(needs_files(s) for s in walk)


def test_code_walkthrough_parses_line_ranges():
    walk = plan(CODE_BLOCK)
    assert [s.kind for s in walk] == ["walk", "walk"]
    assert walk[0].lines == [2, 4] and walk[1].lines == [5, 5]
    assert walk[0].lang == "python" and walk[0].code.startswith("def get(key):")
    assert not any(needs_files(s) for s in walk)


def test_box_is_clamped_to_the_image():
    (sc,) = wt.parse("a.png", "[90, 90, 30, 30] corner")
    assert sc.box == [90, 90, 10, 10]


@pytest.mark.parametrize("body", ["[1, 2, 3] three numbers", "[a, b, c, d] words", "[0, 0, 0, 10] empty",
                                  "[120, 0, 10, 10] off the image", "[1, 2, 3, 4]"])
def test_bad_image_steps(body):
    with pytest.raises(wt.WalkthroughError):
        wt.parse("a.png", body)


@pytest.mark.parametrize("steps", ["[0] zero", "[3-9] past the end", "[4-2] backwards", "[x] text"])
def test_bad_code_steps(steps):
    with pytest.raises(wt.WalkthroughError):
        wt.parse("python", f"a = 1\nb = 2\nc = 3\n---\n{steps}")


def test_walkthrough_limits():
    with pytest.raises(wt.WalkthroughError, match="at least one step"):
        wt.parse("a.png", "\n\n")
    with pytest.raises(wt.WalkthroughError, match="at most"):
        wt.parse("a.png", "\n".join(f"step {k}" for k in range(wt.MAX_STEPS + 1)))
    with pytest.raises(wt.WalkthroughError, match="code above"):
        wt.parse("python", "\n---\n[1] nothing")


def test_code_block_without_steps_stays_a_code_scene():
    (sc,) = plan("```walkthrough python\nprint(1)\n```\n")
    assert sc.kind == "code" and sc.text == "print(1)"


def test_code_fence_with_info_string_still_parses():
    scenes = plan("Hello there.\n```python title=demo\nprint(1)\n```\nBye now.")
    assert [s.kind for s in scenes] == ["text", "code", "text"]
    assert scenes[1].lang == "python" and scenes[1].text == "print(1)"


def test_ease_and_lerp_endpoints():
    assert wt.ease(-1) == 0 and wt.ease(0.5) == pytest.approx(0.5) and wt.ease(2) == 1
    assert all(wt.ease(a / 10) <= wt.ease((a + 1) / 10) for a in range(10))
    a, b = (0, 0, 900, 1600), (100, 200, 450, 800)
    assert wt.lerp_view(a, b, 0) == pytest.approx(a)
    assert wt.lerp_view(a, b, 1) == pytest.approx(b)


def test_view_frames_the_box_inside_the_stage():
    stage = (1800, 3200)
    box = (300, 900, 400, 200)
    x, y, w, h = wt.view_for(box, stage)
    assert h == pytest.approx(w * 1920 / 1080)
    assert 0 <= x and 0 <= y and x + w <= stage[0] + 1e-6 and y + h <= stage[1] + 1e-6
    assert x <= box[0] and box[0] + box[2] <= x + w and y <= box[1] and box[1] + box[3] <= y + h
    assert w >= stage[0] / wt.MAX_ZOOM - 1e-6  # zoom is capped
    assert wt.view_for(None, stage) == (0, 0, 1800, 3200)


def test_groups_split_consecutive_walkthroughs():
    scenes = plan(CODE_BLOCK + "\nA sentence.\n" + CODE_BLOCK)
    g = wt.groups(scenes)
    assert g == {0: (0, 0), 1: (0, 1), 3: (3, 0), 4: (3, 1)}


def test_frames_settle_and_repeat():
    pytest.importorskip("PIL")
    scenes = plan(CODE_BLOCK)
    stage, boxes = wt.code_stage(scenes[0].code, scenes)
    assert boxes[0] is not None and boxes[0][3] > boxes[1][3]  # three lines are taller than one
    views = [wt.view_for(b, stage.size) for b in boxes]
    header = wt._header(scenes[0], 0, 2)
    frames = list(wt.frames(stage, wt.overview(stage.size), views[0], boxes[0], (0, 0), header, 2.0, 1))
    assert len(frames) == 60
    assert all(len(f) == wt.W * wt.H * 3 for f in frames)
    assert frames[0] != frames[10]  # the camera moves
    assert frames[-1] is frames[-2]  # then holds without redrawing


def test_run_frames_needs_a_stdin_input(tmp_path):
    from tokenreel.safe_ffmpeg import run_frames

    with pytest.raises(ValueError, match="pipe:0"):
        run_frames(["ffmpeg", "-i", "x.mp4", "o.mp4"], iter(()), cwd=tmp_path)


def test_mcp_rejects_image_walkthroughs_but_takes_code():
    pytest.importorskip("mcp")
    from tokenreel.mcp_server import _no_images

    with pytest.raises(ValueError, match="walkthrough"):
        _no_images(plan(IMAGE_BLOCK))
    assert len(_no_images(plan(CODE_BLOCK))) == 2


def _duration(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)], text=True))


ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg")


@ffmpeg
def test_image_walkthrough_render(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    from tokenreel.render import render

    src = tmp_path / "script"
    (src / "images").mkdir(parents=True)
    Image.new("RGB", (800, 450), (200, 220, 240)).save(src / "images" / "arch.png")
    scenes = plan(IMAGE_BLOCK)
    video, captions = render(scenes, tmp_path / "out", base_dir=src)
    # every walkthrough step lasts at least the camera move
    assert _duration(video) >= 1.5 + 3 * 2.4 - 0.2
    assert captions.is_file()


@ffmpeg
def test_image_walkthrough_stays_in_the_script_folder(tmp_path):
    pytest.importorskip("PIL")
    from tokenreel.render import render
    from tokenreel.safe_ffmpeg import UnsafePath

    scenes = wt.parse("../secret.png", "[1, 1, 5, 5] escape")
    with pytest.raises(UnsafePath):
        render(scenes, tmp_path / "out", base_dir=tmp_path / "script")
