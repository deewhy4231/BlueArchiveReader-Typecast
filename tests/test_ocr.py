"""Local OCR integration tests; do not capture the screen or use paid APIs."""
import asyncio
import sys
import threading
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


@unittest.skipUnless(sys.platform == "win32", "Windows OCR integration")
class OCRTests(unittest.TestCase):
    def test_actual_game_text_crops(self):
        from ocr import WindowsOCR
        engine = WindowsOCR()
        folder = Path(__file__).parent / "fixtures"
        if not all((folder / name).exists() for name in ("name.png", "dialogue.png")):
            self.skipTest("Local game screenshots are intentionally not distributed")
        name = asyncio.run(engine.recognize(Image.open(folder / "name.png")))
        dialogue = asyncio.run(engine.recognize(Image.open(folder / "dialogue.png")))
        self.assertEqual(name.strip(), "기관사")
        self.assertEqual(dialogue.strip(), "아하하, 어쨌든~!")

    def test_worker_apartment_restart(self):
        from ocr import WindowsOCR
        failures = []
        results = []
        def task():
            from winsdk._winrt import MTA, init_apartment, uninit_apartment
            init_apartment(MTA)
            engine = None
            try:
                engine = WindowsOCR()
                image = Image.new("RGB", (850, 110), "#253541")
                font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 32)
                ImageDraw.Draw(image).text((20, 15), "선생님, 여기에 오셨군요.", font=font, fill="white")
                results.append(asyncio.run(engine.recognize(image)))
            except Exception as exc:
                failures.append(str(exc))
            finally:
                engine = None
                uninit_apartment()
        for _ in range(2):
            thread = threading.Thread(target=task)
            thread.start()
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive(), "OCR worker timed out")
        self.assertFalse(failures, failures)
        self.assertEqual(len(results), 2)
        for result in results:
            self.assertIn("선생님", result)


if __name__ == "__main__":
    unittest.main()
