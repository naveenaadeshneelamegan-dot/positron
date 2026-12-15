# Positron V2.5

Local-first Windows 11 AI digital secretary designed for CPU-first execution (16 GB RAM, Lenovo ThinkBook 16 / Intel Core Ultra 9 185H).

## Key Principles
- **Two-Subsystem Isolation:** The lightweight **Listener** runs independently of the **Brain** (`Ollama + qwen3:8b`).
- **Brain OFF by Default:** Must be explicitly activated by the user; deactivating clears ephemeral RAM context and requests model unload.
- **Mandatory Confirmation Gate:** The Brain can only propose actions. All outbound messages require explicit user approval bound to exact recipient and message content.
- **Ephemeral Privacy:** No permanent chat archive, no stored microphone recordings, and automatic sensitive-field log redaction.

## Quick Start (Windows 11)

```powershell
# 1. Verify environment
.\.venv\Scripts\python.exe scripts\preflight.py

# 2. Run automated tests
.\.venv\Scripts\python.exe -m pytest -q

# 3. Launch desktop application
.\scripts\run.ps1
```

## Documentation
- [Architecture](docs/architecture.md)
- [Installation](docs/installation.md)
- [Testing & Verification](docs/testing.md)
- [Known Limitations](docs/limitations.md)
