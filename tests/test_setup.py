import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "recorder"))

import configure_obs
from settings import Settings, load


class LoadSettings(unittest.TestCase):
    def load(self, text, encoding="utf-8"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text(text, encoding=encoding)
            return load(path)

    def test_example_matches_the_defaults(self):
        example = load(ROOT / "config.example.toml")
        self.assertEqual(example, self.load(""))
        self.assertEqual(example.keep_matches, Settings().keep_matches)

    def test_home_folder_is_expanded(self):
        self.assertEqual(self.load("").recordings_dir, Path.home() / "Videos/Valorant")

    def test_other_alphabets_and_byte_order_mark(self):
        self.assertEqual(self.load("recordings_dir = 'D:/게임'", "utf-8-sig").recordings_dir,
                         Path("D:/게임"))

    def test_clips_are_made_unless_turned_off(self):
        self.assertTrue(Path(self.load("").after_recording[1]).is_file())
        self.assertEqual(self.load("after_recording = []").after_recording, [])

    def test_clip_settings_reach_the_clip_maker(self):
        self.assertEqual(self.load("").after_recording[2:], ["--min-kills", "3"])
        self.assertEqual(self.load("clip_kills = 1\nclip_clutches = false").after_recording[2:],
                         ["--min-kills", "1", "--min-clutch", "0"])

    def test_mistakes_stop_with_a_message(self):
        for text in ("keep_matchs = 3", "keep_matches = '3'", "keep_matches = 0",
                     "keep_matches = true", "clip_kills = 0", "clip_clutches = 1", "clip_clutches = 'yes'", "after_recording = 'x'", "keep_matches = "):
            with self.subTest(text), self.assertRaises(SystemExit):
                self.load(text)

    def test_missing_file_points_to_setup(self):
        with self.assertRaisesRegex(SystemExit, "setup.bat"):
            load(Path("does-not-exist.toml"))


class ConfigureObs(unittest.TestCase):
    def test_dedicated_card_beats_built_in_graphics(self):
        pick = configure_obs.pick_encoder
        self.assertEqual(pick(["Intel(R) UHD Graphics", "NVIDIA GeForce RTX 4070"]), "obs_nvenc_hevc_tex")
        self.assertEqual(pick(["AMD Radeon(TM) Graphics", "AMD Radeon RX 9070 XT"]), "h265_texture_amf")
        self.assertEqual(pick(["Microsoft Basic Display Adapter"]), "obs_x264")

    def test_bitrate_follows_screen_size(self):
        self.assertEqual(configure_obs.bitrate_kbps(2560, 1440), 30000)
        self.assertEqual(configure_obs.bitrate_kbps(1920, 1080), 16875)

    def test_profile_uses_the_screen_size(self):
        text = configure_obs.basic_ini(Path("C:/v"), "obs_x264", 1920, 1080)
        for line in ("RecEncoder=obs_x264", "BaseCX=1920", "OutputCY=1080", "RecFilePath=C:/v"):
            self.assertIn(line + "\n", text)


class StopScript(unittest.TestCase):
    def test_both_sides_use_the_same_variable(self):
        # A mismatch would leave OBS recording after the game closes.
        for name in ("watch.py", "stop_on_request.lua"):
            self.assertIn('"VALORANT_STOP_FILE"', (ROOT / "recorder" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
