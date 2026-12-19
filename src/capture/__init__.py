"""
Cross-platform screen capture abstraction layer.

Available backends (auto-detected):
- mss: Fast, cross-platform screenshots (installed by default)
- macOS native: CoreGraphics (macOS only)
- Windows native: GDI/BitBlt (Windows only)
- recap: recap-capture with FFmpeg (high perf, audio)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from PIL import Image


class CaptureBackend(Enum):
    """Available screen capture backends."""
    AUTO = "auto"              # auto-detect best backend
    MSS = "mss"              # mss library (default, cross-platform)
    NATIVE_MACOS = "native_macos"  # CoreGraphics macOS-only
    NATIVE_WINDOWS = "native_windows"  # GDI/BitBlt Windows-only
    WGC = "wgc"                # Windows Graphics Capture (modern API, like OpenSky)
    RECAP = "recap"              # recap-capture with FFmpeg (high perf, audio)


@dataclass(frozen=True)
class MonitorInfo:
    """Information about a display monitor."""
    index: int
    x: int
    y: int
    width: int
    height: int
    is_primary: bool = False
    name: str = ""
    scale_factor: float = 1.0


@dataclass(frozen=True)
class CaptureRegion:
    """Region to capture."""
    x: int
    y: int
    width: int
    height: int
    monitor_index: Optional[int] = None


@dataclass(frozen=True)
class Frame:
    """Captured frame with metadata."""
    image: Image.Image
    timestamp: float  # Unix timestamp
    monitor_index: int
    region: CaptureRegion
    backend: CaptureBackend


class ScreenCapture(ABC):
    """Abstract base class for screen capture backends."""

    @abstractmethod
    async def start(self) -> None:
        """Initialize the capture backend."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Clean up resources."""
        ...

    @abstractmethod
    async def capture(self, region: Optional[CaptureRegion] = None) -> Frame:
        """Capture a single frame."""
        ...

    @abstractmethod
    async def capture_continuous(
        self,
        region: Optional[CaptureRegion] = None,
        fps: float = 30.0,
        on_frame: Optional[callable] = None,
    ) -> None:
        """Continuously capture frames at specified FPS."""
        ...

    @abstractmethod
    def get_monitors(self) -> list[MonitorInfo]:
        """Get list of available monitors."""
        ...

    @abstractmethod
    def get_backend(self) -> CaptureBackend:
        """Get the backend type."""
        ...

    async def get_screen_description(self) -> str:
        """Get a text description of the current screen.

        Default implementation captures a frame and returns basic info.
        Subclasses can override with OCR or LLM-based descriptions.
        """
        frame = await self.capture()
        return f"Screen capture: {frame.image.width}x{frame.image.height} pixels, backend: {frame.backend.value}"


class ScreenCaptureFactory:
    """Factory for creating screen capture instances."""

    _backends: dict[CaptureBackend, type[ScreenCapture]] = {}

    @classmethod
    def register(cls, backend: CaptureBackend, capture_class: type[ScreenCapture]) -> None:
        """Register a capture backend implementation."""
        cls._backends[backend] = capture_class

    @classmethod
    def create(
        cls,
        backend: Optional[CaptureBackend] = None,
        **kwargs,
    ) -> ScreenCapture:
        """Create a screen capture instance with auto-detection."""
        if backend is None or backend == CaptureBackend.AUTO:
            backend = cls._detect_best_backend()

        if backend not in cls._backends:
            raise ValueError(f"Backend {backend} not available. Available: {list(cls._backends.keys())}")

        return cls._backends[backend](**kwargs)

    @classmethod
    def _detect_best_backend(cls) -> CaptureBackend:
        """Auto-detect the best available backend for the current platform."""
        import sys

        # Try mss first (always available on this platform)
        try:
            import mss  # noqa: F401
            return CaptureBackend.MSS
        except ImportError:
            pass

        # Platform-specific fallbacks
        if sys.platform == "darwin":
            return CaptureBackend.NATIVE_MACOS
        elif sys.platform == "win32":
            return CaptureBackend.NATIVE_WINDOWS
        else:
            return CaptureBackend.MSS

    @classmethod
    def available_backends(cls) -> list[CaptureBackend]:
        """Get list of available/registered backends."""
        return list(cls._backends.keys())


def ensure_backends_loaded() -> None:
    """Import all backend modules to trigger registration."""
    from . import mss_backend  # noqa: F401
    from . import macos_backend  # noqa: F401
    from . import windows_backend  # noqa: F401
    from . import wgc_backend  # noqa: F401
    from . import recap_backend  # noqa: F401