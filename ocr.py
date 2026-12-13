"""Windows built-in OCR. Pixels never leave this computer."""
from __future__ import annotations

import asyncio

from PIL import Image
from vision import prepare_text


class WindowsOCR:
    def __init__(self):
        from winsdk.windows.globalization import Language
        from winsdk.windows.media.ocr import OcrEngine
        self.engine = OcrEngine.try_create_from_language(Language("ko"))
        if self.engine is None:
            raise RuntimeError(
                "Windows 한국어 OCR이 없습니다. Windows 설정 → 시간 및 언어 → 언어 및 지역에서 "
                "한국어 언어 옵션의 ‘광학 문자 인식’을 설치한 뒤 다시 실행하세요."
            )
        self.max_dimension = OcrEngine.max_image_dimension

    async def recognize(self, image: Image.Image, enhance=True) -> str:
        from winsdk.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winsdk.windows.storage.streams import DataWriter
        if enhance:
            image = prepare_text(image)
        scale = min(2.0, self.max_dimension / max(image.size))
        if scale != 1:
            image = image.resize((max(1, round(image.width * scale)),
                                  max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
        image = image.convert("RGBA")
        writer = DataWriter()
        bitmap = None
        try:
            writer.write_bytes(image.tobytes("raw", "BGRA"))
            buffer = writer.detach_buffer()
            bitmap = SoftwareBitmap.create_copy_from_buffer(
                buffer, BitmapPixelFormat.BGRA8, image.width, image.height, BitmapAlphaMode.IGNORE)
            result = await self.engine.recognize_async(bitmap)
            return "\n".join(line.text for line in result.lines)
        finally:
            if bitmap is not None:
                bitmap.close()
            writer.close()


def self_test():
    from winsdk.windows.media.ocr import OcrEngine
    languages = [(lang.language_tag, lang.display_name) for lang in OcrEngine.available_recognizer_languages]
    print("OCR languages:", languages)
    engine = WindowsOCR()
    print("Korean OCR ready; max dimension:", engine.max_dimension)
    print("Blank image result:", repr(asyncio.run(engine.recognize(Image.new("RGB", (320, 80), "white")))))


if __name__ == "__main__":
    self_test()
