"""Load config.toml. Missing settings use the defaults below; wrong ones stop the program."""
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.toml"


def make_clips_command() -> list[str]:
    return [str(ROOT / ".venv/Scripts/python.exe"), str(ROOT / "clipper/make_clips.py")]


@dataclass(frozen=True)
class Settings:
    recordings_dir: Path = Path("~/Videos/Valorant")
    obs_dir: Path = Path("~/OBS-Studio")
    keep_matches: int = 10
    min_free_gb: int = 40
    # Runs once per saved recording, with the recording's path added as the last argument.
    # An empty list turns it off.
    after_recording: list[str] = field(default_factory=make_clips_command)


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
        expected = {int: int, list[str]: list}.get(known[name], str)
        if type(value) is not expected:
            raise SystemExit(f"{path}: {name} must be {expected.__name__}, got {value!r}")
        if expected is int and value < 1:
            raise SystemExit(f"{path}: {name} must be 1 or more")
    settings = Settings(**values)
    for name in ("recordings_dir", "obs_dir"):
        object.__setattr__(settings, name, Path(getattr(settings, name)).expanduser())
    return settings
