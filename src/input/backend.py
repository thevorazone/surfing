"""
Input backend type definitions.

Cross-platform input injection backends.
"""

from __future__ import annotations
from enum import Enum


class InputBackend(Enum):
    """Available input injection backends."""
    AUTO = "auto"              # auto-detect best backend
    PYAUTOGUI = "pyautogui"
    NATIVE_MACOS = "native_macos"
    NATIVE_WINDOWS = "native_windows"