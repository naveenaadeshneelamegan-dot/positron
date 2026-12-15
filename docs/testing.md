# Testing & Verification Guide

## Automated Test Suite
Run all unit, security, integration, and Windows smoke tests:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

## Real-World Windows Verification Checklist
Execute in your normal Windows 11 desktop session (outside any sandbox):
1. Ensure Ollama is running (`ollama serve`) and `qwen3:8b` is pulled (`ollama list`).
2. Run `.\.venv\Scripts\python.exe scripts\preflight.py` and `.\.venv\Scripts\python.exe scripts\benchmark.py`.
3. Launch `.\scripts\run.ps1` and verify:
   - PyQt6 window and system tray icon render.
   - Listener starts as `RUNNING`; Brain defaults to `STOPPED`.
   - Toggling Brain ON connects to Ollama and loads `qwen3:8b`.
   - Sending a prompt streams/returns a response without freezing the UI.
   - Toggling Voice records, transcribes via `faster-whisper`, and speaks if TTS is enabled.
   - WhatsApp Mode C opens the Approval Dialog and requires explicit approval before clipboard/send.
   - Quitting from the tray exits cleanly with no orphaned Python processes.
