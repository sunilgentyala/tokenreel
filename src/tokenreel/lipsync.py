"""Lip sync: a presenter whose mouth moves with the narration.

Mouth shapes use the nine-shape set of Rhubarb Lip Sync (MIT, by Daniel Wolf), which comes from
the classic Hanna-Barbera and Preston Blair mouth charts used in 2D animation:

    A  closed, lips pressed (P, B, M)      E  slightly rounded (AO, ER)
    B  slightly open, teeth (K, S, T, EE)   F  puckered (UW, OW, W)
    C  open (EH, AE)                        G  upper teeth on lower lip (F, V)
    D  wide open (AA)                       H  tongue raised (long L)
                                            X  rest, between phrases

Where the shapes come from (``lipsync`` mode):

* ``words``: built in, offline, no dependency. Each word's letters are mapped to shapes and
  spread over the word's time, using the word timings TokenReel already has (calibrated from
  the narration length, or exact with ``--align``).
* ``rhubarb``: run the Rhubarb Lip Sync command line tool on the narration audio (with the
  script as its dialog hint). Reads the actual sound, CPU only, offline. You install it
  yourself; set TOKENREEL_RHUBARB if it is not on PATH.
* ``auto`` (default): rhubarb when it is installed, otherwise words.

Who is drawn: a built-in cartoon guide, or your own artwork as a folder of mouth images named
after the shapes (A.png ... F.png, optional G.png, H.png, X.png), the same naming Rhubarb's
own tools and many animation templates use, so existing mouth sets drop in.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .timing import Word

SHAPES = "ABCDEFGHX"
BASIC = "ABCDEF"
FALLBACK = {"G": "B", "H": "C", "X": "A"}  # used when a sprite folder lacks an optional shape
FPS = 30
MIN_CUE = 0.067  # two frames; shorter shapes flicker
REST_GAP = 0.12  # a pause between words at least this long shows the rest shape
MAX_SPRITE_BYTES = 5 * 1024 * 1024


class LipSyncError(ValueError):
    pass


@dataclass
class Cue:
    start: float
    end: float
    shape: str


# letter groups, longest first; weights make vowels hold longer than consonants
_UNITS = [
    ("igh", "D", 1.6), ("oo", "F", 1.6), ("ou", "F", 1.6), ("ow", "F", 1.5), ("oa", "E", 1.6),
    ("oe", "F", 1.5), ("wh", "F", 1.0), ("qu", "F", 1.0), ("ee", "B", 1.5), ("ea", "B", 1.5),
    ("ey", "B", 1.4), ("ie", "D", 1.5), ("ai", "C", 1.5), ("ay", "C", 1.5), ("ar", "D", 1.6),
    ("ah", "D", 1.6), ("au", "D", 1.6), ("aw", "D", 1.6), ("er", "E", 1.5), ("ir", "E", 1.5),
    ("ur", "E", 1.5), ("or", "E", 1.6), ("ph", "G", 1.0), ("th", "B", 1.0), ("sh", "B", 1.0),
    ("ch", "B", 1.0), ("ll", "H", 1.2), ("ck", "B", 0.8), ("ng", "B", 0.8),
    ("a", "C", 1.4), ("e", "C", 1.2), ("i", "C", 1.2), ("o", "E", 1.4), ("u", "E", 1.2),
    ("y", "B", 1.0), ("w", "F", 1.0), ("m", "A", 1.1), ("b", "A", 1.1), ("p", "A", 1.1),
    ("f", "G", 1.0), ("v", "G", 1.0), ("l", "H", 1.0),
]


def word_shapes(word: str) -> list[tuple[str, float]]:
    """Mouth shapes for one written word, with relative durations. Letters only; a silent
    final e is skipped. Consecutive identical shapes are merged."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouy":
        w = w[:-1]
    out: list[tuple[str, float]] = []
    i = 0
    while i < len(w):
        for unit, shape, weight in _UNITS:
            if w.startswith(unit, i):
                i += len(unit)
                break
        else:  # any other consonant: teeth together, slightly open
            shape, weight = "B", 0.8
            i += 1
        if out and out[-1][0] == shape:
            out[-1] = (shape, out[-1][1] + weight)
        else:
            out.append((shape, weight))
    return out


def _merge_short(cues: list[Cue], min_len: float) -> list[Cue]:
    """Fold cues shorter than min_len into their neighbour and join equal neighbours."""
    out: list[Cue] = []
    for c in cues:
        if c.end - c.start <= 1e-9:
            continue
        if out and (out[-1].shape == c.shape or c.end - c.start < min_len):
            out[-1].end = c.end
        elif out and out[-1].end - out[-1].start < min_len:
            out[-1] = Cue(out[-1].start, c.end, c.shape)
        else:
            out.append(Cue(c.start, c.end, c.shape))
    return out


def cues_from_words(words: list[Word], total: float, min_len: float = MIN_CUE) -> list[Cue]:
    """A mouth timeline covering 0..total from word timings (offline, built in)."""
    cues: list[Cue] = []
    t = 0.0
    for w in sorted(words, key=lambda x: x.start):
        start, end = max(w.start, t), min(max(w.end, w.start), total)
        if end <= start:
            continue
        if start - t >= REST_GAP or not cues:
            cues.append(Cue(t, start, "X"))
        elif cues:
            cues[-1].end = start  # tiny gap: hold the last shape
        parts = word_shapes(w.text) or [("B", 1.0)]
        weight = sum(p[1] for p in parts)
        pos = start
        for shape, wt in parts:
            nxt = pos + (end - start) * wt / weight
            cues.append(Cue(pos, nxt, shape))
            pos = nxt
        t = end
    if t < total:
        cues.append(Cue(t, total, "X"))
    return _merge_short(cues, min_len)


# ---- Rhubarb Lip Sync (optional, external, MIT) ----

def find_rhubarb() -> str | None:
    exe = os.environ.get("TOKENREEL_RHUBARB") or shutil.which("rhubarb")
    return exe if exe and Path(exe).is_file() else None


def resolve_mode(mode: str = "auto") -> str:
    if mode not in {"auto", "words", "rhubarb"}:
        raise LipSyncError("lipsync mode must be auto, words or rhubarb")
    if mode == "auto":
        return "rhubarb" if find_rhubarb() else "words"
    if mode == "rhubarb" and not find_rhubarb():
        raise LipSyncError("rhubarb was not found; install Rhubarb Lip Sync and put it on PATH "
                           "or set TOKENREEL_RHUBARB, or use --lipsync words")
    return mode


def parse_rhubarb(data: str | dict, offset: float = 0.0) -> list[Cue]:
    """Read Rhubarb's JSON export (``-f json``): {"mouthCues": [{"start", "end", "value"}]}."""
    doc = json.loads(data) if isinstance(data, str) else data
    cues = []
    for c in doc.get("mouthCues", []):
        shape = str(c.get("value", "X")).upper()
        if shape not in SHAPES:
            raise LipSyncError(f"unknown mouth shape from rhubarb: {shape!r}")
        start, end = float(c["start"]) + offset, float(c["end"]) + offset
        if end > start:
            cues.append(Cue(round(start, 3), round(end, 3), shape))
    return cues


def rhubarb_cues(wav: Path, dialog: str = "", offset: float = 0.0, timeout: int = 600) -> list[Cue]:
    """Run Rhubarb on a wav (inside the render's work folder) and return its cues."""
    exe = find_rhubarb()
    if not exe:
        raise LipSyncError("rhubarb was not found")
    wav = Path(wav).resolve()
    if wav.suffix.lower() not in {".wav", ".ogg"}:
        raise LipSyncError("rhubarb reads .wav or .ogg audio")
    out = wav.with_name(wav.stem + ".mouth.json")
    cmd = [exe, "-f", "json", "--extendedShapes", "GHX", "-o", str(out)]
    if dialog.strip():
        txt = wav.with_name(wav.stem + ".dialog.txt")
        txt.write_text(dialog, encoding="utf-8")
        cmd += ["-d", str(txt)]
    cmd.append(str(wav))
    subprocess.run(cmd, check=True, capture_output=True, timeout=timeout, shell=False, cwd=wav.parent)
    return parse_rhubarb(out.read_text(encoding="utf-8"), offset)


def stitch(cues: list[Cue], total: float) -> list[Cue]:
    """Sort cues, fill gaps with rest and clip to 0..total."""
    out: list[Cue] = []
    t = 0.0
    for c in sorted(cues, key=lambda c: c.start):
        s, e = max(c.start, t), min(c.end, total)
        if e <= s:
            continue
        if s > t:
            out.append(Cue(t, s, "X"))
        out.append(Cue(s, e, c.shape))
        t = e
    if t < total:
        out.append(Cue(t, total, "X"))
    return _merge_short(out, MIN_CUE)


# ---- drawing ----

def blinks(total: float) -> list[tuple[float, float]]:
    """Deterministic, slightly irregular blinks (start, end)."""
    out, t, k = [], 1.6, 0
    while t < total:
        out.append((t, min(total, t + 0.13)))
        k += 1
        t += 2.9 + (k * 0.77) % 1.6
    return out


def draw_guide(shape: str, blink: bool = False, size: int = 320):
    """The built-in presenter: a friendly flat character on a round plate, drawn at 2x and
    scaled down for smooth edges. Returns an RGBA image."""
    from PIL import Image, ImageDraw

    S = size * 2
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    u = S / 100  # drawing unit: 1 percent of the plate
    d.ellipse((2 * u, 2 * u, 98 * u, 98 * u), fill=(14, 18, 36, 235), outline=(45, 212, 191, 255), width=int(2.2 * u))
    d.ellipse((24 * u, 74 * u, 76 * u, 118 * u), fill=(56, 120, 220, 255))  # shoulders
    d.rectangle((44 * u, 64 * u, 56 * u, 80 * u), fill=(232, 182, 140, 255))  # neck
    d.ellipse((26 * u, 16 * u, 74 * u, 72 * u), fill=(244, 198, 156, 255))  # face
    d.chord((24 * u, 10 * u, 76 * u, 50 * u), 180, 360, fill=(58, 40, 52, 255))  # hair
    d.ellipse((22 * u, 40 * u, 28 * u, 52 * u), fill=(232, 182, 140, 255))  # ears
    d.ellipse((72 * u, 40 * u, 78 * u, 52 * u), fill=(232, 182, 140, 255))
    for ex in (40, 60):
        if blink:
            d.line(((ex - 4.5) * u, 42 * u, (ex + 4.5) * u, 42 * u), fill=(40, 30, 40, 255), width=int(1.6 * u))
        else:
            d.ellipse(((ex - 4.5) * u, 37 * u, (ex + 4.5) * u, 47 * u), fill=(255, 255, 255, 255))
            d.ellipse(((ex - 2.2) * u, 39.5 * u, (ex + 2.2) * u, 45.5 * u), fill=(34, 30, 48, 255))
        d.line(((ex - 5) * u, 33 * u, (ex + 5) * u, 32 * u), fill=(58, 40, 52, 255), width=int(1.4 * u))
    d.ellipse((32 * u, 50 * u, 38 * u, 54 * u), fill=(242, 170, 150, 255))  # cheeks
    d.ellipse((62 * u, 50 * u, 68 * u, 54 * u), fill=(242, 170, 150, 255))
    _mouth(d, shape, 50 * u, 60 * u, u)
    return img.resize((size, size), Image.LANCZOS)


def _mouth(d, shape: str, cx: float, cy: float, u: float) -> None:
    lip, dark, teeth, tongue = (176, 72, 80, 255), (60, 16, 28, 255), (250, 250, 250, 255), (220, 96, 110, 255)

    def opening(w, h):
        box = (cx - w * u, cy - h * u, cx + w * u, cy + h * u)
        d.ellipse(box, fill=dark, outline=lip, width=int(1.2 * u))
        return box

    if shape == "X":
        d.arc((cx - 7 * u, cy - 5 * u, cx + 7 * u, cy + 3 * u), 20, 160, fill=lip, width=int(1.4 * u))
    elif shape == "A":
        d.line((cx - 6.5 * u, cy, cx + 6.5 * u, cy), fill=lip, width=int(2.2 * u))
    elif shape == "B":
        d.rounded_rectangle((cx - 7 * u, cy - 2.2 * u, cx + 7 * u, cy + 2.2 * u), int(2 * u), fill=dark, outline=lip,
                            width=int(1.2 * u))
        d.rectangle((cx - 5.5 * u, cy - 1.2 * u, cx + 5.5 * u, cy + 0.1 * u), fill=teeth)
    elif shape == "C":
        box = opening(7.5, 4.5)
        d.rectangle((cx - 5 * u, box[1] + 1.2 * u, cx + 5 * u, box[1] + 2.6 * u), fill=teeth)
    elif shape == "D":
        box = opening(8.5, 7.5)
        d.rectangle((cx - 5.5 * u, box[1] + 1.4 * u, cx + 5.5 * u, box[1] + 3 * u), fill=teeth)
        d.ellipse((cx - 5 * u, cy + 2 * u, cx + 5 * u, cy + 7 * u), fill=tongue)
    elif shape == "E":
        opening(5.5, 4.5)
    elif shape == "F":
        d.ellipse((cx - 3.4 * u, cy - 3.4 * u, cx + 3.4 * u, cy + 3.4 * u), fill=dark, outline=lip, width=int(1.8 * u))
    elif shape == "G":
        d.line((cx - 6 * u, cy + 1.5 * u, cx + 6 * u, cy + 1.5 * u), fill=lip, width=int(2 * u))
        d.rectangle((cx - 4.5 * u, cy - 1.5 * u, cx + 4.5 * u, cy + 1 * u), fill=teeth)
    elif shape == "H":
        box = opening(6.5, 5)
        d.ellipse((cx - 3.5 * u, box[1] + 0.8 * u, cx + 3.5 * u, box[1] + 4.6 * u), fill=tongue)
    else:
        raise LipSyncError(f"unknown mouth shape {shape!r}")


def load_sprites(folder: str | Path, size: int = 320) -> dict[str, object]:
    """Load your own mouth artwork: A.png ... F.png required, G.png, H.png and X.png optional.
    Each image is re-encoded (metadata dropped, non-images rejected) and fitted to size."""
    from PIL import Image

    root = Path(folder).resolve()
    if not root.is_dir():
        raise LipSyncError(f"presenter folder not found: {folder}")
    found = {p.stem.upper(): p for p in root.iterdir() if p.suffix.lower() == ".png" and p.stem.upper() in SHAPES}
    missing = [s for s in BASIC if s not in found]
    if missing:
        raise LipSyncError(f"presenter folder needs {', '.join(m + '.png' for m in missing)} (Rhubarb shape names)")
    out = {}
    for shape, path in found.items():
        if path.resolve().parent != root or path.stat().st_size > MAX_SPRITE_BYTES:
            raise LipSyncError(f"{path.name}: must be a file in the folder, at most 5 MB")
        try:
            with Image.open(path) as im:
                im = im.convert("RGBA")
                im.thumbnail((size, size), Image.LANCZOS)
        except OSError:
            raise LipSyncError(f"{path.name} is not a readable PNG image") from None
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
        out[shape] = canvas
    for shape, alt in FALLBACK.items():
        out.setdefault(shape, out[alt])
    return out


def timeline(cues: list[Cue], total: float, blink: bool = True) -> list[tuple[str, bool, int]]:
    """Frame-exact runs of (shape, eyes closed, frame count) covering 0..total."""
    n = max(1, round(total * FPS))
    shape_at = ["X"] * n
    for c in cues:
        for f in range(max(0, round(c.start * FPS)), min(n, round(c.end * FPS))):
            shape_at[f] = c.shape
    closed = [False] * n
    if blink:
        for s, e in blinks(total):
            for f in range(round(s * FPS), min(n, max(round(s * FPS) + 1, round(e * FPS)))):
                closed[f] = True
    runs: list[tuple[str, bool, int]] = []
    for f in range(n):
        key = (shape_at[f], closed[f])
        if runs and runs[-1][:2] == key:
            runs[-1] = (key[0], key[1], runs[-1][2] + 1)
        else:
            runs.append((key[0], key[1], 1))
    return runs


def write_track(cues: list[Cue], total: float, work: Path, sprites: dict | None = None, size: int = 320,
                prefix: str = "mouth") -> str:
    """Write one PNG per mouth state plus an ffmpeg concat list that plays them in time.
    Returns the list's file name (relative to work). Only a few dozen small images are
    written, however long the video."""
    work = Path(work)
    drawn: dict[tuple[str, bool], str] = {}
    lines = []
    for shape, closed, count in timeline(cues, total, blink=sprites is None):
        key = (shape, closed)
        if key not in drawn:
            name = f"{prefix}_{shape}{'_blink' if closed else ''}.png"
            img = sprites[shape] if sprites is not None else draw_guide(shape, closed, size)
            img.save(work / name)
            drawn[key] = name
        lines += [f"file '{drawn[key]}'", f"duration {count / FPS:.6f}"]
    lines.append(lines[-2])  # concat demuxer: repeat the last file so its duration is kept
    (work / f"{prefix}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"{prefix}.txt"


def presenter_position(size: int, side: str = "right", frame=(1080, 1920)) -> tuple[int, int]:
    """Where the presenter sits: low on the right (or left), clear of the progress bar and
    keyword chips."""
    if side not in {"right", "left"}:
        raise LipSyncError("presenter side must be right or left")
    w, h = frame
    x = w - size - 40 if side == "right" else 40
    return x, h - size - 330


def _hex_color(value: str) -> str:
    v = value.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", v):
        raise LipSyncError("background must be a hex colour such as 00b140")
    return "0x" + v.lower()


def make_clip(src: str | Path, output: str | Path, text: str = "", presenter: str = "builtin", mode: str = "auto",
              size: int = 720, background: str = "00b140") -> Path:
    """Standalone talking presenter: your recording in, a square mp4 of the presenter speaking
    it out, on a flat background (green by default, ready to key out in an editor).

    Mouth shapes come from Rhubarb when installed (mode auto or rhubarb); otherwise from word
    timings: exact ones from faster-whisper when the align extra is installed, else your --text
    spread over the recording's length (approximate)."""
    from tempfile import TemporaryDirectory

    from .audio2video import stage_audio
    from .safe_ffmpeg import run

    if not 240 <= size <= 1080 or size % 2:
        raise LipSyncError("size must be an even number from 240 to 1080")
    color = _hex_color(background)
    target = Path(output).resolve()
    if target.suffix.lower() != ".mp4" or target.exists():
        raise LipSyncError("choose a new .mp4 output path")
    mode = resolve_mode(mode)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        work = Path(tmp)
        voice, wav = stage_audio(src, work)
        import wave

        with wave.open(str(wav), "rb") as w:
            total = w.getnframes() / w.getframerate()
        if mode == "rhubarb":
            cues = rhubarb_cues(wav, text)
        else:
            cues = cues_from_words(_words_for(wav, text, total), total)
        sprites = load_sprites(presenter, size) if presenter != "builtin" else None
        track = write_track(stitch(cues, total), total, work, sprites, size)
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file", "-f", "concat", "-safe", "1",
             "-i", track, "-protocol_whitelist", "file", "-i", voice, "-filter_complex",
             (f"color=c={color}:s={size}x{size}:r={FPS}[bg];[0:v]fps={FPS},format=rgba[p];"
             "[bg][p]overlay=0:0:format=auto:shortest=1,format=yuv420p[v]"),
             "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac",
             "-shortest", "out.mp4"], cwd=work, timeout=1200)
        (work / "out.mp4").rename(target)
    return target


def _words_for(wav: Path, text: str, total: float) -> list[Word]:
    """Word timings for a recording: recognised locally if faster-whisper is installed, else the
    given text spread evenly by length over the recording."""
    from importlib.util import find_spec

    if find_spec("faster_whisper") is not None:
        from .align import transcribe

        words, _ = transcribe(wav)
        if words:
            return words
    if not text.strip():
        raise LipSyncError("no word timings: install the align extra (faster-whisper) or Rhubarb, "
                           "or pass the script with --text")
    from .timing import spoken_form
    from .tts import calibrated_words

    return calibrated_words(spoken_form(text), total * 0.96, offset=total * 0.02)
