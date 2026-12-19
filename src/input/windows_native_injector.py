"""Windows native input injector using Win32 API.

Provides mouse and keyboard control on Windows using native Win32 APIs.
Requires pywin32 (pip install pywin32).
"""

from __future__ import annotations

import ctypes
from typing import Optional

from dataclasses import dataclass


@dataclass
class Point:
    """2D point for mouse positioning."""
    x: int
    y: int


class InjectError(Exception):
    """Raised when input injection fails."""
    pass


# Try to import pywin32
try:
    import win32api
    import win32con
    import win32gui
    _WINDOWS_AVAILABLE = True
except ImportError:
    _WINDOWS_AVAILABLE = False
    win32api = None  # type: ignore
    win32con = None  # type: ignore
    win32gui = None  # type: ignore


class WindowsNativeInjector:
    """Input injection using Windows native Win32 API."""

    # Virtual key codes for modifier keys
    VK_LCONTROL = 0xA2
    VK_RCONTROL = 0xA3
    VK_LSHIFT = 0xA0
    VK_RSHIFT = 0xA1
    VK_LMENU = 0xA4  # Left Alt
    VK_RMENU = 0xA5  # Right Alt
    VK_LWIN = 0x5B   # Left Windows
    VK_RWIN = 0x5C   # Right Windows

    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    # Special key name -> virtual key code
    _SPECIAL_KEY_MAP = {
        "return": 0x0D,
        "enter": 0x0D,
        "escape": 0x1B,
        "esc": 0x1B,
        "backspace": 0x08,
        "tab": 0x09,
        "space": 0x20,
        "up": 0x26,
        "down": 0x28,
        "left": 0x25,
        "right": 0x27,
        "home": 0x24,
        "end": 0x23,
        "pageup": 0x21,
        "pagedown": 0x22,
        "delete": 0x2E,
        "insert": 0x2D,
        "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
        "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
        "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    }

    # Modifier key name -> virtual key code
    _MODIFIER_KEY_MAP = {
        "control": VK_LCONTROL,
        "shift": VK_LSHIFT,
        "alt": VK_LMENU,
        "cmd": VK_LWIN,
        "win": VK_LWIN,
        "windows": VK_LWIN,
    }

    def __init__(self):
        if not _WINDOWS_AVAILABLE:
            raise InjectError("Windows native input not available - pywin32 not importable")
        self._last_x = 0
        self._last_y = 0

    async def click(self, x: Optional[int] = None, y: Optional[int] = None,
                    button: str = "left", clicks: int = 1) -> dict:
        try:
            if x is not None and y is not None:
                self._last_x, self._last_y = x, y
                click_x, click_y = x, y
            else:
                click_x, click_y = self._last_x, self._last_y

            for _ in range(clicks):
                if button == "right":
                    flags = win32con.MOUSEEVENTF_RIGHTDOWN | win32con.MOUSEEVENTF_RIGHTUP
                else:
                    flags = win32con.MOUSEEVENTF_LEFTDOWN | win32con.MOUSEEVENTF_LEFTUP

                win32api.mouse_event(flags, click_x, click_y, 0, 0)
            return {"success": True, "message": "Click executed via Win32 API"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def type_text(self, text: str, interval: float = 0.01) -> dict:
        try:
            for char in text:
                # Use KEYEVENTF_UNICODE for proper Unicode character support
                char_code = ord(char)
                win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE, 0)  # key down
                win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP, 0)  # key up
            return {"success": True, "message": "Text typed via Win32 API", "typed": text}
        except Exception as e:
            return {"success": False, "message": str(e), "typed": text[:50] if text else ""}

    async def key_press(self, key: str) -> dict:
        try:
            key_lower = key.lower()

            # Check special key map
            if key_lower in self._SPECIAL_KEY_MAP:
                vk = self._SPECIAL_KEY_MAP[key_lower]
                win32api.keybd_event(vk, 0, 0, 0)  # key down
                win32api.keybd_event(vk, 0, self.KEYEVENTF_KEYUP, 0)  # key up
                return {"success": True, "message": f"Key '{key}' pressed via Win32 API"}

            # Single character key
            if len(key) == 1 and key.isprintable():
                char_code = ord(key)
                win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE, 0)  # key down
                win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP, 0)  # key up
                return {"success": True, "message": f"Key '{key}' pressed via Win32 API"}

            return {"success": False, "message": f"Unknown key: {key}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def hotkey(self, *keys: str) -> dict:
        try:
            modifier_vks = []
            actual_keys = []

            for key in keys:
                k = key.lower()
                if k in self._MODIFIER_KEY_MAP:
                    modifier_vks.append(self._MODIFIER_KEY_MAP[k])
                else:
                    actual_keys.append(key)

            # Press modifiers down
            for vk in modifier_vks:
                win32api.keybd_event(vk, 0, 0, 0)

            # Press and release actual keys
            for key in actual_keys:
                key_lower = key.lower()
                if key_lower in self._SPECIAL_KEY_MAP:
                    vk = self._SPECIAL_KEY_MAP[key_lower]
                    win32api.keybd_event(vk, 0, 0, 0)
                    win32api.keybd_event(vk, 0, self.KEYEVENTF_KEYUP, 0)
                elif len(key) == 1 and key.isprintable():
                    char_code = ord(key)
                    win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE, 0)
                    win32api.keybd_event(0, char_code, self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP, 0)

            # Release modifiers in reverse order
            for vk in reversed(modifier_vks):
                win32api.keybd_event(vk, 0, self.KEYEVENTF_KEYUP, 0)

            key_str = "+".join(keys)
            return {"success": True, "message": f"Hotkey '{key_str}' executed via Win32 API"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def move_mouse(self, x: int, y: int, duration: float = 0.1) -> bool:
        try:
            width = win32api.GetSystemMetrics(0)  # SM_CXSCREEN
            height = win32api.GetSystemMetrics(1)  # SM_CYSCREEN
            abs_x = int(x * 65535 / width)
            abs_y = int(y * 65535 / height)
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE | win32con.MOUSEEVENTF_ABSOLUTE,
                                abs_x, abs_y, 0, 0)
            self._last_x, self._last_y = x, y
            return True
        except Exception:
            return False

    async def get_mouse_position(self) -> Point:
        try:
            pt = win32gui.GetCursorPos()
            self._last_x, self._last_y = pt.x, pt.y
            return Point(x=pt.x, y=pt.y)
        except Exception:
            return Point(x=self._last_x, y=self._last_y)