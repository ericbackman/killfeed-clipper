"""Record Valorant with OBS for exactly as long as the game is open.

Polls for the game process. When it appears, starts OBS in the tray, already
recording. When it goes, asks OBS to stop by writing a stop file that
stop_on_request.lua (loaded inside OBS) watches for, then closes OBS.

Failures are logged at once and shown in a message box after the game closes,
so nothing takes focus mid-match. Standard library only; Windows only.
"""
import argparse
import ctypes
import json
import logging
import logging.handlers
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path

from settings import Settings, load

GAME_EXE = "VALORANT-Win64-Shipping.exe"

POLL_S = 3
START_TIMEOUT_S = 60
STOP_TIMEOUT_S = 60
MAX_STARTS = 3

RECORDING_NAME = re.compile(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.(mkv|mp4)")

log = logging.getLogger("valorant-recorder")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CreateMutexW.restype = wintypes.HANDLE
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def is_running(exe: str) -> bool:
    """Read process names only; never opens a handle to the game itself."""
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            if entry.szExeFile.lower() == exe.lower():
                return True
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return False
    finally:
        kernel32.CloseHandle(snapshot)


def stop_file(settings: Settings) -> Path:
    return settings.obs_dir / "stop-recording.request"


def log_file(settings: Settings) -> Path:
    return settings.obs_dir / "watcher.log"


def clips_log(settings: Settings) -> Path:
    return settings.obs_dir / "clips.log"


def unfinished_recordings(folder: Path) -> list[Path]:
    """Recordings without a done marker, oldest first, e.g. because the PC was shut down."""
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and RECORDING_NAME.fullmatch(p.name) and not done_marker(p).exists())


def done_marker(recording: Path) -> Path:
    return recording.with_suffix(".done.json")


def matches_if_done(recording: Path) -> int | None:
    """Matches in a recording whose clips are finished, or None if it isn't marked done."""
    try:
        matches = json.loads(done_marker(recording).read_text(encoding="utf-8"))["matches"]
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError) as exc:
        log.error("ignoring unreadable marker for %s: %r", recording.name, exc)
        return None
    if type(matches) is not int or matches < 0:
        log.error("ignoring marker for %s: matches is %r", recording.name, matches)
        return None
    return matches


def recordings_to_delete(folder: Path, keep_matches: int) -> list[Path]:
    """Finished recordings older than the newest keep_matches matches, oldest first.

    A recording qualifies only if the clipper marked it done with X.done.json.
    Unmarked recordings are never returned, and count as zero matches.
    Considers only files named the way OBS names ours, directly in the folder.
    """
    ours = [p for p in folder.iterdir() if p.is_file() and RECORDING_NAME.fullmatch(p.name)]
    newer_matches = 0
    excess = []
    for path in sorted(ours, key=lambda p: p.name, reverse=True):
        matches = matches_if_done(path)
        if matches is None:
            continue
        if newer_matches >= keep_matches:
            excess.append(path)
        newer_matches += matches
    return excess[::-1]


def clean_up(settings: Settings) -> None:
    """Permanently delete the recordings that are no longer needed, with their markers."""
    for path in recordings_to_delete(settings.recordings_dir, settings.keep_matches):
        size_gb = path.stat().st_size / 1e9
        path.unlink()
        done_marker(path).unlink()
        log.info("deleted old recording %s (%.1f GB)", path.name, size_gb)


class AfterRecording:
    """Runs the after_recording command per saved recording, one at a time, in the background."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.queue: list[Path] = []
        self.job: subprocess.Popen | None = None

    def add(self, saved: list[Path]) -> None:
        if self.settings.after_recording:
            self.queue += saved

    def step(self) -> list[str]:
        """Collect a finished job and start the next. Returns the problems hit, if any."""
        problems = []
        if self.job is not None and self.job.poll() is not None:
            log.info("after-recording command finished with exit code %d", self.job.returncode)
            if self.job.returncode:
                problems.append("Making clips from a recording failed. "
                                f"Details: {clips_log(self.settings)}")
            self.job = None
            problems += try_clean_up(self.settings)
        if self.job is None and self.queue:
            recording = self.queue.pop(0)
            log.info("running after-recording command for %s", recording.name)
            try:
                with open(clips_log(self.settings), "ab") as output:
                    self.job = subprocess.Popen(
                        [*self.settings.after_recording, str(recording)],
                        stdout=output, stderr=subprocess.STDOUT,
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS,
                    )
            except OSError as exc:
                log.exception("after-recording command did not start")
                problems.append(f"Processing a recording did not start: {exc}")
        return problems


def reload(settings: Settings) -> Settings:
    """Pick up changes made with settings.bat. Keeps the old settings if the file is broken."""
    try:
        new = load()
    except (SystemExit, OSError, ValueError) as exc:
        log.error("kept the previous settings: %s", exc)
        return settings
    # Folders only change through setup.bat, which also tells OBS about them.
    return replace(settings, keep_matches=new.keep_matches, after_recording=new.after_recording)


def try_clean_up(settings: Settings) -> list[str]:
    try:
        clean_up(settings)
        return []
    except OSError as exc:
        log.exception("clean-up failed")
        return [f"Old recordings could not be cleaned up: {exc}"]


def show(problems: list[str], log_path: Path) -> None:
    """Message box on its own thread, so an unread one never stops the next recording."""
    text = "\n".join(dict.fromkeys(problems)) + f"\n\nLog: {log_path}"
    threading.Thread(
        target=user32.MessageBoxW, args=(None, text, "Valorant recorder", 0x30), daemon=True
    ).start()


def start_obs(settings: Settings) -> tuple[subprocess.Popen, Path]:
    """Start OBS recording and prove it: a new file must appear and grow."""
    free_gb = shutil.disk_usage(settings.recordings_dir).free / 1e9
    if free_gb < settings.min_free_gb:
        raise RuntimeError(f"only {free_gb:.0f} GB free, need {settings.min_free_gb} GB")
    if is_running("obs64.exe"):
        raise RuntimeError("OBS is already open, so automatic recording left it alone")

    stop_file(settings).unlink(missing_ok=True)
    # A leftover marker from a crash makes OBS open a dialog and wait for a click.
    for marker in (settings.obs_dir / "config/obs-studio/.sentinel").glob("run_*"):
        marker.unlink()

    before = set(settings.recordings_dir.glob("*.mkv"))
    exe = settings.obs_dir / "bin/64bit/obs64.exe"
    show_minimized_no_focus = subprocess.STARTUPINFO(
        dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=7
    )
    obs = subprocess.Popen(
        [str(exe), "--portable", "--minimize-to-tray", "--startrecording",
         "--profile", "Valorant", "--collection", "Valorant"],
        cwd=exe.parent,
        env={**os.environ, "VALORANT_STOP_FILE": str(stop_file(settings))},
        startupinfo=show_minimized_no_focus,
    )
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline and obs.poll() is None:
        for path in set(settings.recordings_dir.glob("*.mkv")) - before:
            if path.stat().st_size > 0:
                log.info("recording to %s", path)
                return obs, path
        time.sleep(1)
    if obs.poll() is None:
        obs.terminate()
    raise RuntimeError("OBS started but no recording file appeared")


def stop_obs(obs: subprocess.Popen, request: Path) -> None:
    """Stop the recording cleanly, then close OBS."""
    request.touch()
    deadline = time.monotonic() + STOP_TIMEOUT_S
    # The Lua script deletes the file once the recording is fully written.
    while request.exists() and obs.poll() is None and time.monotonic() < deadline:
        time.sleep(0.5)
    if request.exists():
        request.unlink()
        raise RuntimeError("OBS did not confirm that the recording stopped; OBS was left open")

    @WNDENUMPROC
    def close(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == obs.pid:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True

    user32.EnumWindows(close, 0)
    try:
        obs.wait(20)
    except subprocess.TimeoutExpired:
        log.warning("OBS ignored the close request; ending it (recording already saved)")
        obs.terminate()


def record_session(game_exe: str, settings: Settings) -> tuple[list[Path], list[str]]:
    """Record until the game closes. Returns the files made and the problems hit."""
    problems: list[str] = []
    saved: list[Path] = []
    obs = None
    starts = 0
    while is_running(game_exe):
        if obs is not None and obs.poll() is not None:
            problems.append(f"OBS closed during the game (exit code {obs.returncode})")
            log.error(problems[-1])
            obs = None
        if obs is None and starts < MAX_STARTS:
            starts += 1
            try:
                obs, path = start_obs(settings)
                saved.append(path)
            except (RuntimeError, OSError) as exc:
                problems.append(f"Recording did not start: {exc}")
                log.exception("start attempt %d failed", starts)
        time.sleep(POLL_S)
    if obs is not None:
        try:
            stop_obs(obs, stop_file(settings))
            log.info("game closed, recording saved")
        except (RuntimeError, OSError) as exc:
            problems.append(str(exc))
            log.exception("stop failed")
    return saved, problems


def claim_single_instance(name: str = "valorant-recorder-watcher", wait_s: float = 10) -> bool:
    """True once no other watcher is running. Waits, as setup restarts one that may still be closing."""
    deadline = time.monotonic() + wait_s
    while True:
        mutex = kernel32.CreateMutexW(None, False, name)  # held until this process ends
        if mutex and ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
            return True
        if mutex:
            kernel32.CloseHandle(mutex)
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-exe", default=GAME_EXE, help="process to follow")
    parser.add_argument("--once", action="store_true", help="exit after one session (for tests)")
    args = parser.parse_args()
    settings = load()

    handler = logging.handlers.RotatingFileHandler(
        log_file(settings), maxBytes=500_000, backupCount=1, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s"
    )

    if not claim_single_instance():
        log.error("another watcher is already running")
        return 1

    settings.recordings_dir.mkdir(parents=True, exist_ok=True)
    log.info("watching for %s", args.game_exe)
    after = AfterRecording(settings)
    # If OBS is open it may still be writing one of these, so leave them for next time.
    if not is_running("obs64.exe"):
        after.add(unfinished_recordings(settings.recordings_dir))
    try:
        while True:
            problems = []
            if is_running(args.game_exe):
                saved, problems = record_session(args.game_exe, settings)
                if args.once:
                    return 1 if problems else 0
                settings = after.settings = reload(settings)
                after.add(saved)
                problems += try_clean_up(settings)
            problems += after.step()
            if problems:
                show(problems, log_file(settings))
            time.sleep(POLL_S)
    except Exception:
        log.exception("watcher crashed")
        raise


if __name__ == "__main__":
    sys.exit(main())
