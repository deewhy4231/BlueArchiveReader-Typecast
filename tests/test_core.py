import json
import tempfile
import unittest
from pathlib import Path

from core import Region, StableDialogue, load_settings, normalize_dialogue, normalize_name, save_settings


class CoreTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(normalize_dialogue("으으……\n 냄새……\nSpace"), "으으…… 냄새……")
        self.assertEqual(normalize_name("마키 나\n다이빙부"), "마키나")

    def test_typing_then_stable(self):
        tracker = StableDialogue(stable_seconds=1.0)
        self.assertIsNone(tracker.observe("마키나", "으", 0))
        self.assertIsNone(tracker.observe("마키나", "으으 냄새", 0.4))
        self.assertIsNone(tracker.observe("마키나", "으으 냄새", 1.0))
        self.assertEqual(tracker.observe("마키나", "으으 냄새", 1.5), ("마키나", "으으 냄새"))
        self.assertIsNone(tracker.observe("마키나", "으으 냄새", 2))

    def test_three_samples_minimum(self):
        tracker = StableDialogue(stable_seconds=0.6)
        self.assertIsNone(tracker.observe("", "안녕하세요", 0))
        self.assertIsNone(tracker.observe("", "안녕하세요", 2))
        self.assertEqual(tracker.observe("", "안녕하세요", 3), ("", "안녕하세요"))

    def test_new_speaker_same_text(self):
        tracker = StableDialogue(stable_seconds=0.6)
        for i in (0, 0.4, 0.8):
            tracker.observe("A", "그래", i)
        for i in (1, 1.4):
            self.assertIsNone(tracker.observe("B", "그래", i))
        self.assertEqual(tracker.observe("B", "그래", 1.8), ("B", "그래"))

    def test_blank_and_return(self):
        tracker = StableDialogue(stable_seconds=0.6)
        for i in (0, 0.4, 0.8):
            tracker.observe("A", "대사", i)
        tracker.observe("", "", 1)
        tracker.observe("", "", 3)
        for i in (4, 4.4):
            self.assertIsNone(tracker.observe("A", "대사", i))
        self.assertEqual(tracker.observe("A", "대사", 4.8), ("A", "대사"))

    def test_short_blank_does_not_repeat(self):
        tracker = StableDialogue(stable_seconds=0.6)
        for i in (0, 0.4, 0.8):
            tracker.observe("A", "대사", i)
        tracker.observe("", "", 1)
        for i in (1.2, 1.6, 2.0):
            self.assertIsNone(tracker.observe("A", "대사", i))

    def test_menu_and_punctuation_not_spoken(self):
        tracker = StableDialogue()
        for i in range(5):
            self.assertIsNone(tracker.observe("", "...\nSpace", i))

    def test_regions(self):
        bounds = {"left": -1920, "top": 0, "width": 3840, "height": 1080}
        self.assertTrue(Region(-1800, 100, 500, 200).inside(bounds))
        self.assertFalse(Region(1900, 100, 500, 200).inside(bounds))
        with self.assertRaises(ValueError):
            Region(0, 0, 2, 10)

    def test_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertEqual(load_settings(path), {})
            cfg = {"regions": {"name": Region(10, 20, 100, 30).to_dict()}, "voice_id": "example"}
            save_settings(path, cfg)
            self.assertEqual(load_settings(path), cfg)
            self.assertNotIn("api_key", path.read_text())
            path.write_text("[]")
            with self.assertRaises(ValueError):
                load_settings(path)


if __name__ == "__main__":
    unittest.main()
