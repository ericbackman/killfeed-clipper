"""Write the OBS profile and scene used by watch.py. Safe to re-run with OBS closed."""
import json
from pathlib import Path

from watch import GAME_EXE, OBS_ROOT, RECORDINGS, is_running

WINDOW = f"VALORANT  :UnrealWindow:{GAME_EXE}"
MATCH_EXE = 2  # match the window by executable, whatever its title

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

BASIC_INI = f"""[General]
Name=Valorant

[Output]
Mode=Advanced
FilenameFormatting=%CCYY-%MM-%DD_%hh-%mm-%ss

[AdvOut]
RecType=Standard
RecFilePath={RECORDINGS.as_posix()}
RecFormat2=mkv
RecEncoder=h265_texture_amf
RecTracks=1
RecAudioEncoder=ffmpeg_aac
Track1Bitrate=192

[Video]
BaseCX=2560
BaseCY=1440
OutputCX=2560
OutputCY=1440
FPSType=0
FPSCommon=60

[Audio]
SampleRate=48000
ChannelSetup=Stereo
"""

# One keyframe a second, so clips can later be cut without re-encoding.
ENCODER = {"rate_control": "VBR", "bitrate": 30000, "keyint_sec": 1, "preset": "quality"}


def scene_collection() -> dict:
    def item(name: str, item_id: int) -> dict:
        return {
            "name": name, "id": item_id, "visible": True, "align": 5,
            "pos": {"x": 0.0, "y": 0.0}, "scale": {"x": 1.0, "y": 1.0},
            "bounds_type": 2, "bounds_align": 0, "bounds": {"x": 2560.0, "y": 1440.0},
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
    config = OBS_ROOT / "config/obs-studio"
    profile = config / "basic/profiles/Valorant"
    scenes = config / "basic/scenes"
    for folder in (profile, scenes, RECORDINGS):
        folder.mkdir(parents=True, exist_ok=True)
    (OBS_ROOT / "portable_mode.txt").touch()
    (config / "global.ini").write_text("[General]\nEnableAutoUpdates=false\n", encoding="utf-8")
    (config / "user.ini").write_text(USER_INI, encoding="utf-8")
    (profile / "basic.ini").write_text(BASIC_INI, encoding="utf-8")
    (profile / "recordEncoder.json").write_text(json.dumps(ENCODER), encoding="utf-8")
    (scenes / "Valorant.json").write_text(json.dumps(scene_collection(), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
