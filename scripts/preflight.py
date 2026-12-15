"""Phase 0: Positron V2.5 environment preflight verification script."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

Status = Literal["PASS", "FAIL", "WARNING", "NOT_TESTED", "UNSUPPORTED"]

REQUIRED_PACKAGES = [
    ("PyQt6", "PyQt6"),
    ("psutil", "psutil"),
    ("pywin32", "win32api"),
    ("keyboard", "keyboard"),
    ("numpy", "numpy"),
    ("sounddevice", "sounddevice"),
    ("soundfile", "soundfile"),
    ("faster-whisper", "faster_whisper"),
    ("httpx", "httpx"),
    ("pydantic", "pydantic"),
    ("PyYAML", "yaml"),
    ("langgraph", "langgraph"),
]


@dataclass
class CheckResult:
    name: str
    status: Status
    detail: str
    optional: bool = False


def check_os() -> CheckResult:
    sys_name = platform.system()
    rel = platform.platform()
    if sys_name == "Windows":
        return CheckResult("windows_version", "PASS", rel)
    return CheckResult("windows_version", "UNSUPPORTED", f"Running on {rel} (Windows 11 target)", optional=True)


def check_python() -> CheckResult:
    ver = platform.python_version()
    major, minor = sys.version_info[:2]
    if (major, minor) >= (3, 11):
        return CheckResult("python_version", "PASS", f"Python {ver}")
    return CheckResult("python_version", "FAIL", f"Python {ver} (< 3.11)")


def check_packages() -> list[CheckResult]:
    results: list[CheckResult] = []
    for pkg_name, import_name in REQUIRED_PACKAGES:
        try:
            mod = importlib.import_module(import_name)
            ver = getattr(mod, "__version__", "installed")
            results.append(CheckResult(f"pkg:{pkg_name}", "PASS", str(ver)))
        except Exception as exc:
            optional = pkg_name in {"faster-whisper", "langgraph", "keyboard"}
            status: Status = "WARNING" if optional else "FAIL"
            results.append(CheckResult(f"pkg:{pkg_name}", status, f"{type(exc).__name__}: {exc}", optional=optional))
    return results


def check_ollama(base_url: str = "http://127.0.0.1:11434", model_name: str = "qwen3:8b") -> list[CheckResult]:
    results: list[CheckResult] = []
    exe = shutil.which("ollama")
    results.append(
        CheckResult(
            "ollama_executable",
            "PASS" if exe else "WARNING",
            exe or "ollama CLI not found in PATH",
            optional=True,
        )
    )
    try:
        import httpx

        resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=3.0)
        resp.raise_for_status()
        data = resp.json()
        models = [m.get("name", "") for m in data.get("models", [])]
        results.append(CheckResult("ollama_api", "PASS", f"Reachable at {base_url} ({len(models)} models)"))
        has_model = any(m == model_name or m.startswith(f"{model_name}:") for m in models)
        results.append(
            CheckResult(
                f"ollama_model:{model_name}",
                "PASS" if has_model else "WARNING",
                "Found in Ollama tags" if has_model else f"{model_name} not pulled yet (available: {models})",
                optional=True,
            )
        )
    except Exception as exc:
        results.append(CheckResult("ollama_api", "WARNING", f"Unavailable at {base_url}: {exc}", optional=True))
        results.append(CheckResult(f"ollama_model:{model_name}", "NOT_TESTED", "Ollama API unavailable", optional=True))
    return results


def check_audio() -> CheckResult:
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        inputs = [d for d in devices if d.get("max_input_channels", 0) > 0]
        if inputs:
            return CheckResult("audio_devices", "PASS", f"{len(devices)} total, {len(inputs)} input device(s)")
        return CheckResult("audio_devices", "WARNING", "No microphone input devices detected", optional=True)
    except Exception as exc:
        return CheckResult("audio_devices", "WARNING", f"Audio query failed: {exc}", optional=True)


def check_notifications() -> CheckResult:
    if platform.system() != "Windows":
        return CheckResult("notification_backend", "UNSUPPORTED", "Windows notification DB only available on Windows", optional=True)
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    wpn_db = Path(local_appdata) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
    if wpn_db.exists():
        try:
            with open(wpn_db, "rb") as fh:
                fh.read(16)
            return CheckResult("notification_backend", "PASS", f"wpndatabase.db readable at {wpn_db}")
        except OSError as exc:
            return CheckResult(
                "notification_backend",
                "WARNING",
                f"wpndatabase.db exists but unreadable ({exc}); fallback/limited mode required",
                optional=True,
            )
    return CheckResult("notification_backend", "WARNING", "wpndatabase.db not found; UIA/fake fallback only", optional=True)


def check_filesystem() -> CheckResult:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "probe.txt"
            probe.write_text("ok", encoding="utf-8")
            assert probe.read_text(encoding="utf-8") == "ok"
        return CheckResult("filesystem_permissions", "PASS", "Temp read/write verified")
    except Exception as exc:
        return CheckResult("filesystem_permissions", "FAIL", str(exc))


def check_configuration() -> CheckResult:
    try:
        from positron.core.config import load_config

        cfg = load_config()
        return CheckResult(
            "configuration",
            "PASS",
            f"Valid config (brain_enabled_at_startup={cfg.brain_enabled_at_startup}, model={cfg.ollama.model})",
        )
    except Exception as exc:
        return CheckResult("configuration", "FAIL", str(exc))


def run_preflight(base_url: str = "http://127.0.0.1:11434", model_name: str = "qwen3:8b") -> dict:
    checks: list[CheckResult] = [
        check_os(),
        check_python(),
        *check_packages(),
        *check_ollama(base_url=base_url, model_name=model_name),
        check_audio(),
        check_notifications(),
        check_filesystem(),
        check_configuration(),
    ]
    required_failures = [c for c in checks if not c.optional and c.status == "FAIL"]
    return {
        "overall_ready": len(required_failures) == 0,
        "checks": [asdict(c) for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Positron V2.5 Preflight Check")
    parser.add_argument("--json-out", default="preflight_report.json", help="Path to write JSON report")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:8b")
    args = parser.parse_args(argv)

    report = run_preflight(base_url=args.ollama_url, model_name=args.model)
    Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== POSITRON V2.5 PREFLIGHT REPORT ===")
    for item in report["checks"]:
        print(f"[{item['status']:11s}] {item['name']}: {item['detail']}")
    print(f"Overall Ready: {report['overall_ready']}")
    return 0 if report["overall_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
