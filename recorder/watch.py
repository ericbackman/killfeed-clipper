"""Record Valorant with OBS for exactly as long as the game is open.

Polls for the game process. When it appears, starts OBS in the tray, already
recording. When it goes, asks OBS to stop by writing a stop file that
stop_on_request.lua (loaded inside OBS) watches for, then closes OBS.

Failures are logged at once and shown in a message box after the game closes,
so nothing takes focus mid-match. Standard library only; Windows only.
"""
import argparse
import ctypes
import logging
import logging.handlers
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

GAME_EXE = "VALORANT-Win64-Shipping.exe"
OBS_ROOT = Path.home() / "OBS-Studio"
RECORDINGS = Path.home() / "Videos" / "Valorant"
STOP_FILE = OBS_ROOT / "stop-recording.request"
LOG_FILE = OBS_ROOT / "watcher.log"

POLL_S = 3
MIN_FREE_GB = 40  # about 3 hours at 30 Mbps
START_TIMEOUT_S = 60
STOP_TIMEOUT_S = 60
MAX_STARTS = 3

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


def recordings() -> set[Path]:
    return set(RECORDINGS.glob("*.mkv"))


def start_obs() -> tuple[subprocess.Popen, Path]:
    """Start OBS recording and prove it: a new file must appear and grow."""
    free_gb = shutil.disk_usage(RECORDINGS).free / 1e9
    if free_gb < MIN_FREE_GB:
        raise RuntimeError(f"only {free_gb:.0f} GB free, need {MIN_FREE_GB} GB")
    if is_running("obs64.exe"):
        raise RuntimeError("OBS is already open, so automatic recording left it alone")

    STOP_FILE.unlink(missing_ok=True)
    # A leftover marker from a crash makes OBS open a dialog and wait for a click.
    for marker in (OBS_ROOT / "config/obs-studio/.sentinel").glob("run_*"):
        marker.unlink()

    before = recordings()
    exe = OBS_ROOT / "bin/64bit/obs64.exe"
    show_minimized_no_focus = subprocess.STARTUPINFO(
        dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=7
    )
    obs = subprocess.Popen(
        [str(exe), "--portable", "--minimize-to-tray", "--startrecording",
         "--profile", "Valorant", "--collection", "Valorant"],
        cwd=exe.parent,
        env={**os.environ, "VALORANT_STOP_FILE": str(STOP_FILE)},
        startupinfo=show_minimized_no_focus,
    )
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline and obs.poll() is None:
        for path in recordings() - before:
            if path.stat().st_size > 0:
                log.info("recording to %s", path)
                return obs, path
        time.sleep(1)
    if obs.poll() is None:
        obs.terminate()
    raise RuntimeError("OBS started but no recording file appeared")


def stop_obs(obs: subprocess.Popen) -> None:
    """Stop the recording cleanly, then close OBS."""
    STOP_FILE.touch()
    deadline = time.monotonic() + STOP_TIMEOUT_S
    # The Lua script deletes the file once the recording is fully written.
    while STOP_FILE.exists() and obs.poll() is None and time.monotonic() < deadline:
        time.sleep(0.5)
    if STOP_FILE.exists():
        STOP_FILE.unlink()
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


def record_session(game_exe: str) -> list[str]:
    """Record until the game closes. Returns the problems hit, if any."""
    problems: list[str] = []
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
                obs, _ = start_obs()
            except (RuntimeError, OSError) as exc:
                problems.append(f"Recording did not start: {exc}")
                log.exception("start attempt %d failed", starts)
        time.sleep(POLL_S)
    if obs is not None:
        try:
            stop_obs(obs)
            log.info("game closed, recording saved")
        except (RuntimeError, OSError) as exc:
            problems.append(str(exc))
            log.exception("stop failed")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-exe", default=GAME_EXE, help="process to follow")
    parser.add_argument("--once", action="store_true", help="exit after one session (for tests)")
    args = parser.parse_args()

    handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=500_000, backupCount=1, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s"
    )

    mutex = kernel32.CreateMutexW(None, False, "valorant-recorder-watcher")
    if not mutex or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log.error("another watcher is already running")
        return 1

    RECORDINGS.mkdir(parents=True, exist_ok=True)
    log.info("watching for %s", args.game_exe)
    try:
        while True:
            if is_running(args.game_exe):
                problems = record_session(args.game_exe)
                if args.once:
                    return 1 if problems else 0
                if problems:
                    text = "\n".join(dict.fromkeys(problems)) + f"\n\nLog: {LOG_FILE}"
                    user32.MessageBoxW(None, text, "Valorant recorder", 0x30)
            time.sleep(POLL_S)
    except Exception:
        log.exception("watcher crashed")
        raise


if __name__ == "__main__":
    sys.exit(main())
