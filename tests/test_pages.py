import unittest

from PIL import Image, ImageDraw

from core import PageGate, Region, relative_region, resolve_region
from vision import mask_loss, prepare_text, text_mask


class PageTests(unittest.TestCase):
    def test_half_second_cooldown(self):
        gate = PageGate()
        epoch = gate.advance(10)
        self.assertFalse(gate.accepts(epoch, 10.499))
        self.assertTrue(gate.accepts(epoch, 10.5))

    def test_new_click_restarts_delay(self):
        gate = PageGate()
        old = gate.advance(10)
        current = gate.advance(10.4)
        self.assertFalse(gate.accepts(old, 20))
        self.assertFalse(gate.accepts(current, 10.89))
        self.assertTrue(gate.accepts(current, 10.9))

    def test_stale_ocr_cannot_enqueue_speech(self):
        gate = PageGate()
        old = gate.advance(1)
        current = gate.advance(2)
        spoken = []
        self.assertFalse(gate.dispatch(old, 9, lambda: spoken.append("old")))
        self.assertTrue(gate.dispatch(current, 9, lambda: spoken.append("new")))
        self.assertEqual(spoken, ["new"])

    def test_relative_coordinates_not_desktop_pixels(self):
        relative = relative_region(Region(100, 600, 400, 100), 1600, 900)
        self.assertEqual(resolve_region(relative, 800, 450), Region(50, 300, 200, 50))
        self.assertEqual(resolve_region(relative, 1600, 900), Region(100, 600, 400, 100))
        with self.assertRaises(ValueError):
            resolve_region({"x": .9, "y": .5, "w": .4, "h": .1}, 1600, 900)

    def test_blue_affiliation_filtered(self):
        image = Image.new("RGB", (100, 30), (40, 50, 60))
        draw = ImageDraw.Draw(image)
        draw.rectangle((1, 1, 20, 20), fill=(240, 245, 250))
        draw.rectangle((40, 1, 70, 20), fill=(90, 200, 250))
        mask = text_mask(image)
        self.assertEqual(mask.getpixel((10, 10)), 255)
        self.assertEqual(mask.getpixel((50, 10)), 0)

    def test_typewriter_additions_not_page_advance(self):
        previous = Image.new("L", (100, 30), 0)
        ImageDraw.Draw(previous).rectangle((1, 1, 20, 20), fill=255)
        current = previous.copy()
        ImageDraw.Draw(current).rectangle((30, 1, 60, 20), fill=255)
        self.assertEqual(mask_loss(previous, current), 0)
        self.assertGreater(mask_loss(current, previous), .28)

    def test_blank_text_clean_background(self):
        image = prepare_text(Image.new("RGB", (100, 30), (40, 50, 60)))
        self.assertEqual(image.getextrema(), (255, 255))


if __name__ == "__main__":
    unittest.main()
