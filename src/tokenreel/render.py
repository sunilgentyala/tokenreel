"""Frame rendering with Pillow (extra: render) and assembly through safe_ffmpeg.

Portrait 1080x1920 for Shorts and Reels. Each scene becomes one PNG; the concat list
and ffmpeg call stay inside a confined working directory.
"""
from __future__ import annotations

import math
import shutil
import textwrap
import wave
from pathlib import Path

from .safe_ffmpeg import run
from .segment import Scene
from .timing import estimate_timings

W, H = 1080, 1920
# kind -> (gradient top, gradient bottom, accent, badge label)
THEME = {
    "text": ((16, 18, 40), (44, 28, 84), (167, 139, 250), "EXPLAINER"),
    "code": ((8, 14, 24), (16, 40, 44), (52, 211, 153), "CODE"),
    "math": ((28, 14, 44), (74, 32, 64), (251, 191, 36), "MATH"),
    "flow": ((8, 22, 44), (14, 58, 92), (56, 189, 248), "FLOW"),
    "image": ((8, 8, 16), (24, 12, 40), (244, 114, 182), "IMAGE"),
}
_SANS = ["segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]
_BODY = ["segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"]
_MONO = ["consola.ttf", "DejaVuSansMono.ttf", "cour.ttf"]
_KW = {"def", "class", "return", "import", "from", "if", "else", "elif", "for", "while", "in",
       "const", "let", "var", "function", "async", "await", "try", "except", "with", "as", "None",
       "True", "False", "print", "self"}


def _font(names, size):
    from PIL import ImageFont

    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _gradient(top, bottom):
    from PIL import Image

    col = Image.linear_gradient("L").resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), bottom), Image.new("RGB", (W, H), top), col)


def _code_line(d, xy, line, font, accent):
    """Tiny highlighter: keywords accent, strings amber, comments grey, rest white."""
    import re

    x, y = xy
    for tok in re.findall(r"#.*|\"[^\"]*\"|'[^']*'|\w+|\W", line):
        if tok.startswith("#"):
            fill = (130, 140, 160)
        elif tok[0] in "\"'":
            fill = (251, 191, 36)
        elif tok in _KW:
            fill = accent
        else:
            fill = (232, 236, 244)
        d.text((x, y), tok, fill=fill, font=font)
        x += d.textlength(tok, font=font)


def draw_scene(scene: Scene, path: Path, index: int = 0, total: int = 1, overlay: bool = False) -> None:
    """Draw one scene card. overlay=True leaves the background transparent (dark card panel) so a
    b-roll clip shows through."""
    from PIL import Image, ImageDraw

    top, bottom, accent, label = THEME.get(scene.kind, THEME["text"])
    if scene.kind == "image":
        overlay = True
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0 if scene.kind == "image" else 60)) if overlay else _gradient(top, bottom)
    d = ImageDraw.Draw(img, "RGBA")

    # badge
    f_badge = _font(_SANS, 40)
    bw = int(d.textlength(label, font=f_badge)) + 72
    d.rounded_rectangle((70, 110, 70 + bw, 190), 40, fill=(*accent, 255))
    d.text((106, 124), label, fill=(12, 12, 24), font=f_badge)
    d.text((W - 70, 124), f"{index + 1}/{total}", fill=(255, 255, 255, 150), font=f_badge, anchor="ra")

    if scene.kind == "image":
        f = _font(_BODY, 56)
        body = "\n".join(textwrap.wrap(scene.text, 26)[:3])
        box = d.multiline_textbbox((0, 0), body, font=f, spacing=22)
        top_y = H - 600 - (box[3] - box[1]) - 60
        d.rounded_rectangle((60, top_y, W - 60, H - 580), 40, fill=(8, 10, 22, 190), outline=(*accent, 150), width=3)
        d.multiline_text((100, top_y + 30), body, fill=(246, 247, 252), font=f, spacing=22)
        d.rounded_rectangle((70, H - 130, W - 70, H - 112), 9, fill=(255, 255, 255, 40))
        d.rounded_rectangle((70, H - 130, 70 + int((W - 140) * (index + 1) / total), H - 112), 9, fill=(*accent, 255))
        img.save(path)
        return

    # card
    card = (60, 260, W - 60, H - 380)
    d.rounded_rectangle((card[0] + 8, card[1] + 14, card[2] + 8, card[3] + 14), 48, fill=(0, 0, 0, 90))
    d.rounded_rectangle(card, 48, fill=(8, 10, 22, 120) if overlay else (255, 255, 255, 22),
                        outline=(*accent, 150), width=3)
    d.rounded_rectangle((card[0], card[1] + 40, card[0] + 14, card[3] - 40), 7, fill=(*accent, 255))

    if scene.kind == "code":
        f = _font(_MONO, 52)
        for dot, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            d.ellipse((110 + dot * 56, 305, 140 + dot * 56, 335), fill=c)
        lines_ = scene.text.splitlines()[:14]
        y = max(390, (card[1] + card[3]) // 2 - len(lines_) * 78 // 2)
        for n, line in enumerate(lines_, 1):
            d.text((110, y), f"{n:>2}", fill=(110, 120, 140), font=f)
            _code_line(d, (190, y), line[:30], f, accent)
            y += 78
    elif scene.kind == "flow" and len(scene.steps) >= 2:
        f = _font(_BODY, 52)
        f_num = _font(_SANS, 46)
        n_steps = len(scene.steps)
        box_h, gap = 150, 70
        total_h = n_steps * box_h + (n_steps - 1) * gap
        y = (card[1] + card[3]) // 2 - total_h // 2
        for k, step in enumerate(scene.steps):
            x0, x1 = 130, W - 130
            d.rounded_rectangle((x0, y, x1, y + box_h), 36, fill=(255, 255, 255, 34), outline=(*accent, 230), width=3)
            d.ellipse((x0 + 28, y + 35, x0 + 108, y + 115), fill=(*accent, 255))
            d.text((x0 + 68, y + 76), str(k + 1), fill=(12, 12, 24), font=f_num, anchor="mm")
            label_s = textwrap.shorten(step, 34, placeholder="...")
            d.text((x0 + 140, y + 76), label_s, fill=(246, 247, 252), font=f, anchor="lm")
            if k < n_steps - 1:
                cx, ay = W // 2, y + box_h + 8
                d.polygon([(cx - 22, ay), (cx + 22, ay), (cx, ay + gap - 16)], fill=(*accent, 255))
            y += box_h + gap
    else:
        n = len(scene.text)
        size = 84 if n < 60 else 72 if n < 110 else 60
        f = _font(_BODY, size)
        width = {84: 18, 72: 22, 60: 28}[size]
        body = "\n".join(textwrap.wrap(scene.text, width))
        box = d.multiline_textbbox((0, 0), body, font=f, spacing=size // 2)
        y0 = (card[1] + card[3]) // 2 - (box[3] - box[1]) // 2
        d.multiline_text((120, y0), body, fill=(246, 247, 252), font=f, spacing=size // 2)

    # keyword chips
    f_chip = _font(_SANS, 38)
    x = 70
    for k in scene.keywords[:4]:
        label_k = f"#{k}"
        cw = int(d.textlength(label_k, font=f_chip)) + 48
        if x + cw > W - 70:
            break
        d.rounded_rectangle((x, H - 300, x + cw, H - 230), 35, fill=(255, 255, 255, 30), outline=(*accent, 200), width=2)
        d.text((x + 24, H - 290), label_k, fill=(*accent, 255), font=f_chip)
        x += cw + 18

    # progress bar
    d.rounded_rectangle((70, H - 130, W - 70, H - 112), 9, fill=(255, 255, 255, 40))
    d.rounded_rectangle((70, H - 130, 70 + int((W - 140) * (index + 1) / total), H - 112), 9, fill=(*accent, 255))
    img.save(path)


def scene_durations(scenes: list[Scene]) -> list[float]:
    return [max(1.5, estimate_timings(s.text)[-1].end) for s in scenes]


MAX_IMAGE_BYTES = 25 * 1024 * 1024
_IMG_SUFFIX = {".png", ".jpg", ".jpeg"}


def prepare_image(src: str, base_dir: str | Path, work: Path, i: int) -> tuple[str, int, int]:
    """Validate a script-relative image, re-encode it to a clean RGB png inside the work folder and
    return (name, fit_w, fit_h). Re-encoding drops metadata and rejects files that are not images."""
    from PIL import Image

    from .safe_ffmpeg import UnsafePath, confine

    p = confine(src, base_dir)
    if p.suffix.lower() not in _IMG_SUFFIX:
        raise UnsafePath(f"image type not allowed: {p.suffix}")
    if not p.is_file() or p.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError(f"image missing or larger than 25 MB: {src}")
    with Image.open(p) as im:
        im = im.convert("RGB")
        im.thumbnail((3000, 3000))
        name = f"img{i:03}.png"
        im.save(work / name)
        ratio = min(W / im.width, H / im.height)
        fw, fh = max(2, int(im.width * ratio) // 2 * 2), max(2, int(im.height * ratio) // 2 * 2)
    return name, fw, fh


def _kenburns(work: Path, i: int, dur: float, img: tuple[str, int, int]) -> str:
    """Image scene: blurred cover background, the image fitted on top with a slow zoom (in on even
    scenes, out on odd), then the caption card."""
    name, fw, fh = img
    n = max(1, int(dur * 30))
    z = f"1+0.15*on/{n}" if i % 2 == 0 else f"1.15-0.15*on/{n}"
    fc = (f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          "boxblur=40:5,eq=brightness=-0.12[bg];"
          f"[b]scale={fw * 2}:{fh * 2},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
          f"d={n}:s={fw}x{fh}:fps=30[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[c];[c][1:v]overlay=format=auto[v]")
    seg = f"seg{i:03}.mp4"
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file", "-i", name,
           "-protocol_whitelist", "file", "-loop", "1", "-i", f"scene{i:03}.png", "-filter_complex", fc,
           "-map", "[v]", "-t", f"{dur:.3f}", "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", seg]
    run(cmd, cwd=work)
    return seg


def _segment(work: Path, i: int, dur: float, clip: str | None) -> str:
    """Encode one scene to a fixed-format mp4 segment, with the card over a looped clip if given."""
    seg = f"seg{i:03}.mp4"
    enc = ["-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", seg]
    if clip:
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file",
               "-stream_loop", "-1", "-i", clip, "-protocol_whitelist", "file", "-loop", "1", "-i", f"scene{i:03}.png",
               "-filter_complex",
               (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1[b];"
                "[b][1:v]overlay=format=auto[v]"), "-map", "[v]", "-t", f"{dur:.3f}"] + enc
    else:
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file", "-loop", "1",
               "-i", f"scene{i:03}.png", "-t", f"{dur:.3f}"] + enc
    run(cmd, cwd=work)
    return seg


def _pad_narration(path: Path, duration: float) -> None:
    """Pad PCM narration to the scene duration with actual silent samples."""
    with wave.open(str(path), "rb") as src:
        params = src.getparams()
        frames = src.readframes(src.getnframes())
    missing = max(0, round(duration * params.framerate) - params.nframes)
    if not missing:
        return
    # PCM WAV uses unsigned samples at 8 bits, signed samples otherwise.
    sample = b"\x80" if params.sampwidth == 1 else b"\x00" * params.sampwidth
    with wave.open(str(path), "wb") as dst:
        dst.setparams(params)
        dst.writeframes(frames + sample * params.nchannels * missing)


PRESENTER_SIZE = 320


def _min_dur(sc: Scene) -> float:
    """Shortest a scene may last: images need time to zoom, walkthrough steps to move the camera."""
    return {"image": 3.5, "walk": 2.4}.get(sc.kind, 1.5)


def _presenter_track(presenter: str, mode: str, mouth: list, words: list, total: float, work: Path,
                     timed: tuple | None) -> str:
    """Mouth timeline for the whole video as an ffmpeg concat list of presenter images."""
    from . import lipsync as lips

    cues = mouth
    if mode == "rhubarb" and timed:
        speech = work / "speech16k.wav"  # audio2video leaves a wav copy of your recording here
        cues = lips.rhubarb_cues(speech, " ".join(w.text for w in words)) if speech.is_file() else []
    if mode == "words" or not cues:
        cues = lips.cues_from_words(words, total)
    sprites = None if presenter == "builtin" else lips.load_sprites(presenter, PRESENTER_SIZE)
    return lips.write_track(lips.stitch(cues, total), total, work, sprites, PRESENTER_SIZE)


def render(scenes: list[Scene], workdir: str | Path, out_name: str = "out.mp4", audio: bool = False,
           align: bool = False, burn: bool = False, highlight: bool = True,
           broll: dict[int, Path] | None = None, music: str | Path | None = None, music_volume: float = 0.18,
           base_dir: str | Path | None = None, timed: tuple[list[float], list, str] | None = None,
           tts_engine: str | None = None, voice: str | None = None, caption_font: str | None = None,
           presenter: str | None = None, lipsync: str = "auto", presenter_side: str = "right"):
    """Render scenes to mp4 and captions. With audio=True, narrate offline via Kokoro and
    time scenes and captions to the real clip lengths. tts_engine picks a cloud voice instead
    (openai, elevenlabs, azure, google; default TOKENREEL_TTS, else kokoro) and voice its voice (comma separated voices alternate per scene); caption_font sets the burned caption font. align=True refines word times with a local
    recognizer (faster-whisper); burn=True renders captions into the video, with each word
    highlighted as it is spoken unless highlight=False. timed=(scene_durations, words, audio_name)
    uses your own recorded audio (already inside workdir) instead of narrating. presenter adds a
    talking presenter whose mouth follows the narration: "builtin" for the drawn guide, or a folder
    of mouth images named A.png ... F.png (optional G, H, X); lipsync picks where mouth shapes come
    from (auto, words or rhubarb, see tokenreel.lipsync). Walkthrough scenes (kind "walk") get an
    animated camera, spotlight and cursor. Returns (mp4, srt)."""
    from .timing import spoken_form, to_ass, to_srt

    if not scenes or any(not sc.text.strip() for sc in scenes):
        raise ValueError("render requires non-empty scenes")
    if Path(out_name).name != out_name or not out_name.lower().endswith(".mp4") or out_name.startswith("-"):
        raise ValueError("output name must be a local MP4 filename")
    if align and not audio:
        raise ValueError("alignment requires narration")
    if timed:
        durations, _, voice_name = timed
        if len(durations) != len(scenes) or any(not math.isfinite(d) or d <= 0 for d in durations):
            raise ValueError("timed rendering requires one positive finite duration per scene")
        if voice_name not in {"voice.wav", "voice.mp3"}:
            raise ValueError("timed audio must be staged as voice.wav or voice.mp3")
    engine = None
    if audio and not timed:
        from . import tts

        engine = tts.engine_name(tts_engine)
        if engine != tts.LOCAL and not tts.available(engine):
            from .cloud_tts import CloudTTSError, get

            raise CloudTTSError(f"{engine}: set {' and '.join(get(engine).missing())} to use this voice")
    voices = [v.strip() for v in (voice or "").split(",") if v.strip()]  # several voices alternate per scene
    mouth_mode = None
    if presenter:
        from . import lipsync as lips

        mouth_mode = lips.resolve_mode(lipsync)
        lips.presenter_position(PRESENTER_SIZE, presenter_side)  # validates the side early
        if presenter != "builtin" and not Path(presenter).is_dir():
            raise ValueError(f"presenter must be 'builtin' or a folder of mouth images: {presenter}")
    work = Path(workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    words, durs, wavs, t0 = [], [], [], 0.0
    mouth: list = []  # rhubarb cues, when that mode is used
    if timed:
        durs, words, voice = timed
        audio = True
    for i, sc in enumerate(scenes if not timed else []):
        # code scenes are shown on screen, not read aloud verbatim
        spoken = spoken_form("Here is some " + (sc.lang or "code") + "." if sc.kind == "code" else sc.text)
        if audio:
            from . import tts

            wav = work / f"scene{i:03}.wav"
            clip = tts.synth(spoken, wav, voice=voices[i % len(voices)] if voices else None, engine=engine)
            wavs.append(wav.name)
            dur = max(_min_dur(sc), clip + 0.35)
            ws = None
            if align:
                from . import align as aligner

                ws = aligner.align(wav, spoken.split(), offset=t0)
            words += ws or tts.calibrated_words(spoken, clip, offset=t0)
            _pad_narration(wav, dur)
            if mouth_mode == "rhubarb":
                mouth += lips.rhubarb_cues(wav, spoken, offset=t0)
        else:
            ws = estimate_timings(spoken, offset=t0)
            dur = max(_min_dur(sc), ws[-1].end - t0)
            words += ws
        durs.append(dur)
        t0 += dur
    lines = []
    broll = broll or {}
    use_seg = bool(broll) or any(sc.kind in ("image", "walk") for sc in scenes)
    if broll:
        from .broll import stage
    walks: dict[int, object] = {}
    if any(sc.kind == "walk" for sc in scenes):
        from .walkthrough import Walk, groups

        walk_of = groups(scenes)

    for i, (sc, dur) in enumerate(zip(scenes, durs)):
        name = f"scene{i:03}.png"
        if sc.kind == "walk":
            first, k = walk_of[i]
            if first not in walks:
                walks[first] = Walk(scenes[first:first + sc.of], base_dir, work, first)
            lines.append(f"file '{walks[first].segment(work, i, k, sc, dur, i, len(scenes))}'")
            continue
        draw_scene(sc, work / name, i, len(scenes), overlay=i in broll)
        if sc.kind == "image":
            if base_dir is None:
                raise ValueError("image scenes need the script's folder (base_dir)")
            lines.append(f"file '{_kenburns(work, i, dur, prepare_image(sc.src, base_dir, work, i))}'")
        elif use_seg:
            clip = stage(broll[i], work, f"broll{i:03}.mp4").name if i in broll else None
            lines.append(f"file '{_segment(work, i, dur, clip)}'")
        else:
            lines += [f"file '{name}'", f"duration {dur:.3f}"]
    if not use_seg:
        lines.append(f"file 'scene{len(scenes) - 1:03}.png'")
    (work / "list.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file",
           "-f", "concat", "-safe", "1", "-i", str(work / "list.txt")]
    n_in, a_idx, m_idx, p_idx = 1, None, None, None
    if timed:
        cmd += ["-protocol_whitelist", "file", "-i", voice]
        a_idx, n_in = n_in, n_in + 1
    elif audio:
        (work / "alist.txt").write_text("".join(f"file '{wav}'\n" for wav in wavs), encoding="utf-8")
        cmd += ["-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", str(work / "alist.txt")]
        a_idx, n_in = n_in, n_in + 1
    if music:
        src = Path(music)
        if src.suffix.lower() not in (".mp3", ".wav"):
            raise ValueError("music must be an .mp3 or .wav file")
        if not 0 < music_volume <= 1:
            raise ValueError("music_volume must be between 0 and 1")
        shutil.copyfile(src, work / f"music{src.suffix.lower()}")
        cmd += ["-protocol_whitelist", "file", "-stream_loop", "-1", "-i", f"music{src.suffix.lower()}"]
        m_idx, n_in = n_in, n_in + 1
    margins = {}
    if presenter:
        track = _presenter_track(presenter, mouth_mode, mouth, words, sum(durs), work, timed)
        cmd += ["-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", track]
        p_idx, n_in = n_in, n_in + 1
        # keep captions clear of the presenter
        margins = {"margin_r" if presenter_side == "right" else "margin_l": PRESENTER_SIZE + 80}
    srt = work / "captions.srt"
    srt.write_text(to_srt(words), encoding="utf-8")
    vf = "format=yuv420p"
    if burn and highlight:
        # per-word karaoke fill; relative name + cwd=work keeps ffmpeg inside the workdir
        (work / "captions.ass").write_text(to_ass(words, **({"font": caption_font} if caption_font else {}), **margins),
                                           encoding="utf-8")
        # fps first: scene images arrive as one frame per scene, and subtitles are only drawn on
        # frames the filter actually receives, so without this they would freeze for a whole scene
        vf = "fps=30,ass=captions.ass,format=yuv420p"
    elif burn:
        side = (f",MarginR={margins['margin_r']}" if "margin_r" in margins else
                f",MarginL={margins['margin_l']}" if margins else "")
        style = "FontName=Segoe UI,Bold=1,Fontsize=9,Outline=1,Shadow=0,MarginV=60,Alignment=2" + side
        vf = f"fps=30,subtitles=captions.srt:original_size=1080x1920:force_style='{style}',format=yuv420p"
    if p_idx is not None:
        from .lipsync import presenter_position

        x, y = presenter_position(PRESENTER_SIZE, presenter_side)
        vchain = (f"[0:v]fps=30[base];[{p_idx}:v]fps=30,format=rgba[pres];"
                  f"[base][pres]overlay={x}:{y}:format=auto:eof_action=repeat,{vf}[v]")
    else:
        vchain = f"[0:v]{vf}[v]"
    af = None
    if m_idx is not None and a_idx is not None:
        # music sits under the voice and ducks while it speaks (sidechain compression)
        af = (f"[{a_idx}:a]asplit[v1][v2];[{m_idx}:a]volume={music_volume}[m];"
              "[m][v2]sidechaincompress=threshold=0.04:ratio=10:attack=20:release=500[duck];"
              "[v1][duck]amix=inputs=2:duration=first:normalize=0[a]")
    elif m_idx is not None:
        af = f"[{m_idx}:a]volume={music_volume}[a]"
    cmd += ["-filter_complex", vchain + (";" + af if af else ""), "-map", "[v]"]
    if af:
        cmd += ["-map", "[a]"]
    elif a_idx is not None:
        cmd += ["-map", f"{a_idx}:a"]
    if af or a_idx is not None:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += ["-r", "30", out_name]
    run(cmd, cwd=work)
    return work / out_name, srt
