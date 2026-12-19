"""
recap-capture backend for cross-platform screen capture.

recap-capture provides:
- Cross-platform headless screen AND audio capture
- Uses FFmpeg for encoding
- Supports: monitor/window capture, system audio (loopback), per-app audio (Windows WASAPI)
- Platform backends: GDI BitBlt (Windows), CoreGraphics (macOS), X11 XGetImage (Linux)
"""

from __future__ import annotations

import asyncio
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


class RecapCapture(ScreenCapture):
    """Screen capture using recap-capture library."""

    def __init__(
        self,
        monitor_index: int = 0,
        fps: float = 30.0,
        include_audio: bool = False,
    ):
        self._monitor_index = monitor_index
        self._fps = fps
        self._include_audio = include_audio
        self._capturer = None
        self._running = False
        self._monitors: list[MonitorInfo] = []

    async def start(self) -> None:
        """Initialize recap-capture."""
        try:
            import recap_capture
        except ImportError:
            raise RuntimeError("recap-capture not installed. Install with: pip install recap-capture")

        # Get available monitors
        self._monitors = self._get_monitors()

        # Create capturer for the selected monitor
        monitor = self._monitors[self._monitor_index] if self._monitors else None

        if monitor:
            self._capturer = recap_capture.Capturer(
                monitor_index=self._monitor_index,
                fps=self._fps,
            )
        else:
            # Default to primary monitor
            self._capturer = recap_capture.Capturer(fps=self._fps)

        await self._capturer.start()
        self._running = True

    async def stop(self) -> None:
        """Stop the capturer."""
        if self._capturer and self._running:
            await self._capturer.stop()
            self._running = False

    def _get_monitors(self) -> list[MonitorInfo]:
        """Get list of monitors from recap-capture."""
        try:
            import recap_capture
            monitors_data = recap_capture.get_monitors()
            return [
                MonitorInfo(
                    index=m["index"],
                    x=m["x"],
                    y=m["y"],
                    width=m["width"],
                    height=m["height"],
                    is_primary=m.get("is_primary", False),
                    name=m.get("name", f"Monitor {m['index']}"),
                    scale_factor=m.get("scale_factor", 1.0),
                )
                for m in monitors_data
            ]
        except Exception:
            # Fallback: single monitor
            return [
                MonitorInfo(
                    index=0,
                    x=0,
                    y=0,
                    width=1920,
                    height=1080,
                    is_primary=True,
                    name="Default",
                )
            ]

    async def capture(self, region: Optional[CaptureRegion] = None) -> Frame:
        """Capture a single frame."""
        if not self._running:
            await self.start()

        if self._capturer is None:
            raise RuntimeError("Capturer not initialized")

        # Capture frame
        frame_data = await self._capturer.capture()

        # Convert to PIL Image
        if hasattr(frame_data, "to_pil"):
            image = frame_data.to_pil()
        elif isinstance(frame_data, Image.Image):
            image = frame_data
        else:
            # Assume it's bytes or numpy array
            import numpy as np
            if isinstance(frame_data, bytes):
                import io
                image = Image.open(io.BytesIO(frame_data))
            elif isinstance(frame_data, np.ndarray):
                image = Image.fromarray(frame_data)
            else:
                raise ValueError(f"Unknown frame data type: {type(frame_data)}")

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
            backend=CaptureBackend.RECAP,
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

            # Sleep to maintain FPS
            elapsed = time.time() - start_time
            sleep_time = max(0, interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    def get_monitors(self) -> list[MonitorInfo]:
        """Get list of available monitors."""
        return self._monitors

    def get_backend(self) -> CaptureBackend:
        """Get the backend type."""
        return CaptureBackend.RECAP


# Register the backend
from . import ScreenCaptureFactory
ScreenCaptureFactory.register(CaptureBackend.RECAP, RecapCapture)