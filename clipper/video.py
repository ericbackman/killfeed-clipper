"""Read and cut video with the ffmpeg that comes with the imageio-ffmpeg package."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from hud import STRIP_HEIGHT

SAMPLE_FPS = 2     # a feed row stays up for about 4.5 seconds, so this sees each one ~10 times

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console pop-ups on Windows


class VideoError(Exception):
    """A problem with a video file, worded for the person running the tool."""


def _ffmpeg(*args):
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", *map(str, args)]


def probe(path):
    """Return (width, height, seconds). Seconds is None if the file doesn't say."""
    text = subprocess.run(_ffmpeg("-i", path), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=_NO_WINDOW).stderr
    size = re.search(r"Video:.*?\b(\d{3,5})x(\d{3,5})\b", text)
    if not size:
        raise VideoError(f"Can't read {Path(path).name}. It may be damaged or still recording.")
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    seconds = None
    if length:
        h, m, s = length.groups()
        seconds = int(h) * 3600 + int(m) * 60 + float(s)
    return int(size[1]), int(size[2]), seconds


def strips(path):
    """Yield (seconds, strip) for the top of the picture, SAMPLE_FPS times a second."""
    width, height, _ = probe(path)
    width = round(width * 1440 / height / 2) * 2
    cmd = _ffmpeg("-v", "error", "-hwaccel", "auto", "-i", path, "-an", "-vf",
                  f"fps={SAMPLE_FPS},scale={width}:1440,crop={width}:{STRIP_HEIGHT}:0:0",
                  "-pix_fmt", "bgr24", "-f", "rawvideo", "-")
    size = width * STRIP_HEIGHT * 3
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, creationflags=_NO_WINDOW)
        n = 0
        try:
            while len(data := proc.stdout.read(size)) == size:
                yield n / SAMPLE_FPS, np.frombuffer(data, np.uint8).reshape(STRIP_HEIGHT, width, 3)
                n += 1
            code = proc.wait()
        finally:
            proc.kill()
            proc.stdout.close()
            proc.wait()
        if code or not n:
            log.seek(0)
            detail = log.read().decode(errors="replace").strip()[-300:]
            raise VideoError(f"Reading {Path(path).name} failed. {detail}")


def cut(source, target, start, end):
    """Save source[start:end] as an MP4 that plays anywhere, then check that it plays."""
    target = Path(target)
    part = target.with_name(target.stem + ".part.mp4")
    try:
        run = subprocess.run(
            _ffmpeg("-v", "error", "-y", "-ss", f"{start:.2f}", "-i", source,
                    "-t", f"{end - start:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", 18, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", part),
            capture_output=True, creationflags=_NO_WINDOW)
        if run.returncode:
            raise VideoError(f"Could not make {target.name}. "
                             + run.stderr.decode(errors="replace").strip()[-300:])
        check = subprocess.run(_ffmpeg("-v", "error", "-i", part, "-f", "null", "-"),
                               capture_output=True, creationflags=_NO_WINDOW)
        seconds = probe(part)[2] or 0
        if check.returncode or check.stderr.strip() or abs(seconds - (end - start)) > 1.5:
            raise VideoError(f"{target.name} was made but doesn't play correctly.")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
