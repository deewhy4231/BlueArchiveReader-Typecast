"""Automatic game/window/story-text detection with page cancellation."""
from __future__ import annotations

import asyncio
import queue
import threading
import time

import win32gui

from capture import AdvanceInput, find_game, grab_game
from core import PageGate, StableDialogue, normalize_dialogue, pause_only
from ocr import WindowsOCR
from vision import detect_dialogue_region, is_ellipsis_mask, mask_loss, text_mask


class OCRWorker:
    def __init__(self, events: queue.Queue, cancel_speech):
        self.events = events
        self.cancel_speech = cancel_speech
        self.gate = PageGate(delay=0.5)
        self.stop_event = threading.Event()
        self.hwnd = None
        self.thread = threading.Thread(target=self.run, daemon=True, name="automatic-story-ocr")

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def advance(self, reason):
        if self.stop_event.is_set():
            return
        epoch = self.gate.advance(time.monotonic())
        self.cancel_speech()
        self.events.put(("page_changed", (self, epoch, reason)))

    def run(self):
        from winsdk._winrt import MTA, init_apartment, uninit_apartment
        loop = asyncio.new_event_loop()
        initialized, observer = False, None
        engine = None
        hwnd, last_status = None, None
        anchor, loss_frames, seen_epoch = None, 0, None
        previous_size, previous_region = None, None
        has_dialogue = False
        tracker = StableDialogue(stable_seconds=.3, blank_seconds=.5, allow_pause_only=True)

        def status(text):
            nonlocal last_status
            if text != last_status:
                self.events.put(("worker_status", (self, text)))
                last_status = text

        try:
            init_apartment(MTA)
            initialized = True
            engine = WindowsOCR()
            while not self.stop_event.is_set():
                started = time.monotonic()
                try:
                    detected = find_game()
                except RuntimeError:
                    detected = None
                if detected != hwnd:
                    if observer:
                        observer.close()
                        observer = None
                    hwnd = detected
                    self.hwnd = hwnd
                    tracker.reset()
                    previous_size, previous_region = None, None
                    has_dialogue = False
                    self.advance("게임 창 연결 변경")
                    if hwnd:
                        observer = AdvanceInput(hwnd, self.advance)
                        observer.start()
                if not hwnd:
                    status("블루 아카이브 실행 대기 중 · 게임을 실행하면 자동으로 찾습니다.")
                    self.stop_event.wait(.4)
                    continue
                if win32gui.IsIconic(hwnd):
                    if last_status != "게임 최소화 — 복원 대기 중":
                        self.advance("게임 최소화")
                    status("게임 최소화 — 복원 대기 중")
                    self.stop_event.wait(.2)
                    continue
                epoch, ready_at = self.gate.snapshot()
                if epoch != seen_epoch:
                    anchor, loss_frames = None, 0
                    tracker.candidate, tracker.samples = None, 0
                    seen_epoch = epoch
                if started < ready_at:
                    self.stop_event.wait(min(.05, ready_at - started))
                    continue
                frame = grab_game(hwnd)
                if previous_size is not None and frame.size != previous_size:
                    self.advance("게임 크기 변경 — 자동 재탐색")
                    previous_size, previous_region = frame.size, None
                    continue
                previous_size = frame.size
                region = detect_dialogue_region(frame)
                if region is None:
                    tracker.observe("", "", time.monotonic())
                    if has_dialogue:
                        self.advance("대사창 사라짐")
                        has_dialogue = False
                    previous_region = None
                    status("게임 연결됨 · 스토리 대사창을 기다리는 중")
                    self.stop_event.wait(.15)
                    continue
                has_dialogue = True
                if previous_region is not None:
                    if abs(region.top - previous_region.top) <= 3 and region.width == previous_region.width:
                        region = previous_region  # Avoid a 1px line-antialias jitter.
                    elif region != previous_region:
                        previous_region = region
                        self.advance("대사 영역 위치 변경")
                        continue
                previous_region = region
                crop = frame.crop((region.left, region.top, region.left + region.width, region.top + region.height))
                mask = text_mask(crop)
                if anchor is not None:
                    loss_frames = loss_frames + 1 if mask_loss(anchor, mask) > .28 else 0
                    if loss_frames >= 2:
                        self.advance("새 대사 감지")
                        continue
                text = normalize_dialogue(loop.run_until_complete(engine.recognize(crop, enhance=True)))
                if not text:
                    if is_ellipsis_mask(mask):
                        text = "..."
                    else:
                        # White-letter cleanup can occasionally erase recognition
                        # of short dialogue; retry the same story crop unprocessed.
                        text = normalize_dialogue(loop.run_until_complete(
                            engine.recognize(crop, enhance=False)))
                if pause_only(text):
                    text = "..."  # Stabilize dots/ellipsis/bullet OCR variants.
                if self.stop_event.is_set():
                    break
                if not self.gate.accepts(epoch, time.monotonic()):
                    continue
                self.events.put(("ocr", (self, epoch, text)))
                ready = tracker.observe("", text, time.monotonic())
                if ready:
                    anchor = mask.copy()
                    self.events.put(("stable", (self, epoch, ready[1])))
                status("대사 자동 감시 중 · F8 중지 / F9 현재 음성 중단")
                self.stop_event.wait(max(0, .12 - (time.monotonic() - started)))
        except Exception as exc:
            self.events.put(("ocr_error", (self, str(exc))))
        finally:
            if observer:
                observer.close()
            # Release WinRT objects while this thread's apartment still exists.
            engine = None
            loop.close()
            if initialized:
                uninit_apartment()
            self.events.put(("worker_done", self))
