"""
MSS backend for cross-platform screenshots.

Uses mss library with PIL for image conversion.
Cross-platform: Windows, macOS, Linux (X11/Wayland).
"""

from __future__ import annotations

import time
from typing import Optional
from PIL import Image
import mss

# Import directly to avoid circular imports
from capture import (
    ScreenCapture,
    CaptureBackend,
    MonitorInfo,
    CaptureRegion,
    Frame,
)


class MSSCapture(ScreenCapture):
    """Screen capture using MSS library."""

    def __init__(self, monitor_index: int = 0):
        self._monitor_index = monitor_index
        self._sct = None
        self._running = False
        self._monitors: list[MonitorInfo] = []

    async def start(self) -> None:
        """Initialize MSS."""
        self._sct = mss.mss()
        self._monitors = self._get_monitors()
        self._running = True

    async def stop(self) -> None:
        """Clean up."""
        if self._sct:
            self._sct.close()
            self._sct = None
        self._running = False

    def _get_monitors(self) -> list[MonitorInfo]:
        """Get list of monitors from MSS."""
        if not self._sct:
            return []

        monitors = []
        # MSS monitors[0] is "all monitors combined", monitors[1:] are individual
        for i, mon in enumerate(self._sct.monitors[1:], 1):
            monitors.append(MonitorInfo(
                index=i - 1,
                x=mon["left"],
                y=mon["top"],
                width=mon["width"],
                height=mon["height"],
                is_primary=(i == 1),
                name=f"Monitor {i}",
            ))
        # If no monitors returned, add default
        if not monitors:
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

        if self._sct is None:
            raise RuntimeError("MSS not initialized")

        # Determine monitor to capture (MSS is 1-indexed; monitors[0] = all, [1] = primary)
        monitor_idx = self._monitor_index + 1
        if monitor_idx >= len(self._sct.monitors):
            monitor_idx = 1  # fallback to primary

        monitor = self._sct.monitors[monitor_idx]

        # Capture
        screenshot = self._sct.grab(monitor)

        # Convert to PIL Image
        image = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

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
            backend=CaptureBackend.MSS,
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
        return CaptureBackend.MSS


# Register the backend
from . import ScreenCaptureFactory
ScreenCaptureFactory.register(CaptureBackend.MSS, MSSCapture)