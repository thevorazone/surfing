"""
macOS native backend using CoreGraphics.

Works on both Apple Silicon and Intel Macs (macOS 10.15+).
Uses CGWindowListCreateImage for screen capture.
"""

from __future__ import annotations

import time
import array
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

# Conditional import for macOS-specific frameworks
# CoreGraphics functions are exposed through Quartz on macOS
try:
    import Quartz
    MACOS_AVAILABLE = True
except ImportError:
    Quartz = None
    MACOS_AVAILABLE = False

# Alias for easier access to CoreGraphics functions
CG = Quartz


class MacOSCapture(ScreenCapture):
    """Screen capture using macOS CoreGraphics."""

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
        """Get list of monitors using CoreGraphics."""
        monitors = []
        # Get online displays - first call to get count
        max_displays = 32
        result = CG.CGGetOnlineDisplayList(0, None, None)
        display_count = result[2]

        # Get the display IDs using array
        displays = array.array('I', [0] * max_displays)
        result = CG.CGGetOnlineDisplayList(max_displays, displays, None)
        actual_count = result[2]

        for i, display_id in enumerate(displays[:actual_count]):
            bounds = CG.CGDisplayBounds(display_id)
            monitors.append(MonitorInfo(
                index=i,
                x=int(bounds.origin.x),
                y=int(bounds.origin.y),
                width=int(bounds.size.width),
                height=int(bounds.size.height),
                is_primary=(display_id == CG.CGMainDisplayID()),
                name=f"Display {i}",
                scale_factor=1.0,  # Simplified for now
            ))
        return monitors

    async def capture(self, region: Optional[CaptureRegion] = None) -> Frame:
        """Capture a single frame using CGWindowListCreateImage."""
        if not self._running:
            await self.start()

        # Determine capture bounds
        if region:
            capture_rect = CG.CGRectMake(region.x, region.y, region.width, region.height)
        elif self._monitors and self._monitor_index < len(self._monitors):
            mon = self._monitors[self._monitor_index]
            capture_rect = CG.CGRectMake(mon.x, mon.y, mon.width, mon.height)
        else:
            # Capture main display
            main_display = CG.CGMainDisplayID()
            bounds = CG.CGDisplayBounds(main_display)
            capture_rect = bounds

        # Create image from screen
        # kCGWindowListOptionOnScreenOnly = 1
        # kCGNullWindowID = 0
        image_ref = Quartz.CGWindowListCreateImage(
            capture_rect,
            Quartz.kCGWindowListOptionOnScreenOnly,
            Quartz.kCGNullWindowID,
            Quartz.kCGWindowImageDefault
        )

        if not image_ref:
            raise RuntimeError("Failed to capture screen")

        # Convert to PIL Image
        width = int(Quartz.CGImageGetWidth(image_ref))
        height = int(Quartz.CGImageGetHeight(image_ref))
        bytes_per_row = Quartz.CGImageGetBytesPerRow(image_ref)
        data_provider = Quartz.CGImageGetDataProvider(image_ref)
        data = Quartz.CGDataProviderCopyData(data_provider)

        # Convert to bytes
        buffer = bytearray(data)
        image = Image.frombytes("RGBA", (width, height), bytes(buffer), "raw", "BGRA", 0, 1)
        image = image.convert("RGB")

        # Apply region crop if needed (already handled by capture_rect, but double-check)
        if region and (region.x != 0 or region.y != 0):
            # Already captured correct region
            pass

        return Frame(
            image=image,
            timestamp=time.time(),
            monitor_index=self._monitor_index,
            region=region or CaptureRegion(
                x=int(capture_rect.origin.x),
                y=int(capture_rect.origin.y),
                width=width,
                height=height,
                monitor_index=self._monitor_index,
            ),
            backend=CaptureBackend.NATIVE_MACOS,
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
        return CaptureBackend.NATIVE_MACOS


# Register the backend
from . import ScreenCaptureFactory
ScreenCaptureFactory.register(CaptureBackend.NATIVE_MACOS, MacOSCapture)