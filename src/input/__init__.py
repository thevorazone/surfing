"""Cross-platform input injection module.

Provides mouse and keyboard control on Windows, macOS, and Linux.
Uses pyautogui as the primary implementation (already installed).
Falls back to native APIs for more reliable input where needed.
"""

from __future__ import annotations

from .backend import InputBackend
from .factory import InputInjectorFactory

# Re-export implementations - import directly from module files
from .pyautogui_injector import PyAutoGUIInjector  # noqa: F401
from .macos_native_injector import MacOSNativeInjector  # noqa: F401
from .windows_native_injector import WindowsNativeInjector  # noqa: F401

__all__ = [
    "InputBackend",
    "InputInjectorFactory",
    "PyAutoGUIInjector",
    "MacOSNativeInjector",
    "WindowsNativeInjector",
]