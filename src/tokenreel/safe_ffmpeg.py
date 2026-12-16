"""Hardened ffmpeg invocation.

Mitigates the playlist-demuxer SSRF and local-file-read class of bugs
(for example CVE-2023-6605 in the DASH demuxer) by never passing untrusted
URLs to ffmpeg, restricting protocols to `file`, and confining paths to a
working directory. Run inside a container or gVisor for defense in depth.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ALLOWED_SUFFIX = {".png", ".jpg", ".jpeg", ".wav", ".mp3", ".mp4", ".srt", ".vtt"}


class UnsafePath(ValueError):
    pass


def confine(path: str | Path, root: str | Path) -> Path:
    """Resolve path and require it to live under root (blocks traversal and symlink escape)."""
    root_p = Path(root).resolve()
    p = (root_p / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if root_p != p and root_p not in p.parents:
        raise UnsafePath(f"path escapes workdir: {path}")
    if p.suffix.lower() not in ALLOWED_SUFFIX:
        raise UnsafePath(f"file type not allowed: {p.suffix}")
    return p


def build_cmd(inputs: list[str | Path], output: str | Path, root: str | Path, extra: list[str] | None = None) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y"]
    for i in inputs:
        cmd += ["-protocol_whitelist", "file", "-i", str(confine(i, root))]
    cmd += list(extra or [])
    cmd.append(str(confine(output, root)))
    return cmd


def run(cmd: list[str], timeout: int = 300, cwd: str | Path | None = None) -> subprocess.CompletedProcess:
    # list args, no shell, hard timeout
    return subprocess.run(cmd, check=True, capture_output=True, timeout=timeout, shell=False, cwd=cwd)


def run_frames(cmd: list[str], frames, timeout: int = 900, cwd: str | Path | None = None) -> None:
    """Run ffmpeg reading raw frames from stdin (walkthrough camera moves).

    Only the stdin pipe is whitelisted for that input (``-protocol_whitelist pipe -i pipe:0``),
    so no URL or file name from a script can reach it. Same list arguments, no shell and a
    hard deadline as run()."""
    import tempfile
    import time

    if "pipe:0" not in cmd or cmd[cmd.index("pipe:0") - 1] != "-i":
        raise ValueError("run_frames needs an '-i pipe:0' input")
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err,
                                shell=False, cwd=cwd)
        try:
            for frame in frames:
                if time.monotonic() > deadline:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                proc.stdin.write(frame)
            proc.stdin.close()
            code = proc.wait(timeout=max(1.0, deadline - time.monotonic()))
        except BrokenPipeError:
            code = proc.wait(timeout=30)
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        if code:
            err.seek(0)
            raise subprocess.CalledProcessError(code, cmd, stderr=err.read()[-4000:])
