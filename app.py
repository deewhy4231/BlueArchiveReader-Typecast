"""Separate Typecast Smart Emotion edition. API key stays in memory."""
from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from core import normalize_dialogue
from typecast_speech import SpeechService, MODEL
from worker import OCRWorker
from ocr_setup import install_ocr, probe_ocr
from capture import send_game_space

VERSION = "1.0.0-typecast"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "BlueArchiveReader"


def enable_dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


class Hotkeys:
    def __init__(self, events):
        self.events = events
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="hotkeys")
        self.thread.start()

    def run(self):
        api = ctypes.windll.user32
        identifiers = [i for i, key in ((1, 0x77), (2, 0x78)) if api.RegisterHotKey(None, i, 0x4000, key)]
        self.events.put(("hotkeys", identifiers))
        try:
            msg = wintypes.MSG()
            while not self.closed.wait(.05):
                while api.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == 0x0312:
                        self.events.put(("hotkey", int(msg.wParam)))
        finally:
            for i in identifiers:
                api.UnregisterHotKey(None, i)

    def close(self):
        self.closed.set()
        self.thread.join(timeout=.5)


class ReaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("블루아카 대사 리더 · Typecast Smart Emotion")
        self.root.geometry("630x590")
        self.root.minsize(630, 590)
        self.root.configure(background="#f4f8fc")
        self.events = queue.Queue()
        self.speech = SpeechService(self.events)
        self.worker = None
        self.closing = False
        self.auto_next = tk.BooleanVar(value=False)
        self.emotion = tk.BooleanVar(value=True)
        self.key = tk.StringVar()
        self.previous_dialogue = ""
        self.voice_label = tk.StringVar(value="여성 음성 자동 선택 · SSFM 3.1 · 속도 1.15배")
        self.usage = tk.StringVar(value="이번 실행 API 합성 접수: 0자")
        self.auto_next_active = False
        self.pending_advance = None
        self.last_worker_status = ""
        self.ocr_ready = False
        self.checking_ocr = False
        self.installing_ocr = False
        self.status = tk.StringVar(value="타입캐스트 API 키를 입력하세요.")
        self.last_text = tk.StringVar(value="아직 읽은 대사가 없습니다.")
        self._build()
        self.hotkeys = Hotkeys(self.events)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(80, self.drain)
        self.root.after(150, self.check_ocr)

    def _build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Malgun Gothic", 10))
        style.configure("Title.TLabel", font=("Malgun Gothic", 19, "bold"), foreground="#176da1")
        style.configure("Start.TButton", font=("Malgun Gothic", 12, "bold"), padding=9)
        body = ttk.Frame(self.root, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="블루아카 자동 대사 리더", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, textvariable=self.voice_label).pack(anchor="w", pady=(3, 15))
        ttk.Label(body, text="타입캐스트 API 키").pack(anchor="w")
        self.key_entry = ttk.Entry(body, textvariable=self.key, show="•", font=("Segoe UI", 11))
        self.key_entry.pack(fill="x", pady=(4, 10))
        ttk.Button(body, text="음성 테스트 (API 사용량 차감)", command=self.test_voice).pack(fill="x", pady=(0, 10))
        self.auto_check = ttk.Checkbutton(
            body, text="자동읽기 · 다 읽으면 Space로 다음 대사 넘기기",
            variable=self.auto_next)
        self.auto_check.pack(anchor="w", pady=(0, 8))
        ttk.Checkbutton(
            body, text="스마트 이모션 · 타입캐스트가 문맥에 맞춰 감정 표현",
            variable=self.emotion).pack(anchor="w", pady=(0, 8))
        self.button = ttk.Button(body, text="한국어 OCR 확인 중…", style="Start.TButton",
                                 command=self.toggle, state="disabled")
        self.button.pack(fill="x")
        ttk.Label(body, textvariable=self.status, wraplength=530, foreground="#235d7c").pack(anchor="w", pady=(12, 4))
        ttk.Label(body, textvariable=self.last_text, wraplength=530, foreground="#495663").pack(anchor="w")
        ttk.Label(body, textvariable=self.usage, wraplength=570, foreground="#677987").pack(anchor="w", pady=(8, 0))
        ttk.Label(body, text="시작 시 자동 최소화 · F8 감시 중지/시작 · F9 음성 중단",
                  foreground="#677987").pack(anchor="w", pady=(5, 0))
        ttk.Label(body, text="시작·테스트 시 대사와 이전 대사가 타입캐스트에 전송되고 사용량이 차감됩니다.\n키는 메모리에만 보관합니다. 무료 API 플랜은 비상업적 이용·출처 표기가 필요합니다.\nAI 음성: Typecast https://typecast.ai",
                  wraplength=570, foreground="#9c7027", font=("Malgun Gothic", 9)).pack(anchor="w", pady=(5, 0))

    def toggle(self):
        if self.worker is not None:
            self.stop()
        else:
            self.start()

    def start(self):
        if self.worker is not None:
            return
        if not self.ocr_ready:
            self.check_ocr()
            return
        if not self.key.get().strip():
            self.root.deiconify()
            messagebox.showinfo("API 키 필요", "타입캐스트 API 콘솔에서 발급한 키를 입력하세요. 웹 스튜디오 구독과 API 플랜은 별개입니다.", parent=self.root)
            self.key_entry.focus_set()
            return
        self.worker = OCRWorker(self.events, self.speech.stop)
        self.auto_next_active = self.auto_next.get()
        self.pending_advance = None
        self.previous_dialogue = ""
        self.key_entry.configure(state="disabled")
        self.auto_check.configure(state="disabled")
        self.worker.start()
        self.button.configure(text="감시 중지")
        self.status.set("게임 창 자동 탐색 중 · F8로 중지할 수 있습니다.")
        self.root.iconify()

    def check_ocr(self):
        if self.checking_ocr or self.installing_ocr:
            return
        self.checking_ocr = True
        self.button.configure(text="한국어 OCR 확인 중…", state="disabled")
        self.status.set("이 PC의 Windows 한국어 OCR 설치 여부를 확인하고 있습니다.")
        def task():
            self.events.put(("ocr_probe", probe_ocr()))
        threading.Thread(target=task, daemon=True, name="ocr-capability-check").start()

    def begin_ocr_install(self):
        self.installing_ocr = True
        self.button.configure(text="Windows OCR 설치 중…", state="disabled")
        self.status.set("한국어 OCR 자동 설치 중입니다. 관리자 승인(UAC)을 허용하고 Windows 설치 창이 끝날 때까지 기다려 주세요.")
        self.root.deiconify()
        def task():
            try:
                result = install_ocr()
            except Exception as exc:
                result = {"ok": False, "message": f"OCR 설치 오류: {exc}"}
            if result.get("ok"):
                result["probe"] = probe_ocr()
            self.events.put(("ocr_install", result))
        threading.Thread(target=task, daemon=True, name="windows-ocr-installer").start()

    def stop(self, reason="감시를 중지했습니다."):
        self.auto_next_active = False
        self.pending_advance = None
        self.previous_dialogue = ""
        if self.worker is not None:
            self.worker.stop()
            self.button.configure(text="중지 중…")
        else:
            self.button.configure(text="감시 시작")
        self.speech.stop()
        self.status.set(reason)

    def read(self, text, worker=None, epoch=None):
        self.pending_advance = None
        text = normalize_dialogue(text)
        if not text:
            return
        try:
            generation = self.speech.say(
                text, key=self.key.get(), emotion=self.emotion.get(),
                previous_text=self.previous_dialogue if worker is not None else "")
            if worker is not None:
                self.previous_dialogue = text
            if self.auto_next_active and worker is not None:
                self.pending_advance = (generation, worker, epoch)
        except Exception as exc:
            self.stop(str(exc))
            self.root.deiconify()

    def speech_finished(self, generation):
        pending = self.pending_advance
        if pending is None or generation != pending[0]:
            return
        self.pending_advance = None  # Consume once, even when a safety check fails.
        _, worker, epoch = pending
        if (not self.auto_next_active or self.closing or self.worker is not worker
                or worker.stop_event.is_set() or not self.speech.is_current(generation)):
            return
        sent = []
        def advance():
            if self.speech.is_current(generation):
                sent.append(send_game_space(worker.hwnd))
        try:
            worker.gate.dispatch(epoch, time.monotonic(), advance)
            if sent and sent[0]:
                worker.advance("자동읽기 — 음성 완료 후 Space")
            elif sent:
                self.status.set("자동 넘김 건너뜀 · 게임이 활성 창인지 확인하세요.")
        except Exception as exc:
            self.stop("자동 넘김 오류: " + str(exc))
            self.root.deiconify()

    def test_voice(self):
        if self.worker is not None:
            self.stop()
        self.read("네? 선생님! 와! 만나서 기뻐요! 저... 늦어서 미안해요ㅡ 이제 함께 가실까요?"
                  if self.emotion.get() else
                  "선생님, 안녕하세요. 한국어 여성 음성 테스트입니다. 소리가 잘 들리시나요?")

    def drain(self):
        if self.closing:
            return
        for _ in range(100):
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "ocr":
                worker, epoch, text = value
                if self.worker is worker and not worker.stop_event.is_set() and worker.gate.accepts(epoch, time.monotonic()):
                    self.last_text.set(text[:200] if text else "대사 글자가 나타나기를 기다리는 중…")
            elif event == "stable":
                worker, epoch, text = value
                if self.worker is worker and not worker.stop_event.is_set():
                    worker.gate.dispatch(epoch, time.monotonic(), lambda: self.read(text, worker, epoch))
            elif event == "page_changed":
                worker, epoch, reason = value
                if self.worker is worker:
                    self.status.set(f"{reason} · 음성 중단 → 0.5초 후 재인식")
            elif event == "worker_status":
                worker, text = value
                if self.worker is worker and not worker.stop_event.is_set():
                    self.last_worker_status = text
                    self.status.set(text)
            elif event == "worker_done":
                if self.worker is value:
                    self.worker = None
                    self.auto_next_active = False
                    self.pending_advance = None
                    self.auto_check.configure(state="normal")
                    self.key_entry.configure(state="normal")
                    self.button.configure(text="감시 시작")
            elif event == "ocr_error":
                worker, text = value
                if self.worker is worker:
                    self.stop("OCR 오류: " + text)
                    self.root.deiconify()
                    messagebox.showerror("OCR 오류", text, parent=self.root)
            elif event == "speech_error":
                self.stop("음성 오류: " + value)
                self.root.deiconify()
                messagebox.showerror("음성 오류", value, parent=self.root)
            elif event == "speech":
                self.status.set(value)
            elif event == "voice":
                self.voice_label.set(f"{value} · 여성 · SSFM 3.1 · 속도 1.15배")
            elif event == "usage":
                self.usage.set(f"이번 실행 API 합성 접수: {value:,}자 · 실제 잔여량·과금은 계정에서 확인")
            elif event == "speech_finished":
                self.speech_finished(value)
            elif event == "hotkey":
                if value == 1:
                    if self.worker:
                        self.root.deiconify()
                    self.toggle()
                else:
                    self.pending_advance = None
                    self.speech.stop()
                    self.status.set("현재 음성 중단 · 다음 새 대사는 자동 낭독합니다.")
            elif event == "hotkeys":
                if len(value) != 2:
                    self.status.set("단축키가 다른 앱과 겹칩니다. 이 창의 시작/중지 버튼을 사용하세요.")
            elif event == "ocr_probe":
                self.checking_ocr = False
                if value["state"] == "ready":
                    self.ocr_ready = True
                    self.button.configure(text="감시 시작", state="normal")
                    self.status.set("한국어 OCR 준비 완료 · 음성 테스트 또는 감시 시작을 누르세요.")
                elif value["state"] == "missing":
                    self.begin_ocr_install()
                else:
                    self.button.configure(text="OCR 환경 다시 확인", state="normal")
                    self.status.set(value["message"])
                    messagebox.showerror("OCR 확인 실패", value["message"], parent=self.root)
            elif event == "ocr_install":
                self.installing_ocr = False
                if value.get("ok") and value.get("probe", {}).get("state") == "ready":
                    self.ocr_ready = True
                    self.button.configure(text="감시 시작", state="normal")
                    self.status.set("한국어 OCR 설치 완료 · 감시 시작을 누르세요.")
                else:
                    self.button.configure(text="OCR 설치/확인 다시 시도", state="normal")
                    reason = value.get("message", "OCR 설치를 완료하지 못했습니다.")
                    if value.get("ok"):
                        reason += "\nWindows 기능 설치는 끝났습니다. 이 프로그램을 다시 실행하세요."
                    if value.get("restart_needed"):
                        reason += "\nWindows에서 재시작이 필요하다고 안내했습니다. 작업을 저장하고 직접 재시작하세요."
                    self.status.set(reason)
                    messagebox.showwarning("OCR 설치 안내", reason, parent=self.root)
        self.root.after(80, self.drain)

    def close(self):
        self.closing = True
        if self.worker:
            self.worker.stop()
        self.hotkeys.close()
        self.speech.close()
        self.key.set("")
        self.root.destroy()


def self_test(report):
    """Packaged dependency test, no screenshots, API keys, audio, or network."""
    result = {"version": VERSION, "backend": "typecast", "ok": False}
    try:
        from ocr import WindowsOCR
        from PIL import Image
        import pygame
        import win32gui
        import win32ui
        engine = WindowsOCR()
        blank = asyncio.run(engine.recognize(Image.new("RGB", (200, 60), "white")))
        from typecast_speech import SpeechRequest, tts_payload
        request = tts_payload(SpeechRequest(0, "확인", "unused-test-key"), "tc_dependency_test")
        result.update(ok=True, korean_ocr=True, blank_result=blank,
                      model=MODEL, smart=request["prompt"]["emotion_type"],
                      auto_next_supported=True, auto_next_default=False,
                      emotion_supported=True, emotion_default=True, network_called=False,
                      audio_import=pygame.version.ver)
    except Exception as exc:
        result["error"] = str(exc)
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["ok"] else 1


def main():
    enable_dpi()
    if "--self-test-report" in sys.argv:
        index = sys.argv.index("--self-test-report")
        if index + 1 >= len(sys.argv):
            return 2
        return self_test(sys.argv[index + 1])
    import msvcrt
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lockfile = open(DATA_DIR / "instance.lock", "a+b")
    lockfile.seek(0)
    if not lockfile.read(1):
        lockfile.write(b"0")
        lockfile.flush()
    lockfile.seek(0)
    try:
        msvcrt.locking(lockfile.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("이미 실행 중", "대사 리더가 이미 실행 중입니다. 작업표시줄에서 확인하세요.")
        root.destroy()
        lockfile.close()
        return 0
    try:
        root = tk.Tk()
        ReaderApp(root)
        root.mainloop()
    finally:
        lockfile.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
