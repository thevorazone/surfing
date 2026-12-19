"""
Windows native backend using GDI/BitBlt.

Works on Windows 10/11 with standard Python (no special dependencies beyond pywin32).
"""

from __future__ import annotations

import time
from typing import Optional
from PIL import Image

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
    import win32gui
    import win32ui
    import win32con
    import win32api
    WINDOWS_AVAILABLE = True
except ImportError:
    win32gui = win32ui = win32con = win32api = None
    WINDOWS_AVAILABLE = False


class WindowsCapture(ScreenCapture):
    """Screen capture using Windows GDI."""

    def __init__(self, monitor_index: int = 0):
        self._monitor_index = monitor_index
        self._running = False
        self._monitors: list[MonitorInfo] = []

    async def start(self) -> None:
        """Initialize and get monitor info."""
        self._monitors = self._get_monitors()
        self._running = True

    async def stop(self) -> None:
        """Clean up."""
        self._running = False

    def _get_monitors(self) -> list[MonitorInfo]:
        """Get list of monitors using EnumDisplayMonitors."""
        monitors = []

        def monitor_enum_proc(hmonitor, hdc, lprect, lparam):
            rect = lprect.contents
            monitor_info = win32api.GetMonitorInfo(hmonitor)
            monitors.append({
                "handle": hmonitor,
                "rect": (rect.left, rect.top, rect.right, rect.bottom),
                "work_rect": monitor_info["Work"],
                "is_primary": monitor_info["Flags"] == 1,
                "device": monitor_info["Device"],
            })
            return True

        # Enumerate monitors
        win32gui.EnumDisplayMonitors(None, None, monitor_enum_proc, 0)

        result = []
        for i, mon in enumerate(monitors):
            left, top, right, bottom = mon["rect"]
            result.append(MonitorInfo(
                index=i,
                x=left,
                y=top,
                width=right - left,
                height=bottom - top,
                is_primary=mon["is_primary"],
                name=mon["device"],
            ))
        return result

    async def capture(self, region: Optional[CaptureRegion] = None) -> Frame:
        """Capture a single frame using BitBlt."""
        if not self._running:
            await self.start()

        # Get monitor to capture
        if region:
            left, top, width, height = region.x, region.y, region.width, region.height
            monitor_idx = region.monitor_index or 0
        elif self._monitors and self._monitor_index < len(self._monitors):
            mon = self._monitors[self._monitor_index]
            left, top, width, height = mon.x, mon.y, mon.width, mon.height
            monitor_idx = self._monitor_index
        else:
            # Virtual screen (all monitors)
            left = win32api.GetSystemMetrics(win32con.SM_XVIRTUALSCREEN)
            top = win32api.GetSystemMetrics(win32con.SM_YVIRTUALSCREEN)
            width = win32api.GetSystemMetrics(win32con.SM_CXVIRTUALSCREEN)
            height = win32api.GetSystemMetrics(win32con.SM_CYVIRTUALSCREEN)
            monitor_idx = 0

        # Create device contexts
        hwnd = win32gui.GetDesktopWindow()
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()

        try:
            # Create bitmap
            bitmap = win32ui.CreateBitmap()
            bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
            save_dc.SelectObject(bitmap)

            # Copy screen to bitmap
            save_dc.BitBlt(
                (0, 0),
                (width, height),
                mfc_dc,
                (left, top),
                win32con.SRCCOPY
            )

            # Convert to PIL Image
            bmp_info = bitmap.GetInfo()
            bmp_str = bitmap.GetBitmapBits(True)

            image = Image.frombuffer(
                "RGB",
                (bmp_info["bmWidth"], bmp_info["bmHeight"]),
                bmp_str,
                "raw",
                "BGRX",
                0,
                1
            )

            return Frame(
                image=image,
                timestamp=time.time(),
                monitor_index=monitor_idx,
                region=region or CaptureRegion(
                    x=left, y=top,
                    width=width, height=height,
                    monitor_index=monitor_idx,
                ),
                backend=CaptureBackend.NATIVE_WINDOWS,
            )
        finally:
            # Cleanup
            win32gui.DeleteObject(bitmap.GetHandle())
            save_dc.DeleteDC()
            mfc_dc.DeleteDC()
            win32gui.ReleaseDC(hwnd, hwnd_dc)

    async def capture_continuous(
        self,
        region: Optional[CaptureRegion] = None,
        fps: float = 30.0,
        on_frame: Optional[callable] = None,
    ) -> None:
        """Continuously capture frames at specified FPS."""
        if not self._running:
            await self.start()

        import asyncio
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
        return CaptureBackend.NATIVE_WINDOWS


# Register the backend
from . import ScreenCaptureFactory
ScreenCaptureFactory.register(CaptureBackend.NATIVE_WINDOWS, WindowsCapture)