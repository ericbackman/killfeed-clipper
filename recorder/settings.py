"""Load config.toml. Missing settings use the defaults below; wrong ones stop the program."""
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.toml"


@dataclass(frozen=True)
class Settings:
    recordings_dir: Path = Path("~/Videos/Valorant")
    obs_dir: Path = Path("~/OBS-Studio")
    keep_matches: int = 10
    clip_kills: int = 3
    clip_clutches: bool = True
    min_free_gb: int = 40
    # Runs once per saved recording, with the recording's path added as the last argument.
    # load() fills in the clip maker if this is missing. An empty list turns it off.
    after_recording: list[str] | None = None


def make_clips_command(settings: Settings) -> list[str]:
    command = [str(ROOT / ".venv/Scripts/python.exe"), str(ROOT / "clipper/make_clips.py"),
               "--min-kills", str(settings.clip_kills)]
    return command if settings.clip_clutches else [*command, "--min-clutch", "0"]


def load(path: Path = CONFIG_FILE) -> Settings:
    if not path.exists():
        raise SystemExit(f"{path} is missing. Run setup.bat first.")
    try:
        # utf-8-sig: Notepad and Windows PowerShell may add a byte order mark.
        values = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as exc:
        raise SystemExit(f"{path} has a typo: {exc}") from exc

    known = {f.name: f.type for f in fields(Settings)}
    for name, value in values.items():
        if name not in known:
            raise SystemExit(f"{path}: unknown setting {name!r}")
        expected = {int: int, bool: bool, list[str] | None: list}.get(known[name], str)
        if type(value) is not expected:
            wanted = {int: "a whole number", bool: "true or false", list: "a list"}.get(expected, "text in quotes")
            raise SystemExit(f"{path}: {name} must be {wanted}, got {value!r}")
        if expected is int and value < 1:
            raise SystemExit(f"{path}: {name} must be 1 or more")
    settings = Settings(**values)
    for name in ("recordings_dir", "obs_dir"):
        object.__setattr__(settings, name, Path(getattr(settings, name)).expanduser())
    if settings.after_recording is None:
        object.__setattr__(settings, "after_recording", make_clips_command(settings))
    return settings
