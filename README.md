# SURFING 🏄‍♂️

A cross-platform screen sharing and remote control tool inspired by Freefall and ChatGPT's Skydiv. Designed to work on Windows (Intel/AMD) and macOS (Intel/Apple Silicon).

## Main Goal
SURFING aims to provide the same experience as OpenSky, using modern native APIs like **Windows Graphics Capture (WGC)** for high-performance screen capture on Windows.

## Features
- **Modern Windows Capture**: Native WGC backend (same as OpenSky) for low latency and high performance.
- **Cross-platform Input**: Input injection using native APIs or PyAutoGUI.
- **Streaming Server**: Stream your screen to a web browser with real-time controls.
- **Brain Module**: LLM-driven automation (Planner/Decider/SafetyGate) - *work in progress*.

## Windows Setup (ASUS Laptop / PC)

### 1. Requirements
- Python 3.9 or higher (Python 3.10+ recommended)
- Windows 10 version 1903 (Build 18362) or newer for WGC support.

### 2. Installation
Clone the repository and install dependencies:

```bash
git clone <repository-url>
cd Surf
pip install -e ".[windows]"
```

*Note: The `[windows]` flag installs `pywin32`, `comtypes`, and `windows-capture` which are required for native performance.*

### 3. Running the Tool

#### List available monitors and backends
```bash
surfing list-monitors
surfing list-backends
```

#### Test Screen Capture
To test the modern Windows Graphics Capture backend (OpenSky style):
```bash
surfing capture --backend wgc
```

#### Start Streaming Server
To start the server and view your screen in a browser:
```bash
surfing serve --backend wgc --port 8765
```
Then open `src/client/index.html` in your browser.

## Project Structure
- `src/surfing/`: CLI and main orchestration.
- `src/capture/`: Screen capture backends (WGC, MSS, Native Windows/Mac).
- `src/input/`: Input injection backends.
- `src/brain/`: The "Brain" (LLM agents for control).
- `src/client/`: Web client for remote viewing/control.

## Comparison with Freefall
Freefall is limited to Apple Silicon and macOS 14+. SURFING is built from the ground up to be cross-platform, with a primary focus on Windows performance using the same technology as OpenSky.

---
🤖 Generated with [Claude Code](https://claude.com/claude-code)
