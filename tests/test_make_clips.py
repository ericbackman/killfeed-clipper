"""Make a small recording, run the command on it, and check the clips and the marker."""
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clipper"))

import video
from make_clips import main
from match import Kill, Round
from test_hud import blank, draw_row, draw_score

FPS = 4


def frame(second):
    picture = np.full((1440, 2560, 3), (60, 70, 80), np.uint8)
    strip = blank()
    draw_score(strip, 0, 0 if second < 24 else 1)
    for slot, (start, victim) in enumerate([(12, "enemy1"), (13, "enemy22"), (14, "enemy333")]):
        if start <= second < 16.5:
            draw_row(strip, slot, "me", victim, me="killer")
    picture[:strip.shape[0]] = strip
    return picture[::2, ::2]      # a 720p recording


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    path = tmp_path_factory.mktemp("videos") / "my game.mkv"
    proc = subprocess.Popen(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", "1280x720", "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i", "sine=d=30",
         "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
        stdin=subprocess.PIPE)
    for n in range(30 * FPS):
        proc.stdin.write(frame(n / FPS).tobytes())
    proc.stdin.close()
    assert proc.wait() == 0
    return path


def test_recording_to_clip(recording, capsys):
    main([str(recording)])
    assert "3 kills in 1 rounds, 1 worth a clip." in capsys.readouterr().out
    marker = json.loads(recording.with_suffix(".done.json").read_text())
    assert marker["matches"] == 1
    clip, = marker["clips"]
    assert clip.endswith("my game game 1 round 01 3K.mp4")
    assert video.probe(clip)[2] == pytest.approx(15, abs=1)
    assert not list(recording.parent.rglob("*.part.mp4"))


def test_two_clips_from_one_round_get_their_own_files(tmp_path, monkeypatch, capsys):
    source = tmp_path / "game.mkv"
    source.touch()
    kills = [Kill(t, ally_death=False, mine=True, my_death=False) for t in (20, 90)]
    monkeypatch.setattr("match.analyze", lambda _: [Round(1, 4, 0, 120, True, kills)])
    monkeypatch.setattr(video, "strips", lambda _: [])
    monkeypatch.setattr(video, "probe", lambda _: (2560, 1440, 200))
    monkeypatch.setattr(video, "cut", lambda source, target, start, end: target.touch())
    main([str(source), "--min-kills", "1"])
    assert "1K, 1K" in capsys.readouterr().out
    assert sorted(p.name for p in (tmp_path / "Clips").iterdir()) == [
        "game game 1 round 04 1K (2).mp4", "game game 1 round 04 1K.mp4"]


def test_damaged_recording_is_never_marked_done(tmp_path):
    broken = tmp_path / "broken.mkv"
    broken.write_bytes(b"not a video")
    with pytest.raises(SystemExit, match="Can't read broken.mkv"):
        main([str(broken)])
    assert not broken.with_suffix(".done.json").exists()
