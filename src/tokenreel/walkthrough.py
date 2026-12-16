"""Animated walkthroughs: a guided camera over a screenshot, diagram or code file.

Each step of a walkthrough is narrated like any other scene. While its narration plays, the
camera eases from the previous step's region to this one, the rest of the picture dims behind
a spotlight, a numbered callout marks the region and a cursor glides over and clicks. The
idea follows the auto-zoom of screen recorders such as Screen Studio and Screenize, but it is
driven by your script instead of a recording, and it runs on Pillow and the hardened ffmpeg
wrapper, with no extra dependency.

Script syntax (a fenced block)::

    ```walkthrough images/architecture.png
    The request path, end to end.
    [4, 10, 40, 22] The client calls the load balancer.
    [52, 10, 44, 22] It forwards to one of three app servers.
    ```

Boxes are ``[x, y, width, height]`` in percent of the image. A line without a box shows the
whole picture. For code, put the code first, then a line with ``---``, then steps whose
targets are line numbers (``[3]`` or ``[3-5]``)::

    ```walkthrough python
    def get(key):
        if key in cache:
            return cache[key]
        return db.read(key)
    ---
    [2-3] A hit is served from memory.
    [4] A miss goes to the database.
    ```
"""
from __future__ import annotations

import math
import re
import textwrap
from pathlib import Path

from .segment import Scene, keywords

W, H = 1080, 1920
FPS = 30
MOVE = 0.9  # seconds the camera takes to reach a step
FADE = 0.35  # spotlight fade-in after the camera arrives
RIPPLE = 0.45  # click ripple after the cursor arrives
MAX_STEPS = 12
MAX_ZOOM = 3.0  # never magnify more than this over the overview, so text stays sharp
CODE_COLS = 60
CODE_LINES = 60
ACCENT = (45, 212, 191)
_IMG = (".png", ".jpg", ".jpeg")
_TARGET = re.compile(r"^\[([^\]]*)\]\s*(.*)$")


class WalkthroughError(ValueError):
    pass


def _numbers(raw: str) -> list[float]:
    try:
        return [float(x) for x in re.split(r"[,\s]+", raw.strip()) if x]
    except ValueError:
        raise WalkthroughError(f"walkthrough target must be numbers: [{raw}]") from None


def _image_box(raw: str) -> list[float]:
    nums = _numbers(raw)
    if len(nums) != 4:
        raise WalkthroughError(f"an image step needs [x, y, width, height] in percent, got [{raw}]")
    x, y, w, h = nums
    if not (0 <= x < 100 and 0 <= y < 100 and w > 0 and h > 0):
        raise WalkthroughError(f"box out of range (percent of the image): [{raw}]")
    return [x, y, min(w, 100 - x), min(h, 100 - y)]


def _line_range(raw: str, n_lines: int) -> list[int]:
    m = re.fullmatch(r"\s*(?:lines?\s+)?(\d+)\s*(?:-\s*(\d+))?\s*", raw, re.IGNORECASE)
    if not m:
        raise WalkthroughError(f"a code step needs a line number or range such as [3] or [3-5], got [{raw}]")
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if not 1 <= a <= b <= n_lines:
        raise WalkthroughError(f"lines [{raw}] are outside the code (1-{n_lines})")
    return [a, b]


def parse(arg: str, body: str) -> list[Scene]:
    """Turn one ```walkthrough block into one scene per step (kind "walk")."""
    image = arg if arg.lower().endswith(_IMG) else ""
    lang = "" if image else arg.split()[0] if arg.split() else ""
    code = ""
    if image:
        step_lines = body.splitlines()
    else:
        parts = re.split(r"(?m)^---[ \t]*$", body, maxsplit=1)
        if len(parts) < 2:
            # no steps given: behave like an ordinary code block
            return [Scene("code", body.rstrip(), keywords(body), lang)]
        code, step_lines = parts[0].rstrip("\n"), parts[1].splitlines()
        if not code.strip():
            raise WalkthroughError("a code walkthrough needs code above the --- line")
    n_code = len(code.splitlines())
    if n_code > CODE_LINES:
        raise WalkthroughError(f"code walkthroughs take at most {CODE_LINES} lines")
    scenes: list[Scene] = []
    for raw in step_lines:
        line = raw.strip()
        if not line:
            continue
        m = _TARGET.match(line)
        target, text = (m.group(1), m.group(2).strip()) if m else ("", line)
        if not text:
            raise WalkthroughError(f"step has no narration: {line}")
        sc = Scene("walk", text, keywords(text), lang, src=image, code=code)
        if m and image:
            sc.box = _image_box(target)
        elif m:
            sc.lines = _line_range(target, n_code)
        scenes.append(sc)
    if not scenes:
        raise WalkthroughError("a walkthrough needs at least one step")
    if len(scenes) > MAX_STEPS:
        raise WalkthroughError(f"a walkthrough takes at most {MAX_STEPS} steps")
    for k, sc in enumerate(scenes, 1):
        sc.step, sc.of = k, len(scenes)
    return scenes


# ---- camera math (pure, no Pillow) ----

def ease(t: float) -> float:
    """Ease in and out (cubic), clamped to 0..1."""
    t = min(1.0, max(0.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def overview(stage: tuple[int, int]) -> tuple[float, float, float, float]:
    return (0.0, 0.0, float(stage[0]), float(stage[1]))


def view_for(box: tuple[float, float, float, float] | None, stage: tuple[int, int]) -> tuple[float, float, float, float]:
    """Camera rectangle (x, y, w, h) in stage pixels, 9:16 like the output, that frames box
    with some room around it and keeps the box a little above centre (captions sit low)."""
    sw, sh = stage
    if not box:
        return overview(stage)
    bx, by, bw, bh = box
    vw = max(bw * 1.5, bh * 1.5 * W / H, sw / MAX_ZOOM)
    vw = min(vw, sw)
    vh = vw * H / W
    if vh > sh:
        vh, vw = sh, sh * W / H
    cx, cy = bx + bw / 2, by + bh / 2 + vh * 0.06
    x = min(max(cx - vw / 2, 0.0), sw - vw)
    y = min(max(cy - vh / 2, 0.0), sh - vh)
    return (x, y, vw, vh)


def lerp_view(a, b, t: float):
    """Move the camera from a to b: centre moves linearly, width moves geometrically, which
    reads as a steady zoom instead of a rush at the end."""
    e = ease(t)
    acx, acy = a[0] + a[2] / 2, a[1] + a[3] / 2
    bcx, bcy = b[0] + b[2] / 2, b[1] + b[3] / 2
    w = a[2] * (b[2] / a[2]) ** e
    h = w * H / W  # every view is 9:16
    cx, cy = acx + (bcx - acx) * e, acy + (bcy - acy) * e
    return (cx - w / 2, cy - h / 2, w, h)


def _inside(view, stage):
    """Keep a camera rectangle on the stage (rounding can push it a hair past the edge)."""
    x, y, w, h = view
    w, h = min(w, stage[0]), min(h, stage[1])
    return (min(max(x, 0.0), stage[0] - w), min(max(y, 0.0), stage[1] - h), w, h)


def to_screen(box, view) -> tuple[float, float, float, float]:
    """Map a stage-pixel box into output pixels for the given camera view."""
    s = W / view[2]
    return ((box[0] - view[0]) * s, (box[1] - view[1]) * s, box[2] * s, box[3] * s)


def frame_count(duration: float) -> int:
    return max(1, round(duration * FPS))


# ---- stages (Pillow) ----

def _font(names, size):
    from .render import _font as f

    return f(names, size)


def _stage(pic, background=None, max_width: int = 2400):
    """Place a picture on a 9:16 canvas big enough to show all of it, with a blurred (or
    theme) fill around it. Returns (stage, offset_x, offset_y, scale)."""
    from PIL import Image, ImageFilter

    iw, ih = pic.size
    sw = max(iw, math.ceil(ih * W / H)) * 1.08
    scale = min(1.0, max_width / sw)
    if scale < 1.0:
        pic = pic.resize((max(1, int(iw * scale)), max(1, int(ih * scale))), Image.LANCZOS)
        iw, ih = pic.size
        sw *= scale
    sw = int(sw) // 2 * 2
    sh = int(sw * H / W) // 2 * 2
    if background is None:
        k = max(sw / iw, sh / ih)
        bg = pic.resize((max(1, int(iw * k)), max(1, int(ih * k))), Image.BILINEAR)
        bg = bg.crop(((bg.width - sw) // 2, (bg.height - sh) // 2, (bg.width - sw) // 2 + sw, (bg.height - sh) // 2 + sh))
        bg = bg.filter(ImageFilter.GaussianBlur(max(8, sw // 60)))
        bg = Image.eval(bg, lambda v: int(v * 0.55))
    else:
        bg = background.resize((sw, sh))
    ox, oy = (sw - iw) // 2, (sh - ih) // 2
    bg.paste(pic, (ox, oy))
    return bg.convert("RGB"), ox, oy, scale


def image_stage(path: Path, scenes: list[Scene]):
    """Stage for an image walkthrough, plus each step's box in stage pixels (None = overview)."""
    from PIL import Image

    with Image.open(path) as im:
        pic = im.convert("RGB")
    iw, ih = pic.size
    stage, ox, oy, s = _stage(pic)
    boxes = []
    for sc in scenes:
        if sc.box:
            x, y, w, h = sc.box
            boxes.append((ox + x / 100 * iw * s, oy + y / 100 * ih * s, w / 100 * iw * s, h / 100 * ih * s))
        else:
            boxes.append(None)
    return stage, boxes


def code_stage(code: str, scenes: list[Scene]):
    """Draw the code once, large, with line numbers and colours, and return it as a stage."""
    from PIL import Image, ImageDraw

    from .render import _MONO, THEME, _code_line, _gradient

    lines = code.expandtabs(4).splitlines()
    f = _font(_MONO, 44)
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    cw = probe.textlength("M", font=f)
    lh, margin, gutter = 66, 60, int(cw * 4)
    width = int(margin * 2 + gutter + cw * min(CODE_COLS, max((len(x) for x in lines), default=1) + 1))
    height = margin * 2 + lh * len(lines)
    pic = Image.new("RGB", (max(width, 600), height), (12, 18, 30))
    d = ImageDraw.Draw(pic)
    accent = THEME["code"][2]
    for n, line in enumerate(lines, 1):
        y = margin + (n - 1) * lh
        d.text((margin, y), f"{n:>3}", fill=(100, 112, 134), font=f)
        shown = line if len(line) <= CODE_COLS else line[: CODE_COLS - 1] + "…"
        _code_line(d, (margin + gutter, y), shown, f, accent)
    top, bottom = THEME["code"][0], THEME["code"][1]
    stage, ox, oy, s = _stage(pic, background=_gradient(top, bottom))
    boxes = []
    for sc in scenes:
        if sc.lines:
            a, b = sc.lines
            y0 = margin + (a - 1) * lh - 10
            boxes.append((ox + (margin - 16) * s, oy + y0 * s, (pic.width - 2 * margin + 32) * s, ((b - a + 1) * lh + 14) * s))
        else:
            boxes.append(None)
    return stage, boxes


# ---- frames ----

def _header(scene: Scene, index: int, total: int):
    """Badge, step counter, step text card and progress bar: fixed for the whole step."""
    from PIL import Image, ImageDraw

    from .render import _BODY, _SANS

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    f_badge = _font(_SANS, 40)
    label = "WALKTHROUGH"
    bw = int(d.textlength(label, font=f_badge)) + 72
    d.rounded_rectangle((70, 110, 70 + bw, 190), 40, fill=(*ACCENT, 255))
    d.text((106, 124), label, fill=(12, 12, 24), font=f_badge)
    d.text((W - 70, 124), f"{scene.step}/{scene.of}", fill=(255, 255, 255, 220), font=f_badge, anchor="ra")
    f = _font(_BODY, 50)
    body = "\n".join(textwrap.wrap(scene.text, 34)[:3])
    box = d.multiline_textbbox((0, 0), body, font=f, spacing=16)
    d.rounded_rectangle((60, 220, W - 60, 220 + (box[3] - box[1]) + 64), 32, fill=(8, 10, 22, 205),
                        outline=(*ACCENT, 160), width=3)
    d.multiline_text((96, 248), body, fill=(246, 247, 252), font=f, spacing=16)
    d.rounded_rectangle((70, H - 130, W - 70, H - 112), 9, fill=(255, 255, 255, 40))
    d.rounded_rectangle((70, H - 130, 70 + int((W - 140) * (index + 1) / total), H - 112), 9, fill=(*ACCENT, 255))
    return img


_CURSOR = [(0, 0), (0, 44), (11, 34), (19, 52), (27, 48), (19, 31), (34, 31)]


def _center(box) -> tuple[float, float]:
    return (box[0] + box[2] / 2, box[1] + box[3] / 2)


def _overlay(t: float, view, box, start, number: int):
    """Spotlight, outline, numbered callout, cursor and click ripple at time t of a step.
    box and start (where the cursor sets off) are in stage pixels."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if box is None:
        return img
    d = ImageDraw.Draw(img, "RGBA")
    x, y, w, h = to_screen(box, view)
    a = ease((t - MOVE * 0.7) / FADE)
    if a > 0:
        d.rectangle((0, 0, W, H), fill=(0, 0, 0, int(150 * a)))
        hole = Image.new("L", (W, H), 0)
        ImageDraw.Draw(hole).rounded_rectangle((x - 10, y - 10, x + w + 10, y + h + 10), 26, fill=255)
        img.paste((0, 0, 0, 0), mask=hole)
        d = ImageDraw.Draw(img, "RGBA")
        d.rounded_rectangle((x - 10, y - 10, x + w + 10, y + h + 10), 26, outline=(*ACCENT, int(255 * a)), width=6)
        cx, cy = min(max(x - 10, 60), W - 60), min(max(y - 10, 360), H - 200)
        d.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), fill=(*ACCENT, int(255 * a)))
        d.text((cx, cy), str(number), fill=(12, 12, 24, int(255 * a)), font=_font(["DejaVuSans-Bold.ttf", "arialbd.ttf"], 38),
               anchor="mm")
    # cursor glides (in picture space, so it rides along with the camera) to this target, then clicks
    tx, ty = x + w / 2, y + h / 2
    (bx, by), e = _center(box), ease(t / MOVE)
    px, py, _, _ = to_screen((start[0] + (bx - start[0]) * e, start[1] + (by - start[1]) * e, 0, 0), view)
    r = (t - MOVE) / RIPPLE
    if 0 <= r <= 1:
        rad = 18 + 70 * r
        d.ellipse((tx - rad, ty - rad, tx + rad, ty + rad), outline=(255, 255, 255, int(220 * (1 - r))), width=5)
    pts = [(px + u, py + v) for u, v in _CURSOR]
    d.polygon([(u + 3, v + 4) for u, v in pts], fill=(0, 0, 0, 110))
    d.polygon(pts, fill=(255, 255, 255, 255), outline=(15, 15, 25, 255))
    return img


def frames(stage, view_from, view_to, box, start, header, duration: float, number: int):
    """Yield raw RGB frames for one step. Once every motion has settled the last frame is
    repeated, so a long narration costs almost nothing to draw."""
    from PIL import Image

    settle = MOVE + max(FADE, RIPPLE) + 0.05
    last = None
    for n in range(frame_count(duration)):
        t = n / FPS
        if last is not None and t > settle:
            yield last
            continue
        view = _inside(lerp_view(view_from, view_to, t / MOVE), stage.size)
        frame = stage.resize((W, H), Image.BILINEAR, box=(view[0], view[1], view[0] + view[2], view[1] + view[3]))
        frame = frame.convert("RGBA")
        frame.alpha_composite(_overlay(t, view, box, start, number))
        frame.alpha_composite(header)
        last = frame.convert("RGB").tobytes()
        yield last


class Walk:
    """Stage and camera plan for one walkthrough (all its steps)."""

    def __init__(self, scenes: list[Scene], base_dir: str | Path | None, work: Path, key: int):
        if scenes[0].src:
            if base_dir is None:
                raise ValueError("image walkthroughs need the script's folder (base_dir)")
            from .render import prepare_image

            name, _, _ = prepare_image(scenes[0].src, base_dir, work, key)
            self.stage, self.boxes = image_stage(work / name, scenes)
        else:
            self.stage, self.boxes = code_stage(scenes[0].code, scenes)
        self.views = [view_for(b, self.stage.size) for b in self.boxes]

    def segment(self, work: Path, i: int, k: int, scene: Scene, dur: float, index: int, total: int) -> str:
        """Encode step k (0-based) of this walkthrough as seg{i}.mp4 in work."""
        from .safe_ffmpeg import run_frames

        prev_view = self.views[k - 1] if k else overview(self.stage.size)
        if k and self.boxes[k - 1]:
            start = _center(self.boxes[k - 1])
        else:  # first target: the cursor comes in from the lower middle of the shot
            start = (prev_view[0] + prev_view[2] / 2, prev_view[1] + prev_view[3] * 0.85)
        seg = f"seg{i:03}.mp4"
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "pipe",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
               "-t", f"{dur:.3f}", "-r", str(FPS), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", seg]
        run_frames(cmd, frames(self.stage, prev_view, self.views[k], self.boxes[k], start,
                               _header(scene, index, total), dur, scene.step), cwd=work)
        return seg


def groups(scenes: list[Scene]) -> dict[int, tuple[int, int]]:
    """Map each walk scene index to (first scene index of its walkthrough, step offset)."""
    out: dict[int, tuple[int, int]] = {}
    start = -1
    for i, sc in enumerate(scenes):
        if sc.kind != "walk":
            continue
        if sc.step == 1 or start < 0:
            start = i
        out[i] = (start, i - start)
    return out
