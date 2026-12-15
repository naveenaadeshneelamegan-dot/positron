# Installation & Running Positron V2.5

## Prerequisites
- Windows 11 (x64)
- Python 3.11+ (verified with Python 3.14.7 in `.venv`)
- [Ollama](https://ollama.com/) installed locally with `qwen3:8b` pulled (`ollama pull qwen3:8b`)

## Setup
1. Run `.\scripts\install.ps1` (or `pip install -e ".[dev]"` inside `.venv`).
2. Run `.\.venv\Scripts\python.exe scripts\preflight.py` to verify dependencies, Ollama, audio devices, and notification access.
3. Launch Positron:
   - GUI: `.\scripts\run.ps1` or `.\.venv\Scripts\python.exe -m positron`
   - Headless sanity check: `.\.venv\Scripts\python.exe -m positron --headless-check`

## Optional Packaging
Run `.\scripts\package.ps1` to build `dist\Positron\Positron.exe` via PyInstaller.
