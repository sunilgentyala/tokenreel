import argparse
import json
import os
import sys

from . import __version__
from .segment import plan


def _presenter_args(p) -> None:
    p.add_argument("--presenter", nargs="?", const="builtin", metavar="FOLDER",
                   help="add a talking presenter whose mouth follows the narration; alone it uses the built-in "
                        "guide, or give a folder of mouth images named A.png ... F.png (optional G, H, X)")
    p.add_argument("--lipsync", choices=["auto", "words", "rhubarb"], default="auto",
                   help="mouth shapes from word timings (words), from the audio with Rhubarb Lip Sync (rhubarb), "
                        "or rhubarb when installed (auto, default)")
    p.add_argument("--presenter-side", choices=["right", "left"], default="right")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tokenreel")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="print the scene plan for a text file (JSON)")
    p.add_argument("file")
    c = sub.add_parser("srt", help="print estimated captions (SRT) for a text file")
    c.add_argument("file")
    r = sub.add_parser("render", help="render a silent preview mp4 (needs Pillow and ffmpeg)")
    r.add_argument("file")
    r.add_argument("--out", default="build")
    r.add_argument("--audio", action="store_true", help="narrate offline with Kokoro (or the voice --tts picks)")
    r.add_argument("--tts", choices=["kokoro", "openai", "elevenlabs", "azure", "google", "edge"],
                   help="narration engine; a cloud choice sends scene text to that service and implies --audio "
                        "(default: TOKENREEL_TTS, else kokoro)")
    r.add_argument("--voice", help="voice name or id for the chosen engine (default: TOKENREEL_TTS_VOICE, else the engine's own). "
                        "Give several, comma separated, to alternate voices scene by scene (dialogue)")
    r.add_argument("--caption-font", help="font for burned captions, e.g. 'Nirmala UI' for Telugu (default: Segoe UI)")
    r.add_argument("--align", action="store_true", help="exact word times via faster-whisper (needs --audio)")
    r.add_argument("--burn", action="store_true", help="burn captions into the video, highlighting each word as it is spoken")
    r.add_argument("--plain-captions", action="store_true", help="with --burn, use static captions without word highlighting")
    r.add_argument("--broll-dir", help="folder of your own .mp4 clips used as moving backgrounds for prose scenes")
    r.add_argument("--broll-gen", choices=["wan-mlx", "wan-cuda"],
                   help="generate backgrounds with your local Wan2.1 install (slow, cached; see README)")
    r.add_argument("--broll-max", type=int, default=3, help="max generated clips per render (default 3)")
    r.add_argument("--music", help="background music (.mp3 or .wav, your own or royalty free); ducks under narration")
    r.add_argument("--music-volume", type=float, default=0.18, help="music level 0-1 (default 0.18)")
    _presenter_args(r)
    v = sub.add_parser("audio", help="audio to video: transcribe your own .mp3/.wav locally and render captioned scenes")
    v.add_argument("file", help="voiceover or podcast clip (.mp3 or .wav, up to 10 minutes)")
    v.add_argument("--out", default="build")
    v.add_argument("--language", default="en", help="spoken language code, or 'auto' (needs a multilingual model, TOKENREEL_WHISPER_MODEL=small)")
    v.add_argument("--no-burn", action="store_true", help="do not draw captions into the video")
    v.add_argument("--plain-captions", action="store_true")
    v.add_argument("--music", help="background music (.mp3 or .wav) that ducks under your voice")
    v.add_argument("--music-volume", type=float, default=0.12)
    _presenter_args(v)
    ls = sub.add_parser("lipsync", help="make a talking presenter clip from your own recording (offline)")
    ls.add_argument("file", help="voice recording (.wav or .mp3, up to 10 minutes)")
    ls.add_argument("--out", required=True, help="new .mp4 file")
    ls.add_argument("--text", help="script file; improves Rhubarb, and gives timings when faster-whisper is not installed")
    ls.add_argument("--presenter", default="builtin", help="'builtin' (default) or a folder of mouth images A.png ... F.png")
    ls.add_argument("--lipsync", choices=["auto", "words", "rhubarb"], default="auto")
    ls.add_argument("--size", type=int, default=720, help="square size in pixels (default 720)")
    ls.add_argument("--background", default="00b140", help="background colour, hex (default 00b140, chroma green)")
    tr = sub.add_parser("transcribe", help="transcribe audio locally without rendering video")
    tr.add_argument("file")
    tr.add_argument("--language", default="en")
    tr.add_argument("--format", choices=["txt", "json", "srt", "vtt"], default="txt")
    tr.add_argument("--out", help="output file (default: stdout)")
    for name in ("generate", "animate"):
        g = sub.add_parser(name, help="generate a full AI clip using local Wan2.1 MLX")
        g.add_argument("prompt")
        if name == "animate":
            g.add_argument("--image", required=True)
        g.add_argument("--out", required=True)
        g.add_argument("--size", choices=["832x480", "480x832"], default="832x480")
        g.add_argument("--frames", type=int, default=33)
        g.add_argument("--steps", type=int, default=20)
        g.add_argument("--seed", type=int, default=42)
        g.add_argument("--negative", default="")
    paper = sub.add_parser("paper", help="extract a reviewable paper storyboard")
    paper.add_argument("file")
    paper.add_argument("--out", required=True)
    assets = sub.add_parser("paper-assets", help="extract research assets and a source manifest")
    assets.add_argument("file")
    assets.add_argument("--out", required=True)
    assets.add_argument("--chart-column", type=int, help="explicit zero-based numeric column (first column is label)")
    visual = sub.add_parser("reveal", help="progressively reveal flow or equation steps")
    visual.add_argument("items", nargs="+")
    visual.add_argument("--kind", choices=["flow", "math"], default="flow")
    visual.add_argument("--out", required=True)
    sub.add_parser("studio", help="launch local storyboard preview and rendering UI")
    sub.add_parser("feedback", help="print the feedback link and a paste-ready environment line (nothing is sent)")
    sub.add_parser("doctor", help="check what is installed and what each feature needs")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        with open(a.file, encoding="utf-8") as f:
            scenes = plan(f.read())
        json.dump([s.__dict__ for s in scenes], sys.stdout, indent=2)
        print()
    elif a.cmd == "srt":
        from .timing import estimate_timings, to_srt

        with open(a.file, encoding="utf-8") as f:
            print(to_srt(estimate_timings(f.read())))
    elif a.cmd == "render":
        from . import broll as b
        from .render import render

        with open(a.file, encoding="utf-8") as f:
            scenes = plan(f.read())
        try:
            clips = b.from_dir(a.broll_dir) if a.broll_dir else None
            if a.broll_dir and not clips:
                print(f"no usable .mp4 clips in {a.broll_dir}", file=sys.stderr)
                return 2
            assigned = b.assign(scenes, clips, a.broll_gen, f"{a.out}/broll_cache", a.broll_max)
        except b.BrollError as e:
            print(f"broll: {e}", file=sys.stderr)
            return 2
        from . import tts
        from .cloud_tts import CloudTTSError

        audio = a.audio or bool(a.tts)
        try:
            if audio and tts.is_cloud(a.tts):
                print(f"narrating with the {tts.engine_name(a.tts)} cloud voice: scene text is sent to that service",
                      file=sys.stderr)
            mp4, srt = render(scenes, a.out, audio=audio, align=a.align, burn=a.burn,
                              highlight=not a.plain_captions, broll=assigned,
                              music=a.music, music_volume=a.music_volume,
                              base_dir=os.path.dirname(os.path.abspath(a.file)),
                              tts_engine=a.tts, voice=a.voice, caption_font=a.caption_font,
                              presenter=a.presenter, lipsync=a.lipsync, presenter_side=a.presenter_side)
        except CloudTTSError as e:
            print(f"tts: {e}", file=sys.stderr)
            return 2
        except ValueError as e:
            print(f"render: {e}", file=sys.stderr)
            return 2
        print(mp4, srt, sep="\n")
    elif a.cmd == "audio":
        from .audio2video import make

        try:
            mp4, srt = make(a.file, a.out, None if a.language == "auto" else a.language, burn=not a.no_burn,
                            highlight=not a.plain_captions, music=a.music, music_volume=a.music_volume,
                            presenter=a.presenter, lipsync=a.lipsync, presenter_side=a.presenter_side)
        except (ValueError, ImportError) as e:
            print(f"audio: {e}", file=sys.stderr)
            return 2
        print(mp4, srt, sep="\n")
    elif a.cmd == "lipsync":
        from pathlib import Path
        from subprocess import SubprocessError

        from .lipsync import make_clip

        try:
            text = Path(a.text).read_text(encoding="utf-8") if a.text else ""
            print(make_clip(a.file, a.out, text=text, presenter=a.presenter, mode=a.lipsync, size=a.size,
                            background=a.background))
        except (ValueError, ImportError, OSError, SubprocessError) as e:
            print(f"lipsync: {e}", file=sys.stderr)
            return 2
    elif a.cmd == "transcribe":
        from pathlib import Path
        from subprocess import SubprocessError

        from .transcription import format_transcript, transcribe_file

        try:
            words, _ = transcribe_file(a.file, None if a.language == "auto" else a.language)
            if not words:
                raise ValueError("no speech was recognized in the audio")
            output = format_transcript(words, a.format)
            if a.out:
                Path(a.out).write_text(output, encoding="utf-8")
            else:
                print(output, end="")
        except (ValueError, ImportError, OSError, SubprocessError) as e:
            print(f"transcribe: {e}", file=sys.stderr)
            return 2
    elif a.cmd in {"generate", "animate", "paper", "paper-assets", "reveal", "studio"}:
        from pathlib import Path
        from subprocess import SubprocessError

        try:
            if a.cmd in {"generate", "animate"}:
                from .generative import generate
                print(generate(a.prompt, a.out, image=getattr(a, "image", None),
                               size=a.size, frames=a.frames, steps=a.steps,
                               seed=a.seed, negative=a.negative))
            elif a.cmd == "paper":
                from .paper import read_paper, storyboard
                board = storyboard(read_paper(a.file))  # build first so a failure leaves no empty file
                with Path(a.out).open("x", encoding="utf-8") as handle:
                    handle.write(board)
            elif a.cmd == "paper-assets":
                from .paper_storyboard import build
                print(build(a.file, a.out, a.chart_column))
            elif a.cmd == "reveal":
                from .visuals import reveal
                print(reveal(a.items, a.out, kind=a.kind))
            else:
                from .studio import launch
                launch()
        except (ValueError, RuntimeError, OSError, ImportError, SubprocessError) as e:
            print(f"{a.cmd}: {e}", file=sys.stderr)
            return 2
    elif a.cmd == "feedback":
        import platform

        print("Thanks for trying TokenReel. Tell us what worked and what did not:")
        print("  https://github.com/sunilgentyala/tokenreel/issues/new?template=feedback.yml")
        print("Show what you made: https://github.com/sunilgentyala/tokenreel/discussions")
        print(f"Paste this environment line (nothing is sent automatically): tokenreel {__version__}, "
              f"{platform.system()}, Python {platform.python_version()}")
    elif a.cmd == "doctor":
        from .doctor import report

        return report()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
