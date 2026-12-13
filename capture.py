"""Window capture, input observation, and explicitly opted-in foreground Space."""
from __future__ import annotations

import ctypes
import threading
import time

import win32api
import win32con
import win32gui
import win32ui
from PIL import Image


GAME_TITLE = "Blue Archive"


def send_game_space(hwnd) -> bool:
    """Never focus a window or type into a different app. One press per call."""
    if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        return False
    if win32gui.GetWindowText(hwnd) not in (GAME_TITLE, "블루 아카이브"):
        return False
    foreground = win32gui.GetForegroundWindow()
    if foreground != hwnd and not win32gui.IsChild(hwnd, foreground):
        return False
    # Don't combine the generated key with a real click, Space, or modifier.
    if any(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000
           for key in (0x01, 0x0D, 0x10, 0x11, 0x12, 0x20, 0x5B, 0x5C)):
        return False
    try:
        win32api.keybd_event(win32con.VK_SPACE, 0x39, 0, 0)
        time.sleep(.04)
    finally:
        win32api.keybd_event(win32con.VK_SPACE, 0x39, win32con.KEYEVENTF_KEYUP, 0)
    return True


def find_game() -> int:
    hwnd = win32gui.FindWindow(None, GAME_TITLE)
    if not hwnd:
        hwnd = win32gui.FindWindow(None, "블루 아카이브")
    if not hwnd:
        raise RuntimeError("‘Blue Archive’ 게임 창을 찾지 못했습니다. 게임을 먼저 실행하세요.")
    return hwnd


def client_geometry(hwnd):
    if not win32gui.IsWindow(hwnd):
        raise RuntimeError("게임 창이 닫혔습니다.")
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    _, _, width, height = win32gui.GetClientRect(hwnd)
    return left, top, width, height


def grab_game(hwnd=None) -> Image.Image:
    hwnd = hwnd or find_game()
    if win32gui.IsIconic(hwnd):
        raise RuntimeError("게임이 최소화되어 있습니다. 게임 창을 복원하세요.")
    if ctypes.windll.user32.IsHungAppWindow(hwnd):
        raise RuntimeError("게임 창이 응답하지 않습니다.")
    _, _, width, height = client_geometry(hwnd)
    if width < 100 or height < 100 or width * height > 40_000_000:
        raise RuntimeError("게임 창 크기가 올바르지 않습니다.")
    dc = win32gui.GetWindowDC(hwnd)
    source = win32ui.CreateDCFromHandle(dc)
    target = source.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    previous_object = None
    try:
        bitmap.CreateCompatibleBitmap(source, width, height)
        previous_object = target.SelectObject(bitmap)
        # PW_CLIENTONLY | PW_RENDERFULLCONTENT: no title bar and no desktop occlusion.
        success = ctypes.windll.user32.PrintWindow(hwnd, target.GetSafeHdc(), 3)
        if not success:
            raise RuntimeError("게임 창 캡처 실패. 창 모드/테두리 없는 창으로 전환하세요.")
        return Image.frombuffer("RGB", (width, height), bitmap.GetBitmapBits(True),
                                "raw", "BGRX", 0, 1).copy()
    finally:
        if previous_object is not None:
            target.SelectObject(previous_object)
        if bitmap.GetHandle():
            win32gui.DeleteObject(bitmap.GetHandle())
        target.DeleteDC()
        source.DeleteDC()
        win32gui.ReleaseDC(hwnd, dc)


class AdvanceInput:
    """Observe real user key/button edges, without hooks, interception or injection."""
    def __init__(self, hwnd, callback):
        self.hwnd = hwnd
        self.callback = callback
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="game-input-observer")

    def start(self):
        self.thread.start()

    def close(self):
        self.closed.set()
        if self.thread.is_alive():
            self.thread.join(timeout=0.4)

    def run(self):
        user32 = ctypes.windll.user32
        keys = (0x20, 0x0D, 0x01)  # Space, Enter, left mouse button
        previous = {key: bool(user32.GetAsyncKeyState(key) & 0x8000) for key in keys}
        while not self.closed.wait(0.015):
            states = {key: bool(user32.GetAsyncKeyState(key) & 0x8000) for key in keys}
            foreground = win32gui.GetForegroundWindow()
            is_game = foreground == self.hwnd or bool(win32gui.IsChild(self.hwnd, foreground))
            if is_game and not win32gui.IsIconic(self.hwnd):
                for key in keys:
                    if states[key] and not previous[key]:
                        if key == 0x01:
                            try:
                                x, y = win32gui.GetCursorPos()
                                left, top, width, height = client_geometry(self.hwnd)
                                if not (left <= x < left + width and top <= y < top + height):
                                    continue
                            except Exception:
                                continue
                        self.callback("게임 클릭/넘김 키")
                        break
            previous = states
