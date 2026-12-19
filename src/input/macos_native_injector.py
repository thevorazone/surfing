"""macOS native input injector using CGEvent API.

Provides mouse and keyboard control on macOS using native Carbon/CoreGraphics APIs.
Requires ApplicationServices framework.
"""

from __future__ import annotations

from typing import Optional

# Import only standard types, avoid circular import from package
from dataclasses import dataclass


@dataclass
class Point:
    """2D point for mouse positioning."""
    x: int
    y: int


class InjectError(Exception):
    """Raised when input injection fails."""
    pass


# Try to import from Quartz (ApplicationServices is deprecated)
try:
    from Quartz.CoreGraphics import (
        CGEventCreate,
        CGEventCreateKeyboardEvent,
        CGEventCreateMouseEvent,
        CGEventGetLocation,
        CGEventPost,
        kCGHIDEventTap,
        kCGEventLeftMouseDown,
        kCGEventLeftMouseUp,
        kCGEventRightMouseDown,
        kCGEventRightMouseUp,
        kCGEventMouseMoved,
    )
    _MACOS_AVAILABLE = True
except ImportError:
    _MACOS_AVAILABLE = False


# Standard macOS virtual key codes (US keyboard layout)
# Source: Apple's HIToolbox Events.h
_KEYCODE_MAP = {
    # Letters (lowercase -> keycode, needs_shift)
    "a": (0x00, False), "b": (0x0B, False), "c": (0x08, False), "d": (0x02, False),
    "e": (0x0E, False), "f": (0x03, False), "g": (0x05, False), "h": (0x04, False),
    "i": (0x22, False), "j": (0x26, False), "k": (0x28, False), "l": (0x25, False),
    "m": (0x2E, False), "n": (0x2D, False), "o": (0x1F, False), "p": (0x23, False),
    "q": (0x0C, False), "r": (0x0F, False), "s": (0x01, False), "t": (0x11, False),
    "u": (0x20, False), "v": (0x09, False), "w": (0x0D, False), "x": (0x07, False),
    "y": (0x10, False), "z": (0x06, False),
    # Uppercase letters
    "A": (0x00, True), "B": (0x0B, True), "C": (0x08, True), "D": (0x02, True),
    "E": (0x0E, True), "F": (0x03, True), "G": (0x05, True), "H": (0x04, True),
    "I": (0x22, True), "J": (0x26, True), "K": (0x28, True), "L": (0x25, True),
    "M": (0x2E, True), "N": (0x2D, True), "O": (0x1F, True), "P": (0x23, True),
    "Q": (0x0C, True), "R": (0x0F, True), "S": (0x01, True), "T": (0x11, True),
    "U": (0x20, True), "V": (0x09, True), "W": (0x0D, True), "X": (0x07, True),
    "Y": (0x10, True), "Z": (0x06, True),
    # Numbers
    "0": (0x1C, False), "1": (0x12, False), "2": (0x13, False), "3": (0x14, False),
    "4": (0x15, False), "5": (0x17, False), "6": (0x16, False), "7": (0x1A, False),
    "8": (0x1B, False), "9": (0x19, False),
    # Symbols (keycode, needs_shift)
    " ": (0x31, False),  # Space
    "-": (0x1B, False), "=": (0x18, False),
    "[": (0x21, False), "]": (0x1D, False),
    "\\": (0x2A, False), ";": (0x29, False), "'": (0x27, False),
    "`": (0x32, False), ",": (0x2B, False), ".": (0x2F, False), "/": (0x2C, False),
    "~": (0x32, True), "!": (0x12, True), "@": (0x13, True), "#": (0x14, True),
    "$": (0x15, True), "%": (0x17, True), "^": (0x16, True), "&": (0x1A, True),
    "*": (0x1B, True), "(": (0x19, True), ")": (0x1C, True),
    "_": (0x1B, True), "+": (0x18, True),
    "{": (0x21, True), "}": (0x1D, True), "|": (0x2A, True), ":": (0x29, True),
    "\"": (0x27, True), "<": (0x2B, True), ">": (0x2F, True), "?": (0x2C, True),
}

# Special key names -> keycode
_SPECIAL_KEY_MAP = {
    "return": 0x24, "enter": 0x24,
    "escape": 0x35, "esc": 0x35,
    "backspace": 0x33, "delete": 0x33,
    "tab": 0x30, "space": 0x31,
    "up": 0x7E, "down": 0x7D, "left": 0x7B, "right": 0x7C,
    "home": 0x73, "end": 0x77,
    "pageup": 0x74, "pagedown": 0x79,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76,
    "f5": 0x60, "f6": 0x61, "f7": 0x62, "f8": 0x64,
    "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F,
}

# Modifier key names -> (keycode, event_tap_bit)
_MODIFIER_KEY_MAP = {
    "command": (0x37, 1 << 0),
    "control": (0x3B, 1 << 1),
    "option": (0x3A, 1 << 2),
    "shift": (0x38, 1 << 3),
}


class MacOSNativeInjector:
    """Input injection using macOS native CGEvent API."""

    def __init__(self):
        if not _MACOS_AVAILABLE:
            raise InjectError("macOS native input not available - ApplicationServices not importable")
        self._last_x = 0
        self._last_y = 0

    async def click(self, x: Optional[int] = None, y: Optional[int] = None,
                    button: str = "left", clicks: int = 1) -> dict:
        try:
            if x is not None and y is not None:
                self._last_x, self._last_y = x, y
                pos = (x, y)
            else:
                pos = (self._last_x, self._last_y)

            for _ in range(clicks):
                if button == "right":
                    down_flag = kCGEventRightMouseDown
                    up_flag = kCGEventRightMouseUp
                else:
                    down_flag = kCGEventLeftMouseDown
                    up_flag = kCGEventLeftMouseUp

                down_event = CGEventCreateMouseEvent(None, down_flag, pos, 0)
                up_event = CGEventCreateMouseEvent(None, up_flag, pos, 0)
                CGEventPost(kCGHIDEventTap, down_event)
                CGEventPost(kCGHIDEventTap, up_event)
            return {"success": True, "message": "Click executed via CGEvent"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def type_text(self, text: str, interval: float = 0.01) -> dict:
        try:
            for char in text:
                if char in _KEYCODE_MAP:
                    keycode, needs_shift = _KEYCODE_MAP[char]
                else:
                    # Unknown character — skip
                    continue

                # Press shift if needed
                if needs_shift:
                    shift_event_down = CGEventCreateKeyboardEvent(None, 0x38, True)
                    CGEventPost(kCGHIDEventTap, shift_event_down)

                key_down = CGEventCreateKeyboardEvent(None, keycode, True)
                CGEventPost(kCGHIDEventTap, key_down)

                key_up = CGEventCreateKeyboardEvent(None, keycode, False)
                CGEventPost(kCGHIDEventTap, key_up)

                # Release shift if needed
                if needs_shift:
                    shift_event_up = CGEventCreateKeyboardEvent(None, 0x38, False)
                    CGEventPost(kCGHIDEventTap, shift_event_up)

            return {"success": True, "message": "Text typed via CGEvent", "typed": text}
        except Exception as e:
            return {"success": False, "message": str(e), "typed": text[:50] if text else ""}

    async def key_press(self, key: str) -> dict:
        try:
            key_lower = key.lower()

            # Check special key map
            if key_lower in _SPECIAL_KEY_MAP:
                keycode = _SPECIAL_KEY_MAP[key_lower]
                down_event = CGEventCreateKeyboardEvent(None, keycode, True)
                up_event = CGEventCreateKeyboardEvent(None, keycode, False)
                CGEventPost(kCGHIDEventTap, down_event)
                CGEventPost(kCGHIDEventTap, up_event)
                return {"success": True, "message": f"Key '{key}' pressed via CGEvent"}

            # Check single character
            if len(key) == 1 and key in _KEYCODE_MAP:
                keycode, needs_shift = _KEYCODE_MAP[key]
                if needs_shift:
                    shift_down = CGEventCreateKeyboardEvent(None, 0x38, True)
                    CGEventPost(kCGHIDEventTap, shift_down)
                down_event = CGEventCreateKeyboardEvent(None, keycode, True)
                up_event = CGEventCreateKeyboardEvent(None, keycode, False)
                CGEventPost(kCGHIDEventTap, down_event)
                CGEventPost(kCGHIDEventTap, up_event)
                if needs_shift:
                    shift_up = CGEventCreateKeyboardEvent(None, 0x38, False)
                    CGEventPost(kCGHIDEventTap, shift_up)
                return {"success": True, "message": f"Key '{key}' pressed via CGEvent"}

            return {"success": False, "message": f"Unknown key: {key}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def hotkey(self, *keys: str) -> dict:
        try:
            modifier_keycodes = []
            actual_keys = []
            modifier_mask = 0

            for key in keys:
                k = key.lower()
                if k in _MODIFIER_KEY_MAP:
                    keycode, bit = _MODIFIER_KEY_MAP[k]
                    modifier_keycodes.append(keycode)
                    modifier_mask |= bit
                else:
                    actual_keys.append(k)

            # Press modifiers down
            for keycode in modifier_keycodes:
                down_event = CGEventCreateKeyboardEvent(None, keycode, True)
                CGEventPost(kCGHIDEventTap, down_event)

            # Press actual keys
            for key in actual_keys:
                if len(key) == 1 and key in _KEYCODE_MAP:
                    keycode, needs_shift = _KEYCODE_MAP[key]
                    down_event = CGEventCreateKeyboardEvent(None, keycode, True)
                    CGEventPost(kCGHIDEventTap, down_event)
                    up_event = CGEventCreateKeyboardEvent(None, keycode, False)
                    CGEventPost(kCGHIDEventTap, up_event)
                elif key.lower() in _SPECIAL_KEY_MAP:
                    keycode = _SPECIAL_KEY_MAP[key.lower()]
                    down_event = CGEventCreateKeyboardEvent(None, keycode, True)
                    CGEventPost(kCGHIDEventTap, down_event)
                    up_event = CGEventCreateKeyboardEvent(None, keycode, False)
                    CGEventPost(kCGHIDEventTap, up_event)

            # Release modifiers (reverse order)
            for keycode in reversed(modifier_keycodes):
                up_event = CGEventCreateKeyboardEvent(None, keycode, False)
                CGEventPost(kCGHIDEventTap, up_event)

            key_str = "+".join(keys)
            return {"success": True, "message": f"Hotkey '{key_str}' executed via CGEvent"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def move_mouse(self, x: int, y: int, duration: float = 0.1) -> bool:
        try:
            self._last_x, self._last_y = x, y
            move_event = CGEventCreateMouseEvent(None, kCGEventMouseMoved, (x, y), 0)
            CGEventPost(kCGHIDEventTap, move_event)
            return True
        except Exception:
            return False

    async def get_mouse_position(self) -> Point:
        try:
            # Create a null event to query the current cursor location
            event = CGEventCreate(None)
            loc = CGEventGetLocation(event)
            self._last_x = int(loc.x)
            self._last_y = int(loc.y)
            return Point(x=self._last_x, y=self._last_y)
        except Exception:
            return Point(x=self._last_x, y=self._last_y)