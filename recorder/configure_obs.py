"""Write the OBS profile and scene used by watch.py. Safe to re-run with OBS closed."""
import ctypes
import json
import subprocess
from pathlib import Path

from settings import Settings, load
from watch import GAME_EXE, is_running

WINDOW = f"VALORANT  :UnrealWindow:{GAME_EXE}"
MATCH_EXE = 2  # match the window by executable, whatever its title

# First match wins, so a dedicated card beats the processor's built-in graphics.
ENCODERS = (
    ("nvidia", "obs_nvenc_hevc_tex"),
    ("amd", "h265_texture_amf"),
    ("radeon", "h265_texture_amf"),
    ("intel", "obs_qsv11_hevc"),
)
SOFTWARE_ENCODER = "obs_x264"

USER_INI = """[General]
FirstRun=true
EnableAutoUpdates=false

[Basic]
Profile=Valorant
ProfileDir=Valorant
SceneCollection=Valorant
SceneCollectionFile=Valorant
ConfigOnNewProfile=false

[BasicWindow]
SysTrayEnabled=true
SysTrayWhenStarted=true
SysTrayMinimizeToTray=true
PreviewEnabled=false
"""

def pick_encoder(gpu_names: list[str]) -> str:
    for brand, encoder in ENCODERS:
        if any(brand in name.lower() for name in gpu_names):
            return encoder
    return SOFTWARE_ENCODER


def gpu_names() -> list[str]:
    command = "(Get-CimInstance Win32_VideoController).Name"
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, check=True, timeout=30,
    )
    return result.stdout.splitlines()


def main_screen_size() -> tuple[int, int]:
    user32 = ctypes.WinDLL("user32")
    user32.SetProcessDPIAware()  # otherwise Windows reports the scaled-down size
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def bitrate_kbps(width: int, height: int) -> int:
    """30 Mbps at 1440p, in proportion for other sizes."""
    return round(30000 * width * height / (2560 * 1440))


def basic_ini(recordings: Path, encoder: str, width: int, height: int) -> str:
    return f"""[General]
Name=Valorant

[Output]
Mode=Advanced
FilenameFormatting=%CCYY-%MM-%DD_%hh-%mm-%ss

[AdvOut]
RecType=Standard
RecFilePath={recordings.as_posix()}
RecFormat2=mkv
RecEncoder={encoder}
RecTracks=1
RecAudioEncoder=ffmpeg_aac
Track1Bitrate=192

[Video]
BaseCX={width}
BaseCY={height}
OutputCX={width}
OutputCY={height}
FPSType=0
FPSCommon=60

[Audio]
SampleRate=48000
ChannelSetup=Stereo
"""


def encoder_settings(encoder: str, width: int, height: int) -> dict:
    # One keyframe a second, so clips can later be cut without re-encoding.
    values = {"rate_control": "VBR", "bitrate": bitrate_kbps(width, height), "keyint_sec": 1}
    if encoder == "h265_texture_amf":
        values["preset"] = "quality"
    elif encoder == SOFTWARE_ENCODER:
        values["preset"] = "veryfast"
    return values


def scene_collection(width: int, height: int) -> dict:
    def item(name: str, item_id: int) -> dict:
        return {
            "name": name, "id": item_id, "visible": True, "align": 5,
            "pos": {"x": 0.0, "y": 0.0}, "scale": {"x": 1.0, "y": 1.0},
            "bounds_type": 2, "bounds_align": 0, "bounds": {"x": float(width), "y": float(height)},
        }

    target = {"window": WINDOW, "priority": MATCH_EXE}
    return {
        "name": "Valorant",
        "current_scene": "Valorant",
        "current_program_scene": "Valorant",
        "scene_order": [{"name": "Valorant"}],
        "sources": [
            {"id": "game_capture", "name": "Valorant video",
             "settings": {**target, "capture_mode": "window", "capture_cursor": True}},
            {"id": "wasapi_process_output_capture", "name": "Valorant sound",
             "settings": target, "mixers": 1},
            {"id": "scene", "name": "Valorant", "settings": {
                "id_counter": 2,
                "items": [item("Valorant video", 1), item("Valorant sound", 2)]}},
        ],
        "modules": {"scripts-tool": [
            {"path": (Path(__file__).parent / "stop_on_request.lua").as_posix(), "settings": {}}
        ]},
    }


def main() -> None:
    if is_running("obs64.exe"):
        raise SystemExit("Close OBS first: it overwrites these files when it exits.")
    settings: Settings = load()
    encoder = pick_encoder(gpu_names())
    width, height = main_screen_size()
    config = settings.obs_dir / "config/obs-studio"
    profile = config / "basic/profiles/Valorant"
    scenes = config / "basic/scenes"
    for folder in (profile, scenes, settings.recordings_dir):
        folder.mkdir(parents=True, exist_ok=True)
    (settings.obs_dir / "portable_mode.txt").touch()
    (config / "global.ini").write_text("[General]\nEnableAutoUpdates=false\n", encoding="utf-8")
    (config / "user.ini").write_text(USER_INI, encoding="utf-8")
    (profile / "basic.ini").write_text(
        basic_ini(settings.recordings_dir, encoder, width, height), encoding="utf-8")
    (profile / "recordEncoder.json").write_text(
        json.dumps(encoder_settings(encoder, width, height)), encoding="utf-8")
    (scenes / "Valorant.json").write_text(
        json.dumps(scene_collection(width, height), indent=2), encoding="utf-8")
    print(f"OBS will record {width}x{height} at 60 fps with {encoder}")


if __name__ == "__main__":
    main()
