"""PyAutoGUI-based input injector.

Uses the installed pyautogui library for cross-platform mouse and keyboard control.
"""

from __future__ import annotations

import time
from typing import Optional

# Import only what's needed from stdlib/typing, not from the package
from dataclasses import dataclass


@dataclass
class Point:
    """2D point for mouse positioning."""
    x: int
    y: int


class InjectError(Exception):
    """Raised when input injection fails."""
    pass


# Import pyautogui at the module level
import pyautogui


class PyAutoGUIInjector:
    """Input injection using pyautogui library."""

    def __init__(self):
        # Fail-safe: move mouse to corner to abort
        pyautogui.FAILSAFE = True
        self._last_position = pyautogui.position()

    async def click(self, x: Optional[int] = None, y: Optional[int] = None,
                    button: str = "left", clicks: int = 1) -> dict:
        try:
            if x is not None and y is not None:
                pyautogui.click(x=x, y=y, button=button, clicks=clicks)
                self._last_position = pyautogui.position()
            else:
                pyautogui.click(button=button, clicks=clicks)
                self._last_position = pyautogui.position()
            return {"success": True, "message": "Click executed"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def type_text(self, text: str, interval: float = 0.01) -> dict:
        try:
            pyautogui.write(text, interval=interval)
            return {"success": True, "message": "Text typed", "typed": text}
        except Exception as e:
            return {"success": False, "message": str(e), "typed": text[:50] if text else ""}

    async def key_press(self, key: str) -> dict:
        try:
            pyautogui.press(key)
            return {"success": True, "message": f"Key '{key}' pressed"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def hotkey(self, *keys: str) -> dict:
        try:
            pyautogui.hotkey(*keys)
            key_str = "+".join(keys)
            return {"success": True, "message": f"Hotkey '{key_str}' pressed"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def move_mouse(self, x: int, y: int, duration: float = 0.1) -> bool:
        try:
            pyautogui.moveTo(x, y, duration=duration)
            self._last_position = pyautogui.position()
            return True
        except Exception:
            return False

    async def get_mouse_position(self) -> Point:
        try:
            x, y = pyautogui.position()
            self._last_position = Point(x=x, y=y)
            return self._last_position
        except Exception:
            return Point(x=0, y=0)