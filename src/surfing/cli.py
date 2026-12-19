"""CLI entry point for SURFING."""

import asyncio
import base64
import json
import os
import sys
from typing import Optional, Set

import click
from loguru import logger
from rich.console import Console
from rich.table import Table

from capture import ScreenCaptureFactory, CaptureBackend, ensure_backends_loaded, Frame
from input import InputInjectorFactory, InputBackend
from brain import (
    BrainOrchestrator,
    OrchestratorConfig,
    SafetyLevel,
    PlannerConfig,
    DeciderConfig,
    SafetyConfig,
    OrchestratorState,
)

# Ensure backends are loaded
ensure_backends_loaded()

console = Console()


class StreamingServer:
    """WebSocket server for streaming screen capture to web clients."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8765, fps: float = 30.0):
        self.host = host
        self.port = port
        self.fps = fps
        self.capture = None
        self.clients: Set = set()
        self._running = False
        self._server = None

    async def start(self, capture_backend: CaptureBackend = CaptureBackend.AUTO, monitor: int = 0):
        """Start the capture and WebSocket server."""
        import websockets

        # Ensure backends are loaded before creating capture
        ensure_backends_loaded()
        self.capture = ScreenCaptureFactory.create(backend=capture_backend)
        await self.capture.start()

        async def handler(websocket):
            self.clients.add(websocket)
            console.print(f"[green]Client connected[/green] - Total: {len(self.clients)}")
            try:
                async for message in websocket:
                    # Handle incoming messages (e.g., input events from client)
                    await self._handle_client_message(message)
            except websockets.exceptions.ConnectionClosed:
                pass
            finally:
                self.clients.discard(websocket)
                console.print(f"[yellow]Client disconnected[/yellow] - Total: {len(self.clients)}")

        self._server = await websockets.serve(handler, self.host, self.port)
        console.print(f"[bold green]Streaming server started[/bold green] on ws://{self.host}:{self.port}")

        # Start capture loop
        self._running = True
        asyncio.create_task(self._capture_loop(monitor))

    async def _capture_loop(self, monitor: int):
        """Continuously capture and broadcast frames."""
        import time
        interval = 1.0 / self.fps

        while self._running:
            start = time.time()

            try:
                frame = await self.capture.capture()

                # Convert frame to base64 JPEG
                import io
                from PIL import Image

                # Resize for streaming if needed (max 1920 width)
                max_width = 1920
                if frame.image.width > max_width:
                    ratio = max_width / frame.image.width
                    new_size = (max_width, int(frame.image.height * ratio))
                    frame.image = frame.image.resize(new_size, Image.Resampling.LANCZOS)

                # Encode to JPEG
                buffer = io.BytesIO()
                frame.image.save(buffer, format="JPEG", quality=75)
                img_base64 = base64.b64encode(buffer.getvalue()).decode()

                # Broadcast to all clients
                message = json.dumps({
                    "type": "frame",
                    "data": img_base64,
                    "width": frame.image.width,
                    "height": frame.image.height,
                    "timestamp": frame.timestamp,
                })

                if self.clients:
                    await asyncio.gather(
                        *[client.send(message) for client in self.clients],
                        return_exceptions=True
                    )

            except Exception as e:
                logger.error(f"Capture error: {e}")

            elapsed = time.time() - start
            sleep_time = max(0, interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    async def _handle_client_message(self, message: str):
        """Handle incoming messages from clients (input events)."""
        try:
            data = json.loads(message)
            if data.get("type") == "input":
                # This would forward to input injector
                pass
        except Exception:
            pass

    async def stop(self):
        """Stop the server and capture."""
        self._running = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        if self.capture:
            await self.capture.stop()
        console.print("[yellow]Streaming server stopped[/yellow]")


def setup_logging(level: str = "INFO"):
    """Configure loguru logging."""
    logger.remove()
    logger.add(
        sys.stderr,
        level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    )


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
@click.option("--debug", is_flag=True, help="Enable debug logging")
def main(verbose: bool, debug: bool):
    """SURFING - Cross-platform screen sharing and remote control tool."""
    if debug:
        setup_logging("DEBUG")
    elif verbose:
        setup_logging("INFO")
    else:
        setup_logging("WARNING")


@main.command()
@click.argument("goal", required=True)
@click.option(
    "--capture-backend",
    type=click.Choice(["auto", "mss", "native_macos", "native_windows", "wgc", "recap"]),
    default="auto",
    help="Screen capture backend to use",
)
@click.option(
    "--input-backend",
    type=click.Choice(["auto", "pyautogui", "native_macos", "native_windows"]),
    default="auto",
    help="Input injection backend to use",
)
@click.option(
    "--safety-level",
    type=click.Choice(["permissive", "balanced", "strict"]),
    default="balanced",
    help="Safety gate level",
)
@click.option("--max-steps", default=20, help="Maximum steps in plan")
@click.option("--model", help="LLM model name to use")
@click.option("--monitor", default=0, type=int, help="Monitor index to capture (0 = all)")
@click.option("--anthropic-key", envvar="ANTHROPIC_API_KEY", help="Anthropic API key")
@click.option("--openai-key", envvar="OPENAI_API_KEY", help="OpenAI API key")
@click.option("--openai-base-url", help="Custom base URL for OpenAI provider")
@click.option("--anthropic-base-url", help="Custom base URL for Anthropic provider")
def run(
    goal: str,
    capture_backend: str,
    input_backend: str,
    safety_level: str,
    max_steps: int,
    model: Optional[str],
    monitor: int,
    anthropic_key: Optional[str],
    openai_key: Optional[str],
    openai_base_url: Optional[str],
    anthropic_base_url: Optional[str],
):
    """Run a goal using the brain orchestrator."""
    console.print(f"[bold green]SURFING[/bold green] - Executing goal: [cyan]{goal}[/cyan]")

    # Validate API keys
    if not anthropic_key and not openai_key:
        console.print("[red]Error: No API key provided. Set ANTHROPIC_API_KEY or OPENAI_API_KEY[/red]")
        sys.exit(1)

    asyncio.run(
        _run_async(
            goal=goal,
            capture_backend=capture_backend,
            input_backend=input_backend,
            safety_level=safety_level,
            max_steps=max_steps,
            model=model,
            monitor=monitor,
            anthropic_key=anthropic_key,
            openai_key=openai_key,
            openai_base_url=openai_base_url,
            anthropic_base_url=anthropic_base_url,
        )
    )


async def _run_async(
    goal: str,
    capture_backend: str,
    input_backend: str,
    safety_level: str,
    max_steps: int,
    model: Optional[str],
    monitor: int,
    anthropic_key: Optional[str],
    openai_key: Optional[str],
    openai_base_url: Optional[str],
    anthropic_base_url: Optional[str],
):
    """Async implementation of run command."""
    # Map string to enum
    cap_backend = CaptureBackend.AUTO if capture_backend == "auto" else CaptureBackend(capture_backend)
    inp_backend = InputBackend.AUTO if input_backend == "auto" else InputBackend(input_backend)
    safety = SafetyLevel(safety_level)

    # Set API key in environment for the Planner
    provider = "anthropic" if anthropic_key else "openai"
    # Use provided model or default
    model_name = model if model else ("claude-3-5-sonnet-20241022" if anthropic_key else "gpt-4o")
    base_url = anthropic_base_url if anthropic_key else openai_base_url

    if anthropic_key:
        os.environ["ANTHROPIC_API_KEY"] = anthropic_key
    elif openai_key:
        os.environ["OPENAI_API_KEY"] = openai_key

    # Create components
    capture = ScreenCaptureFactory.create(backend=cap_backend)
    injector = InputInjectorFactory.auto_detect(preferred=inp_backend)

    # Configure orchestrator
    config = OrchestratorConfig(
        planner_config=PlannerConfig(
            provider=provider,
            model=model_name,
            base_url=base_url,
            max_steps=max_steps,
        ),
        decider_config=DeciderConfig(),
        safety_config=SafetyConfig(level=safety),
        auto_replan_on_failure=True,
        max_replan_attempts=3,
        step_timeout_seconds=30.0,
        verify_after_each_step=True,
        screen_capture_callback=lambda: capture.get_screen_description(),
    )

    orchestrator = BrainOrchestrator(injector, config)

    try:
        await capture.start()
        console.print(f"[green]Capture started[/green] - Backend: {capture.__class__.__name__}")
        console.print(f"[green]Input ready[/green] - Backend: {injector.__class__.__name__}")

        # Get initial screen description
        initial_screen = ""
        if hasattr(capture, 'get_screen_description'):
            initial_screen = await capture.get_screen_description()

        # Create initial plan and display it
        plan = await orchestrator.planner.create_plan(
            goal=goal,
            screen_description=initial_screen,
        )
        console.print("[bold]Generated plan:[/bold]")
        for step in plan.steps:
            params_str = ", ".join(f"{k}={v}" for k, v in step.params.items())
            console.print(f"  Step {step.step_id}: {step.action_type} {params_str} - {step.description} (expected: {step.expected_outcome})")

        # Run the orchestrator
        result = await orchestrator.execute_goal(goal, screen_description=initial_screen)

        if result.state == OrchestratorState.COMPLETED:
            console.print(f"[bold green]Goal completed successfully![/bold green]")
            console.print(f"Steps executed: {len(result.step_results)}")
            console.print(f"Total time: {result.completed_at - result.started_at:.2f}s")
        else:
            console.print(f"[bold red]Goal failed:[/bold red] {result.error}")
            console.print(f"Steps executed: {len(result.step_results)}")
            if result.plan and result.plan.steps:
                for step in result.plan.steps:
                    console.print(f"  Step {step.step_id}: {step.description} - {step.status.value}")
                    if step.error:
                        console.print(f"    Error: {step.error}")
            sys.exit(1)

    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user[/yellow]")
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        logger.exception("Execution error")
        sys.exit(1)
    finally:
        await capture.stop()
        # orchestrator doesn't have shutdown method - just cancel
        orchestrator.cancel()


@main.command()
@click.option(
    "--backend",
    type=click.Choice(["auto", "mss", "native_macos", "native_windows", "wgc", "recap"]),
    default="auto",
    help="Screen capture backend to test",
)
@click.option("--monitor", default=0, type=int, help="Monitor index (0 = all)")
@click.option("--duration", default=2.0, type=float, help="Capture duration in seconds")
def capture(backend: str, monitor: int, duration: float):
    """Test screen capture."""
    console.print(f"[bold]Testing capture[/bold] - Backend: {backend}, Monitor: {monitor}")

    cap_backend = CaptureBackend.AUTO if backend == "auto" else CaptureBackend(backend)
    capture = ScreenCaptureFactory.create(backend=cap_backend)

    async def _test():
        await capture.start()
        monitors = capture.get_monitors()

        console.print(f"[green]Found {len(monitors)} monitor(s)[/green]")
        for i, m in enumerate(monitors):
            console.print(f"  [{i}] {m.width}x{m.height} @ ({m.x}, {m.y}) - {m.name}")

        import time
        start = time.time()
        frames = 0

        # Create region for specified monitor if needed
        region = None
        if monitor > 0:
            monitors = capture.get_monitors()
            if monitor - 1 < len(monitors):
                m = monitors[monitor - 1]
                from capture import CaptureRegion
                region = CaptureRegion(x=m.x, y=m.y, width=m.width, height=m.height, monitor_index=monitor - 1)

        while time.time() - start < duration:
            frame = await capture.capture(region=region)
            frames += 1
            if frames == 1:
                console.print(f"First frame: {frame.image.size}, {frame.backend.value}")

        await capture.stop()
        fps = frames / duration
        console.print(f"[green]Captured {frames} frames in {duration:.1f}s ({fps:.1f} FPS)[/green]")

    asyncio.run(_test())


@main.command()
@click.option(
    "--backend",
    type=click.Choice(["auto", "pyautogui", "native_macos", "native_windows"]),
    default="auto",
    help="Input backend to test",
)
@click.option("--click-x", type=int, help="X coordinate to click")
@click.option("--click-y", type=int, help="Y coordinate to click")
@click.option("--type-text", help="Text to type")
@click.option("--move-x", type=int, help="X coordinate to move mouse")
@click.option("--move-y", type=int, help="Y coordinate to move mouse")
@click.option("--key", help="Key to press (e.g., 'enter', 'tab', 'escape')")
@click.option("--hotkey", help="Hotkey to press (e.g., 'ctrl+c', 'cmd+v')")
def input_test(
    backend: str,
    click_x: Optional[int],
    click_y: Optional[int],
    type_text: Optional[str],
    move_x: Optional[int],
    move_y: Optional[int],
    key: Optional[str],
    hotkey: Optional[str],
):
    """Test input injection."""
    console.print(f"[bold]Testing input[/bold] - Backend: {backend}")

    inp_backend = InputBackend.AUTO if backend == "auto" else InputBackend(backend)
    injector = InputInjectorFactory.auto_detect(preferred=inp_backend)

    async def _test():
        pos = await injector.get_mouse_position()
        console.print(f"Current mouse position: {pos}")

        if move_x is not None and move_y is not None:
            result = await injector.move_mouse(move_x, move_y, duration=0.5)
            console.print(f"Move result: {result}")

        if click_x is not None and click_y is not None:
            result = await injector.click(click_x, click_y, button="left")
            console.print(f"Click result: {result}")

        if type_text:
            result = await injector.type_text(type_text, interval=0.01)
            console.print(f"Type result: {result}")

        if key:
            result = await injector.key_press(key)
            console.print(f"Key press result: {result}")

        if hotkey:
            result = await injector.hotkey(*hotkey.split("+"))
            console.print(f"Hotkey result: {result}")

        console.print("[green]Input test complete[/green]")

    asyncio.run(_test())


@main.command()
def list_backends():
    """List available capture and input backends."""
    console.print("[bold]Available Capture Backends:[/bold]")
    cap_table = Table(show_header=True, header_style="bold magenta")
    cap_table.add_column("Backend")
    cap_table.add_column("Description")
    cap_table.add_column("Platform")

    for backend in CaptureBackend:
        if backend == CaptureBackend.AUTO:
            continue
        desc = {
            CaptureBackend.MSS: "Cross-platform via mss library (fast, reliable)",
            CaptureBackend.NATIVE_MACOS: "macOS CoreGraphics (native, best on macOS)",
            CaptureBackend.NATIVE_WINDOWS: "Windows GDI/BitBlt (native, best on Windows)",
            CaptureBackend.WGC: "Windows Graphics Capture (modern API, like OpenSky)",
            CaptureBackend.RECAP: "recap-capture with FFmpeg (high perf, audio support)",
        }.get(backend, "")
        platform = {
            CaptureBackend.MSS: "Windows, macOS, Linux",
            CaptureBackend.NATIVE_MACOS: "macOS only",
            CaptureBackend.NATIVE_WINDOWS: "Windows only",
            CaptureBackend.WGC: "Windows only",
            CaptureBackend.RECAP: "Windows, macOS, Linux (needs FFmpeg)",
        }.get(backend, "")
        cap_table.add_row(backend.value, desc, platform)

    console.print(cap_table)

    console.print("\n[bold]Available Input Backends:[/bold]")
    inp_table = Table(show_header=True, header_style="bold magenta")
    inp_table.add_column("Backend")
    inp_table.add_column("Description")
    inp_table.add_column("Platform")

    for backend in InputBackend:
        if backend == InputBackend.AUTO:
            continue
        desc = {
            InputBackend.PYAUTOGUI: "Cross-platform via pyautogui (reliable, FAILSAFE)",
            InputBackend.NATIVE_MACOS: "macOS CGEvent API (native, precise)",
            InputBackend.NATIVE_WINDOWS: "Windows Win32 API (native, low latency)",
        }.get(backend, "")
        platform = {
            InputBackend.PYAUTOGUI: "Windows, macOS, Linux",
            InputBackend.NATIVE_MACOS: "macOS only",
            InputBackend.NATIVE_WINDOWS: "Windows only",
        }.get(backend, "")
        inp_table.add_row(backend.value, desc, platform)

    console.print(inp_table)


@main.command()
def list_monitors():
    """List all available monitors."""
    capture = ScreenCaptureFactory.create(backend=CaptureBackend.AUTO)

    async def _list():
        await capture.start()
        monitors = capture.get_monitors()
        await capture.stop()

        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("Index")
        table.add_column("Name")
        table.add_column("Resolution")
        table.add_column("Position")
        table.add_column("Primary")

        for i, m in enumerate(monitors):
            table.add_row(
                str(i),
                m.name,
                f"{m.width}x{m.height}",
                f"({m.x}, {m.y})",
                "Yes" if m.is_primary else "No",
            )

        console.print(table)

    asyncio.run(_list())


@main.command()
@click.option("--host", default="0.0.0.0", help="Host to bind to")
@click.option("--port", default=8765, type=int, help="Port to bind to")
@click.option("--fps", default=15.0, type=float, help="Target FPS for streaming")
@click.option(
    "--backend",
    type=click.Choice(["auto", "mss", "native_macos", "native_windows", "wgc", "recap"]),
    default="auto",
    help="Screen capture backend to use",
)
@click.option("--monitor", default=0, type=int, help="Monitor index (0 = all)")
def serve(host: str, port: int, fps: float, backend: str, monitor: int):
    """Start streaming server for web clients (like OpenSky)."""
    console.print(f"[bold green]SURFING Server[/bold green] - Starting on {host}:{port}")

    if backend == "auto":
        cap_backend = CaptureBackend.AUTO
    else:
        cap_backend = CaptureBackend(backend)

    server = StreamingServer(host=host, port=port, fps=fps)

    async def _run():
        try:
            await server.start(capture_backend=cap_backend, monitor=monitor)
            # Keep running until interrupted
            while True:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            console.print("\n[yellow]Shutting down...[/yellow]")
        finally:
            await server.stop()

    asyncio.run(_run())


@main.command()
@click.option("--port", default=8765, type=int, help="Port of the streaming server")
def client(port: int):
    """Launch web client to view/control a SURFING server."""
    import webbrowser
    import http.server
    import socketserver
    import threading
    import os

    # Serve the web client
    client_dir = os.path.join(os.path.dirname(__file__), "web_client")
    os.makedirs(client_dir, exist_ok=True)

    # Create simple HTML client if not exists
    html_path = os.path.join(client_dir, "index.html")
    if not os.path.exists(html_path):
        create_web_client(html_path)

    os.chdir(client_dir)

    handler = http.server.SimpleHTTPRequestHandler
    with socketserver.TCPServer(("", 8080), handler) as httpd:
        console.print(f"[green]Web client running at[/green] http://localhost:8080")
        console.print(f"[green]Connecting to server at[/green] ws://localhost:{port}")

        # Open browser
        threading.Thread(target=lambda: webbrowser.open("http://localhost:8080"), daemon=True).start()

        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            console.print("\n[yellow]Client stopped[/yellow]")


def create_web_client(html_path: str):
    """Create a simple HTML5 WebSocket client for viewing/controlling."""
    html = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SURFING - Remote View</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #1a1a2e; color: #eee; min-height: 100vh; }
        .header { background: #16213e; padding: 1rem; border-bottom: 1px solid #0f3460; display: flex; justify-content: space-between; align-items: center; }
        .header h1 { font-size: 1.5rem; font-weight: 600; }
        .status { padding: 0.5rem 1rem; border-radius: 4px; font-size: 0.875rem; }
        .status.connected { background: #0f3460; color: #00d4aa; }
        .status.disconnected { background: #0f3460; color: #ff6b6b; }
        .container { display: flex; flex-direction: column; align-items: center; padding: 2rem; }
        .screen-container { position: relative; background: #0f0f23; border-radius: 8px; overflow: hidden; box-shadow: 0 0 30px rgba(0, 212, 170, 0.1); }
        #screen { display: block; max-width: 100%; height: auto; cursor: crosshair; }
        .controls { margin-top: 1.5rem; display: flex; gap: 1rem; flex-wrap: wrap; justify-content: center; }
        .btn { background: #0f3460; border: 1px solid #00d4aa; color: #00d4aa; padding: 0.75rem 1.5rem; border-radius: 6px; cursor: pointer; font-size: 0.875rem; transition: all 0.2s; }
        .btn:hover { background: #00d4aa; color: #1a1a2e; }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; }
        .stats { margin-top: 1rem; font-size: 0.875rem; color: #888; }
        .input-mode { display: flex; gap: 0.5rem; align-items: center; margin-top: 1rem; }
        .input-mode label { font-size: 0.875rem; }
    </style>
</head>
<body>
    <div class="header">
        <h1>🏄 SURFING</h1>
        <div class="status disconnected" id="status">Disconnected</div>
    </div>
    <div class="container">
        <div class="screen-container">
            <img id="screen" src="" alt="Remote screen">
        </div>
        <div class="stats" id="stats">Waiting for connection...</div>
        <div class="controls">
            <button class="btn" id="connectBtn" onclick="connect()">Connect</button>
            <button class="btn" id="disconnectBtn" onclick="disconnect()" disabled>Disconnect</button>
            <button class="btn" id="fullscreenBtn" onclick="toggleFullscreen()" disabled>Fullscreen</button>
        </div>
        <div class="input-mode">
            <label><input type="checkbox" id="inputEnabled" checked> Enable remote control</label>
        </div>
    </div>
    <script>
        let ws = null;
        let animationId = null;
        const screen = document.getElementById('screen');
        const status = document.getElementById('status');
        const stats = document.getElementById('stats');
        const connectBtn = document.getElementById('connectBtn');
        const disconnectBtn = document.getElementById('disconnectBtn');
        const fullscreenBtn = document.getElementById('fullscreenBtn');
        const inputEnabled = document.getElementById('inputEnabled');

        const PORT = new URLSearchParams(window.location.search).get('port') || '8765';
        const HOST = window.location.hostname || 'localhost';
        const WS_URL = `ws://${HOST}:${PORT}`;

        function connect() {
            if (ws && ws.readyState === WebSocket.OPEN) return;

            ws = new WebSocket(WS_URL);
            ws.binaryType = 'arraybuffer';

            ws.onopen = () => {
                status.textContent = 'Connected';
                status.className = 'status connected';
                connectBtn.disabled = true;
                disconnectBtn.disabled = false;
                fullscreenBtn.disabled = false;
                stats.textContent = 'Streaming...';
            };

            ws.onmessage = (event) => {
                try {
                    const msg = JSON.parse(event.data);
                    if (msg.type === 'frame') {
                        screen.src = `data:image/jpeg;base64,${msg.data}`;
                        stats.textContent = `${msg.width}x${msg.height} @ ${calculateFPS()}fps`;
                    }
                } catch (e) {
                    console.error('Message parse error:', e);
                }
            };

            ws.onclose = () => {
                status.textContent = 'Disconnected';
                status.className = 'status disconnected';
                connectBtn.disabled = false;
                disconnectBtn.disabled = true;
                fullscreenBtn.disabled = true;
                stats.textContent = 'Connection lost';
            };

            ws.onerror = (err) => {
                console.error('WebSocket error:', err);
                stats.textContent = 'Connection error';
            };

            // Mouse/touch event forwarding
            screen.addEventListener('mousedown', (e) => sendInput('mousedown', e));
            screen.addEventListener('mouseup', (e) => sendInput('mouseup', e));
            screen.addEventListener('mousemove', (e) => sendInput('mousemove', e));
            screen.addEventListener('wheel', (e) => sendInput('wheel', e), { passive: false });
            screen.addEventListener('touchstart', (e) => sendInput('touchstart', e));
            screen.addEventListener('touchend', (e) => sendInput('touchend', e));
            screen.addEventListener('touchmove', (e) => sendInput('touchmove', e));
        }

        function disconnect() {
            if (ws) {
                ws.close();
                ws = null;
            }
        }

        function sendInput(type, event) {
            if (!inputEnabled.checked || !ws || ws.readyState !== WebSocket.OPEN) return;

            const rect = screen.getBoundingClientRect();
            const scaleX = screen.naturalWidth / rect.width;
            const scaleY = screen.naturalHeight / rect.height;

            let data = { type: 'input', action: type };

            if (type.includes('mouse') || type.includes('touch')) {
                const touches = event.touches || [{ clientX: event.clientX, clientY: event.clientY }];
                const touch = touches[0];
                data.x = Math.round((touch.clientX - rect.left) * scaleX);
                data.y = Math.round((touch.clientY - rect.top) * scaleY);
                data.button = event.button || 0;
            }
            if (type === 'wheel') {
                data.deltaY = event.deltaY;
                event.preventDefault();
            }

            ws.send(JSON.stringify(data));
        }

        function toggleFullscreen() {
            const container = document.querySelector('.screen-container');
            if (!document.fullscreenElement) {
                container.requestFullscreen().catch(console.error);
            } else {
                document.exitFullscreen().catch(console.error);
            }
        }

        let frameCount = 0;
        let lastTime = Date.now();
        function calculateFPS() {
            frameCount++;
            const now = Date.now();
            if (now - lastTime >= 1000) {
                const fps = frameCount;
                frameCount = 0;
                lastTime = now;
                return fps;
            }
            return Math.round(frameCount * 1000 / (now - lastTime));
        }

        // Auto-connect on load
        window.addEventListener('load', () => {
            const urlParams = new URLSearchParams(window.location.search);
            if (urlParams.get('auto') === 'true') connect();
        });

        // Keyboard events
        document.addEventListener('keydown', (e) => {
            if (!inputEnabled.checked || !ws || ws.readyState !== WebSocket.OPEN) return;
            if (e.target.tagName === 'INPUT') return;
            ws.send(JSON.stringify({ type: 'input', action: 'keydown', key: e.key, code: e.code }));
        });
        document.addEventListener('keyup', (e) => {
            if (!inputEnabled.checked || !ws || ws.readyState !== WebSocket.OPEN) return;
            ws.send(JSON.stringify({ type: 'input', action: 'keyup', key: e.key, code: e.code }));
        });
    </script>
</body>
</html>'''
    with open(html_path, 'w') as f:
        f.write(html)


if __name__ == "__main__":
    main()