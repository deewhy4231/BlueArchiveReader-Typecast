"""Conservative, offline prosody hints; not an emotion-recognition model."""
from dataclasses import dataclass
import re
from xml.sax.saxutils import escape

BASE_RATE = 1.15
BASE_PITCH = 2.00

# Absolute engine settings, not extra boosts on top of baseline tuning.
# Windows AudioPitch supports 0..2; 2 is not a guaranteed acoustic octave shift.
PROFILES = {
    "neutral": (BASE_RATE, BASE_PITCH),
    "bright": (1.18, 2.00),
    "surprised": (1.12, 2.00),
    "quiet": (1.03, 1.90),
    "hesitant": (1.05, 1.95),
    "question": (1.12, 2.00),
}

PAUSE_PATTERN = r"(?:\.{3,}|[…⋯]+|ㅡ+|[·•]{3,})+"
PAUSES = re.compile(PAUSE_PATTERN)
BOUNDARY = re.compile(PAUSE_PATTERN + r'|[!?！？]+[”’"」』)]*|\.{2,}|[.。](?=\s|$)|\n+')
MAX_SEGMENTS = 24


@dataclass(frozen=True)
class Segment:
    text: str
    profile: str
    rate: float
    pitch: float
    pause_ms: int


def classify(text):
    if re.search(r"뭐라고|깜짝|세상에|설마|[?？][!！]|[!！][?？]", text):
        return "surprised"
    if re.search(r"미안|죄송|슬프|슬퍼|속상|외로|울고 싶|울 것 같", text):
        return "quiet"
    if re.search(r"신난|기뻐|기쁘|고마워|감사해|다행이|다행이다", text) or re.search(
            r"(?:^|\s)(?:와|야호|만세)[!！]", text):
        return "bright"
    if re.search(r"[?？]", text):
        return "question"
    if re.search(r"[…⋯]|\.{2,}", text) or re.match(r"\s*(?:저기|그게)(?:\s|[,，])", text):
        return "hesitant"
    # In particular, '!' alone is not evidence of joy or anger.
    return "neutral"


def plan_emotion(text):
    # OCR text is data, never SSML. Remove XML-invalid control characters only.
    text = "".join(c for c in text if c in "\t\n\r" or
                   0x20 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or
                   0x10000 <= ord(c) <= 0x10FFFF)
    chunks, start = [], 0
    for match in BOUNDARY.finditer(text):
        if len(chunks) >= MAX_SEGMENTS - 1:
            break
        chunks.append(text[start:match.end()])
        start = match.end()
    if start < len(text):
        chunks.append(text[start:])
    segments = []
    for chunk in chunks:
        if not chunk.strip():
            # Preserve whitespace in the previous chunk.
            if segments:
                last = segments[-1]
                segments[-1] = Segment(last.text + chunk, last.profile,
                                       last.rate, last.pitch, last.pause_ms)
            continue
        profile = classify(chunk)
        rate, pitch = PROFILES[profile]
        pause = 500 if re.search(PAUSE_PATTERN + r"\s*$", chunk) else 0
        segments.append(Segment(chunk, profile, rate, pitch, pause))
    return segments


def build_ssml(text, expressive=True):
    parts = []
    for segment in plan_emotion(text):
        rate = round(((segment.rate if expressive else BASE_RATE) - 1) * 100)
        pitch = round(((segment.pitch if expressive else BASE_PITCH) - 1) * 100)
        body, start = [], 0
        for match in PAUSES.finditer(segment.text):
            body.append(escape(segment.text[start:match.start()]))
            body.append('<break time="500ms"/>')
            start = match.end()
        body.append(escape(segment.text[start:]))
        parts.append(f'<prosody rate="{rate:+d}%" pitch="{pitch:+d}%">'
                     f'{"".join(body)}</prosody>')
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xml:lang="ko-KR">' + "".join(parts) + "</speak>")
