"""TokenReel as an MCP server (extra: mcp). Runs over stdio by default.

Tools let an AI agent plan scenes from text, get estimated captions, and render a
narrated, captioned 1080x1920 video, all locally.

Security: the client never supplies file paths. Output goes to TOKENREEL_OUT (default
~/tokenreel-output), one fresh subfolder per render, and the file name is restricted to a
short allow-listed charset. Input size and scene count are capped. Everything runs offline,
unless the operator sets TOKENREEL_TTS to a cloud voice: then narrated scene text goes to that
service. The client cannot choose a cloud voice; only the server's environment can.
"""
from __future__ import annotations

import functools
import os
import re
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server
    from mcp.server.fastmcp.exceptions import ToolError

from . import __version__
from .segment import needs_files, plan
from .timing import estimate_timings, to_srt

MAX_CHARS = 20_000
MAX_SCENES = 40
_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")

_INSTRUCTIONS = (
        "Turn text or Markdown into short animated, narrated, captioned videos (1080x1920). "
        "Fenced code blocks become code scenes, 'first, then, finally' sentences become flow "
        "diagrams, equations become math cards. Use plan_scenes to preview, render_video to produce an mp4."
    )
try:  # some mcp releases accept version=, others do not
    mcp = _Server("tokenreel", version=__version__, instructions=_INSTRUCTIONS)
except TypeError:
    mcp = _Server("tokenreel", instructions=_INSTRUCTIONS)


def _friendly(fn):
    """Show anticipated failures to the agent. Only ToolError messages reach the client;
    any other exception becomes the opaque 'Error executing tool'."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, RuntimeError) as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def _no_images(scenes: list) -> list:
    if any(needs_files(sc) for sc in scenes):
        raise ValueError("image lines and image walkthroughs are not supported over MCP (clients cannot supply files); "
                         "use the CLI. Code walkthroughs work.")
    return scenes


def _check(text: str) -> str:
    if not text.strip():
        raise ValueError("text is empty")
    if len(text) > MAX_CHARS:
        raise ValueError(f"text too long ({len(text)} chars, max {MAX_CHARS})")
    return text


def _out_root() -> Path:
    root = Path(os.environ.get("TOKENREEL_OUT", Path.home() / "tokenreel-output")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _require_extras(narrate: bool, exact_timings: bool) -> None:
    """Fail early with an actionable message instead of a raw ImportError mid-render."""
    from importlib.util import find_spec

    def need(mod: str, extra: str) -> None:
        if find_spec(mod) is None:
            raise RuntimeError(f"this option needs the '{extra}' extra (pip install 'tokenreel[{extra}]'); module {mod} is missing")

    need("PIL", "render")
    if narrate:
        from . import tts

        engine = tts.engine_name()
        if engine == tts.LOCAL:
            need("kokoro_onnx", "tts")
            need("soundfile", "tts")
            if not tts.available():
                raise RuntimeError(f"Kokoro model files not found in {tts.MODEL_DIR}; see the README")
        elif not tts.available(engine):
            from .cloud_tts import get

            raise RuntimeError(f"the {engine} cloud voice needs {' and '.join(get(engine).missing())} set on the server")
    if exact_timings:
        need("faster_whisper", "align")


@mcp.tool()
@_friendly
def plan_scenes(text: str) -> list[dict]:
    """Split text or Markdown into scenes. Each scene has a kind (text, flow, math, code),
    its text, keywords and, for flow scenes, numbered steps. No files are written."""
    scenes = _no_images(plan(_check(text)))[:MAX_SCENES]
    return [asdict(s) for s in scenes]


@mcp.tool()
@_friendly
def make_captions(text: str) -> str:
    """Return estimated SRT captions for the text. For exact timings render with narration."""
    return to_srt(estimate_timings(_check(text)))


@mcp.tool()
@_friendly
def render_video(
    text: str,
    name: str = "video",
    narrate: bool = False,
    exact_timings: bool = False,
    burn_captions: bool = False,
    highlight_words: bool = True,
    presenter: bool = False,
) -> dict:
    """Render text to an mp4 plus captions.srt inside the server's output folder.

    narrate: voiceover with the server's narration engine: offline Kokoro (needs the model
    files, see the README) unless the operator configured a cloud voice.
    exact_timings: align word times with a local recognizer (needs narrate).
    burn_captions: draw captions into the video.
    highlight_words: with burn_captions, fill each word with an accent colour as it is spoken.
    presenter: add the built-in talking presenter, its mouth synced to the narration (offline).
    A ```walkthrough block with code, a --- line and steps like "[2-3] text" becomes an animated
    code walkthrough (camera, spotlight, cursor).
    Returns the output paths. Requires ffmpeg and the render extra."""
    if not _NAME.fullmatch(name):
        raise ValueError("name must be 1-40 characters of letters, digits, '-' or '_'")
    if exact_timings and not narrate:
        raise ValueError("exact_timings requires narrate=true")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg was not found on PATH")
    scenes = _no_images(plan(_check(text)))
    if len(scenes) > MAX_SCENES:
        raise ValueError(f"too many scenes ({len(scenes)}, max {MAX_SCENES})")
    _require_extras(narrate, exact_timings)
    from . import tts
    from .render import render

    workdir = _out_root() / f"{name}-{uuid.uuid4().hex[:8]}"
    mp4, srt = render(scenes, workdir, f"{name}.mp4", audio=narrate, align=exact_timings, burn=burn_captions,
                      highlight=highlight_words, presenter="builtin" if presenter else None)
    root = _out_root()
    return {
        "video": str(mp4),
        "captions": str(srt),
        # relative to TOKENREEL_OUT, which is what a host sees when the server runs in a container
        "video_relative": mp4.relative_to(root).as_posix(),
        "captions_relative": srt.relative_to(root).as_posix(),
        "scenes": len(scenes),
        "narrated": narrate,
        "voice_engine": tts.engine_name() if narrate else None,
        "presenter": presenter,
    }


def main() -> None:
    mcp.run(os.environ.get("TOKENREEL_TRANSPORT", "stdio"))


if __name__ == "__main__":
    main()
