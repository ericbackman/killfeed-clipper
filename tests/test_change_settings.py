import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "recorder"))

import change_settings


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text((ROOT / "config.example.toml").read_text(encoding="utf-8"), encoding="utf-8")
    return path


def answer(config, *answers):
    left = list(answers)
    change_settings.main(config, ask=lambda _: left.pop(0))
    assert not left
    return tomllib.loads(config.read_text(encoding="utf-8"))


def test_pressing_enter_changes_nothing(config):
    before = config.read_text(encoding="utf-8")
    answer(config, "", "", "")
    assert config.read_text(encoding="utf-8") == before


def test_new_answers_are_saved_and_notes_stay(config, capsys):
    values = answer(config, "1", "no", "4")
    assert (values["clip_kills"], values["clip_clutches"], values["keep_matches"]) == (1, False, 4)
    assert "# Don't start recording with less free space" in config.read_text(encoding="utf-8")
    assert "older than your last 4 games will be deleted" in capsys.readouterr().out


def test_wrong_answers_are_asked_again(config):
    values = answer(config, "0", "6", "lots", "2", "maybe", "Y", "-1", "20")
    assert (values["clip_kills"], values["clip_clutches"], values["keep_matches"]) == (2, True, 20)


def test_older_file_without_the_new_settings(config):
    config.write_text("\ufeffkeep_matches = 10  # my note\nrecordings_dir = 'D:/게임'", encoding="utf-8")
    values = answer(config, "1", "", "12")
    assert values == {"keep_matches": 12, "recordings_dir": "D:/게임", "clip_kills": 1, "clip_clutches": True}
    assert "keep_matches = 12  # my note" in config.read_text(encoding="utf-8")


def test_broken_file_is_left_alone(config):
    config.write_text("keep_matches = ")
    with pytest.raises(SystemExit):
        answer(config, "1", "", "")
    assert config.read_text() == "keep_matches = "


def test_nothing_else_is_left_behind(config):
    answer(config, "1", "", "")
    assert [p.name for p in config.parent.iterdir()] == ["config.toml"]
