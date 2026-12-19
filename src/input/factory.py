"""Input injector factory with auto-detection.

Creates InputInjector instances using the best available backend.
Follows the same pattern as ScreenCaptureFactory in the capture layer.
"""

from __future__ import annotations

import sys
from typing import Optional

from .backend import InputBackend


class InputInjectorFactory:
    """Factory for creating input injectors with auto-detection."""

    _injectors: dict[InputBackend, type] = {}
    _initialized: bool = False

    @classmethod
    def _ensure_initialized(cls):
        """Lazily import and register injector implementations."""
        if cls._initialized:
            return
        from .pyautogui_injector import PyAutoGUIInjector
        from .macos_native_injector import MacOSNativeInjector
        from .windows_native_injector import WindowsNativeInjector

        cls._injectors[InputBackend.PYAUTOGUI] = PyAutoGUIInjector
        cls._injectors[InputBackend.NATIVE_MACOS] = MacOSNativeInjector
        cls._injectors[InputBackend.NATIVE_WINDOWS] = WindowsNativeInjector
        cls._initialized = True

    @classmethod
    def create(cls, backend: InputBackend = InputBackend.PYAUTOGUI) -> "InputInjector":
        """Create an injector for the given backend."""
        cls._ensure_initialized()
        injector_cls = cls._injectors.get(backend)
        if injector_cls is None:
            raise ImportError(f"Unknown input backend: {backend}")
        return injector_cls()

    @classmethod
    def auto_detect(cls, preferred: Optional[InputBackend] = None) -> "InputInjector":
        """Auto-detect the best available input backend.

        Args:
            preferred: Optional preferred backend to try first.
        """
        # If preferred backend is specified, try it first
        if preferred is not None and preferred != InputBackend.AUTO:
            try:
                return cls.create(preferred)
            except Exception:
                pass

        # Try pyautogui first (always available if we're importing this module)
        try:
            from .pyautogui_injector import PyAutoGUIInjector
            return PyAutoGUIInjector()
        except Exception:
            pass

        # Try platform-specific natives
        if sys.platform == "darwin":
            try:
                from .macos_native_injector import MacOSNativeInjector
                return MacOSNativeInjector()
            except ImportError:
                pass
        elif sys.platform == "win32":
            try:
                from .windows_native_injector import WindowsNativeInjector
                return WindowsNativeInjector()
            except ImportError:
                pass

        # Fallback to pyautogui
        from .pyautogui_injector import PyAutoGUIInjector
        return PyAutoGUIInjector()

    @classmethod
    def list_backends(cls) -> list[InputBackend]:
        """List available backends."""
        available = []
        for backend in [InputBackend.PYAUTOGUI, InputBackend.NATIVE_MACOS, InputBackend.NATIVE_WINDOWS]:
            try:
                injector = cls.create(backend)
                import asyncio
                try:
                    asyncio.run(injector.get_mouse_position())
                    available.append(backend)
                except Exception:
                    pass
            except Exception:
                pass
        return available