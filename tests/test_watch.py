import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent / "recorder"))

import watch
from settings import Settings, load

NAMES = [f"2027-01-0{day}_20-00-00.mkv" for day in range(1, 6)]  # oldest first


class TempFolder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def add(self, name, matches=None):
        path = self.folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"video")
        if matches is not None:
            watch.done_marker(path).write_text(json.dumps({"matches": matches, "clips": []}))
        return path


class RecordingsToDelete(TempFolder):
    def names(self):
        return [p.name for p in watch.recordings_to_delete(self.folder, 10)]

    def test_deletes_only_once_newer_files_hold_ten_matches(self):
        for name, matches in zip(NAMES, (1, 3, 4, 5, 5)):
            self.add(name, matches)
        self.assertEqual(self.names(), NAMES[:3])

    def test_nine_newer_matches_is_not_enough(self):
        self.add(NAMES[0], 3)
        self.add(NAMES[1], 9)
        self.assertEqual(self.names(), [])

    def test_unmarked_is_never_deleted_and_counts_as_zero(self):
        self.add(NAMES[0])
        self.add(NAMES[1], 2)
        self.add(NAMES[2])
        self.add(NAMES[3], 9)
        self.assertEqual(self.names(), [])
        self.add(NAMES[4], 1)
        self.assertEqual(self.names(), [NAMES[1]])

    def test_bad_markers_protect_the_recording(self):
        self.add(NAMES[4], 10)
        for name, text in zip(NAMES, ("not json", "[]", '{"clips": []}', '{"matches": "3"}')):
            watch.done_marker(self.add(name)).write_text(text)
        with self.assertLogs(watch.log, "ERROR") as logs:
            self.assertEqual(self.names(), [])
        self.assertEqual(len(logs.output), 4)

    def test_clips_and_other_files_are_never_considered(self):
        self.add(NAMES[4], 10)
        for name in ("ace on ascent.mp4", "clips/" + NAMES[0], "2027-01-01_20-00-00_3k.mp4"):
            self.add(name, 1)
        self.assertEqual(self.names(), [])


class CleanUp(TempFolder):
    def test_removes_recording_and_marker_only(self):
        old, new = self.add(NAMES[0], 1), self.add(NAMES[1], 10)
        clip = self.add("clips/ace.mp4")
        watch.clean_up(Settings(recordings_dir=self.folder))
        left = {p for p in self.folder.rglob("*") if p.is_file()}
        self.assertEqual(left, {new, watch.done_marker(new), clip})
        self.assertFalse(old.exists())


class Reload(TempFolder):
    def reload(self, text):
        config = self.folder / "config.toml"
        config.write_text(text)
        now = Settings(recordings_dir=self.folder, keep_matches=10, after_recording=["old"])
        with mock.patch.object(watch, "load", lambda: load(config)):
            return now, watch.reload(now)

    def test_new_choices_are_used_and_folders_stay(self):
        _, new = self.reload("keep_matches = 4\nclip_kills = 1\nrecordings_dir = 'D:/other'")
        self.assertEqual((new.keep_matches, new.recordings_dir), (4, self.folder))
        self.assertEqual(new.after_recording[2:], ["--min-kills", "1"])

    def test_broken_file_keeps_the_old_settings(self):
        with self.assertLogs(watch.log, "ERROR"):
            now, new = self.reload("keep_matches = ")
        self.assertEqual(new, now)


class AfterRecording(TempFolder):
    def run_all(self, code):
        """Run `code` for two recordings; return the problems reported."""
        after = watch.AfterRecording(Settings(
            recordings_dir=self.folder, obs_dir=self.folder, after_recording=[sys.executable, "-c", code]))
        after.add([self.add(NAMES[0]), self.add(NAMES[1])])
        problems = []
        deadline = time.monotonic() + 20
        while (after.queue or after.job) and time.monotonic() < deadline:
            problems += after.step()
            time.sleep(0.02)
        return problems

    def test_command_gets_each_path(self):
        self.assertEqual(self.run_all("import sys; open(sys.argv[1] + '.ran', 'w')"), [])
        self.assertEqual(len(list(self.folder.glob("*.ran"))), 2)

    def test_failure_is_reported(self):
        self.assertEqual(len(self.run_all("raise SystemExit('disk is full')")), 2)
        self.assertIn("disk is full", (self.folder / "clips.log").read_text())

    def test_empty_command_does_nothing(self):
        after = watch.AfterRecording(Settings(recordings_dir=self.folder, after_recording=[]))
        after.add([self.add(NAMES[0])])
        self.assertEqual(after.step(), [])
        self.assertIsNone(after.job)

    def test_interrupted_recordings_are_picked_up_again(self):
        self.add(NAMES[1])
        self.add(NAMES[0])
        self.add(NAMES[2], 1)
        self.add("holiday.mp4")
        found = watch.unfinished_recordings(self.folder)
        self.assertEqual([p.name for p in found], NAMES[:2])


class SingleInstance(unittest.TestCase):
    def test_waits_for_a_closing_watcher_but_not_forever(self):
        name = f"valorant-recorder-test-{time.time_ns()}"
        other = watch.kernel32.CreateMutexW(None, False, name)
        self.assertFalse(watch.claim_single_instance(name, wait_s=0))
        threading.Timer(0.3, watch.kernel32.CloseHandle, [other]).start()
        self.assertTrue(watch.claim_single_instance(name, wait_s=5))


if __name__ == "__main__":
    unittest.main()
