"""Pure state logic: no capture, network, or speech side effects."""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path


def normalize_dialogue(value: str) -> str:
    lines = [line.strip() for line in value.splitlines()]
    lines = [line for line in lines if line.lower() not in {"space", "auto", "menu"}]
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def normalize_name(value: str) -> str:
    first = next((s.strip() for s in value.splitlines() if s.strip()), "")
    return re.sub(r"\s+", "", first)[:40]


def readable(text: str) -> bool:
    return bool(re.search(r"[가-힣A-Za-z0-9ぁ-んァ-ン一-龥]", text))


def pause_only(text: str) -> bool:
    """Only explicit pause marks, never an empty or arbitrary punctuation screen."""
    compact = re.sub(r"\s+", "", text)
    return bool(re.fullmatch(r"(?:\.{3,}|[…⋯]+|ㅡ+|[·•]{3,})+", compact))


@dataclass(frozen=True)
class Region:
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self):
        if self.width < 8 or self.height < 8:
            raise ValueError("영역은 가로·세로 최소 8픽셀이어야 합니다.")

    def inside(self, bounds: dict) -> bool:
        return (self.left >= bounds["left"] and self.top >= bounds["top"]
                and self.left + self.width <= bounds["left"] + bounds["width"]
                and self.top + self.height <= bounds["top"] + bounds["height"])

    def to_dict(self) -> dict:
        return asdict(self)


class StableDialogue:
    """Read only stable text; reset duplicates after a sustained blank screen."""

    def __init__(self, stable_seconds=1.2, min_samples=3, blank_seconds=1.5,
                 allow_pause_only=False):
        self.stable_seconds = stable_seconds
        self.min_samples = min_samples
        self.blank_seconds = blank_seconds
        self.allow_pause_only = allow_pause_only
        self.reset()

    def reset(self):
        self.candidate = None
        self.since = 0.0
        self.samples = 0
        self.last_spoken = None
        self.blank_since = None

    def observe(self, speaker: str, text: str, now: float):
        item = (normalize_name(speaker), normalize_dialogue(text))
        if not readable(item[1]) and not (self.allow_pause_only and pause_only(item[1])):
            self.candidate = None
            self.samples = 0
            if self.blank_since is None:
                self.blank_since = now
            if now - self.blank_since >= self.blank_seconds:
                self.last_spoken = None
            return None
        self.blank_since = None
        if item != self.candidate:
            self.candidate, self.since, self.samples = item, now, 1
            return None
        self.samples += 1
        if self.samples < self.min_samples or now - self.since < self.stable_seconds:
            return None
        if self.last_spoken is not None:
            same_speaker = self.last_spoken[0] == item[0]
            almost_same = SequenceMatcher(None, self.last_spoken[1], item[1]).ratio() >= 0.98
            if same_speaker and almost_same:
                return None
        self.last_spoken = item
        return item


class PageGate:
    """Thread-safe page epoch; late OCR results must not restart an old line."""
    def __init__(self, delay=0.5):
        self.delay = delay
        self.lock = threading.Lock()
        self.epoch = 0
        self.ready_at = 0.0

    def advance(self, now):
        with self.lock:
            self.epoch += 1
            self.ready_at = now + self.delay
            return self.epoch

    def snapshot(self):
        with self.lock:
            return self.epoch, self.ready_at

    def accepts(self, epoch, now):
        with self.lock:
            return self.epoch == epoch and now >= self.ready_at

    def dispatch(self, epoch, now, callback):
        # Prevent input cancellation racing with a late GUI-side speech enqueue.
        with self.lock:
            if self.epoch != epoch or now < self.ready_at:
                return False
            callback()
            return True


def relative_region(region: Region, width: int, height: int) -> dict:
    if width < 1 or height < 1 or not region.inside(
            {"left": 0, "top": 0, "width": width, "height": height}):
        raise ValueError("선택 영역이 게임 화면 밖입니다.")
    return {"x": region.left / width, "y": region.top / height,
            "w": region.width / width, "h": region.height / height}


def resolve_region(value: dict, width: int, height: int) -> Region:
    x, y, w, h = (float(value[k]) for k in ("x", "y", "w", "h"))
    if min(x, y) < 0 or min(w, h) <= 0 or x + w > 1.00001 or y + h > 1.00001:
        raise ValueError("게임 상대 영역 값이 잘못되었습니다. 영역을 다시 지정하세요.")
    left, top = round(x * width), round(y * height)
    right, bottom = min(width, round((x + w) * width)), min(height, round((y + h) * height))
    return Region(left, top, right - left, bottom - top)


def load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("설정 파일이 JSON 객체가 아닙니다.")
    return value


def save_settings(path: Path, settings: dict):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)
