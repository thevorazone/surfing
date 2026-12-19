"""
Windows Graphics Capture (WGC) backend for high-performance screen capture.

Uses the modern Windows.Graphics.Capture API via windows-capture library.
This is the same API used by OpenSky for Windows.
Requires Windows 10 1903+ (build 18362+).
"""

from __future__ import annotations

import asyncio
import time
from typing import Optional
from PIL import Image
import numpy as np

# Import directly to avoid circular imports
from capture import (
    ScreenCapture,
    CaptureBackend,
    MonitorInfo,
    CaptureRegion,
    Frame,
)

# Conditional import for Windows-specific modules
try:
    from windows_capture import WindowsCapture, Frame as WGCFrame, InternalCaptureControl
    WGC_AVAILABLE = True
except ImportError:
    WindowsCapture = None
    WGCFrame = None
    InternalCaptureControl = None
    WGC_AVAILABLE = False


class WGCCapture(ScreenCapture):
    """Screen capture using Windows Graphics Capture API."""

    def __init__(
        self,
        monitor_index: int = 0,
        cursor_capture: bool = True,
        draw_border: bool = False,
        minimum_update_interval: int = 0,  # ms
    ):
        self._monitor_index = monitor_index
        self._cursor_capture = cursor_capture
        self._draw_border = draw_border
        self._minimum_update_interval = minimum_update_interval
        self._running = False
        self._monitors: list[MonitorInfo] = []
        self._capture: Optional[WindowsCapture] = None
        self._latest_frame: Optional[np.ndarray] = None
        self._frame_ready = asyncio.Event()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    async def start(self) -> None:
        """Initialize WGC capture."""
        if not WGC_AVAILABLE:
            raise RuntimeError(
                "windows-capture library not available. "
                "Install with: pip install windows-capture"
            )

        self._monitors = self._get_monitors()
        self._running = True
        self._loop = asyncio.get_running_loop()

        # Create WGC capture instance
        self._capture = WindowsCapture(
            cursor_capture=self._cursor_capture,
            draw_border=self._draw_border,
            monitor_index=self._monitor_index if self._monitor_index > 0 else None,
            minimum_update_interval=self._minimum_update_interval,
        )

        # Set up event handlers
        @self._capture.event
        def on_frame_arrived(frame: WGCFrame, capture_control: InternalCaptureControl):
            # Convert frame to numpy array (BGRA format)
            try:
                frame_data = frame.frame_buffer  # This should be a numpy array
                if frame_data is not None:
                    self._latest_frame = frame_data.copy()
                    if not self._frame_ready.is_set():
                        self._frame_ready.set()
            except Exception as e:
                print(f"WGC frame error: {e}")

        @self._capture.event
        def on_closed():
            self._running = False
            self._frame_ready.set()

        # Start capture in background thread
        self._capture.start()

    async def stop(self) -> None:
        """Clean up."""
        self._running = False
        if self._capture:
            try:
                self._capture.stop()
            except Exception:
                pass
            self._capture = None
        self._latest_frame = None
        self._frame_ready.clear()

    def _get_monitors(self) -> list[MonitorInfo]:
        """Get list of monitors using Windows API."""
        monitors = []
        try:
            import win32api
            import win32con
            import win32gui

            def monitor_enum_proc(hmonitor, hdc, lprect, lparam):
                rect = lprect.contents
                monitor_info = win32api.GetMonitorInfo(hmonitor)
                monitors.append({
                    "handle": hmonitor,
                    "rect": (rect.left, rect.top, rect.right, rect.bottom),
                    "is_primary": monitor_info["Flags"] == 1,
                    "device": monitor_info["Device"],
                })
                return True

            win32gui.EnumDisplayMonitors(None, None, monitor_enum_proc, 0)

            for i, mon in enumerate(monitors):
                left, top, right, bottom = mon["rect"]
                monitors[i] = MonitorInfo(
                    index=i,
                    x=left,
                    y=top,
                    width=right - left,
                    height=bottom - top,
                    is_primary=mon["is_primary"],
                    name=mon["device"],
                )
        except Exception:
            # Fallback
            monitors.append(MonitorInfo(
                index=0,
                x=0,
                y=0,
                width=1920,
                height=1080,
                is_primary=True,
                name="Default",
            ))

        return monitors

    async def capture(self, region: Optional[CaptureRegion] = None) -> Frame:
        """Capture a single frame."""
        if not self._running:
            await self.start()

        # Wait for a frame to be available
        await self._frame_ready.wait()
        self._frame_ready.clear()

        if self._latest_frame is None:
            raise RuntimeError("No frame captured yet")

        # Convert numpy array (BGRA) to PIL Image
        frame_array = self._latest_frame
        height, width = frame_array.shape[:2]

        # Convert BGRA to RGB
        if frame_array.shape[2] == 4:
            # BGRA to RGB
            rgb_array = frame_array[:, :, [2, 1, 0]]
        else:
            # BGR to RGB
            rgb_array = frame_array[:, :, ::-1]

        image = Image.fromarray(rgb_array, "RGB")

        # Apply region crop if specified
        if region:
            image = image.crop((
                region.x, region.y,
                region.x + region.width,
                region.y + region.height,
            ))

        return Frame(
            image=image,
            timestamp=time.time(),
            monitor_index=self._monitor_index,
            region=region or CaptureRegion(
                x=0, y=0,
                width=image.width,
                height=image.height,
                monitor_index=self._monitor_index,
            ),
            backend=CaptureBackend.WGC,
        )

    async def capture_continuous(
        self,
        region: Optional[CaptureRegion] = None,
        fps: float = 30.0,
        on_frame: Optional[callable] = None,
    ) -> None:
        """Continuously capture frames at specified FPS."""
        if not self._running:
            await self.start()

        interval = 1.0 / fps

        while self._running:
            start_time = time.time()
            frame = await self.capture(region)

            if on_frame:
                if asyncio.iscoroutinefunction(on_frame):
                    await on_frame(frame)
                else:
                    on_frame(frame)

            elapsed = time.time() - start_time
            sleep_time = max(0, interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    def get_monitors(self) -> list[MonitorInfo]:
        """Get list of available monitors."""
        return self._monitors

    def get_backend(self) -> CaptureBackend:
        """Get the backend type."""
        return CaptureBackend.WGC


# Register the backend
from . import ScreenCaptureFactory
ScreenCaptureFactory.register(CaptureBackend.WGC, WGCCapture)