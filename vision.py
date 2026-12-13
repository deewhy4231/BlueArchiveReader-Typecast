from PIL import Image, ImageChops, ImageOps
from core import Region


def detect_dialogue_region(image: Image.Image) -> Region | None:
    """Detect the standard Blue Archive story separator, not arbitrary desktop text.

    Require a long thin bright line in the lower story-panel band. If confidence
    is insufficient, return None and do not send any text to paid TTS.
    """
    width, height = image.size
    if width < 320 or height < 180:
        return None
    probe = image.convert("L").resize((480, height), Image.Resampling.BILINEAR)
    pixels = probe.tobytes()
    x1, x2 = 44, 436
    best_score, best_y = 0, None
    for y in range(max(2, round(height * .755)), min(height - 2, round(height * .835))):
        row = pixels[y * 480 + x1:y * 480 + x2]
        before = pixels[(y - 2) * 480 + x1:(y - 2) * 480 + x2]
        after = pixels[(y + 2) * 480 + x1:(y + 2) * 480 + x2]
        contrasts = [v - (p + n) / 2 for v, p, n in zip(row, before, after)]
        fraction = sum(v > 8 for v in contrasts) / len(contrasts)
        average = sum(contrasts) / len(contrasts)
        if fraction >= .65 and average >= 10 and average > best_score:
            best_score, best_y = average, y
    if best_y is None:
        return None
    left, right = round(width * .09), round(width * .88)
    top, bottom = best_y + max(3, round(height * .008)), round(height * .94)
    return Region(left, top, right - left, bottom - top)


def text_mask(image: Image.Image) -> Image.Image:
    """Only near-white game lettering, suppressing blue affiliation/background."""
    red, green, blue = image.convert("RGB").split()
    minimum = ImageChops.darker(ImageChops.darker(red, green), blue)
    maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    bright = minimum.point(lambda x: 255 if x >= 182 else 0)
    neutral = ImageChops.subtract(maximum, minimum).point(lambda x: 255 if x <= 55 else 0)
    return ImageChops.multiply(bright, neutral)


def mask_loss(previous, current):
    """Fraction of previously visible text pixels that vanished (not additions)."""
    if previous.size != current.size:
        return 1.0
    old_count = previous.histogram()[255]
    if old_count < 15:
        return 0.0
    intersection = ImageChops.multiply(previous, current).histogram()[255]
    return 1.0 - intersection / old_count


def is_ellipsis_mask(mask):
    """Conservative fallback when Windows OCR drops an ellipsis-only line.

    Require ONLY 3..18 similarly-sized, evenly-spaced small white dots on one
    row near the left of the detected story body. Empty/mixed text is rejected.
    """
    width, height = mask.size
    bounds = mask.getbbox()
    if bounds is None:
        return False
    left, top, right, bottom = bounds
    if (left > width * .12 or top > height * .65 or right - left > width * .35
            or bottom - top > max(10, height * .12)):
        return False
    image = mask.crop(bounds)
    pixels = image.load()
    points = {(x, y) for y in range(image.height) for x in range(image.width)
              if pixels[x, y] >= 128}
    if not 9 <= len(points) <= 3000:
        return False
    dots = []
    while points:
        seed = points.pop()
        stack, component = [seed], [seed]
        while stack:
            x, y = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    neighbour = (x + dx, y + dy)
                    if neighbour in points:
                        points.remove(neighbour)
                        stack.append(neighbour)
                        component.append(neighbour)
        xs, ys = zip(*component)
        w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if (not 2 <= min(w, h) or max(w, h) > max(6, height * .08)
                or not .5 <= w / h <= 2 or len(component) / (w * h) < .45):
            return False
        dots.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, w, h))
        if len(dots) > 18:
            return False
    if len(dots) < 3:
        return False
    dots.sort()
    if max(d[1] for d in dots) - min(d[1] for d in dots) > 2:
        return False
    if (max(d[2] for d in dots) > 2 * min(d[2] for d in dots)
            or max(d[3] for d in dots) > 2 * min(d[3] for d in dots)):
        return False
    gaps = [b[0] - a[0] for a, b in zip(dots, dots[1:])]
    return min(gaps) >= min(d[2] for d in dots) and max(gaps) <= 2.5 * min(gaps)


def prepare_text(image):
    mask = text_mask(image)
    # Keep relative spacing within each line, with a clean margin around the letters.
    bounds = mask.getbbox()
    if bounds is None:
        return Image.new("L", image.size, 255)
    return ImageOps.expand(ImageOps.invert(mask.crop(bounds)), border=16, fill=255)
