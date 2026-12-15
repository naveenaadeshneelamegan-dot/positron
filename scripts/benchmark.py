"""Phase 0: Positron V2.5 hardware and Ollama CPU benchmark script."""

from __future__ import annotations

import argparse
import json
import os
import platform
import time
from pathlib import Path
from typing import Any

import psutil


def collect_system_info() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    return {
        "os": platform.platform(),
        "processor": platform.processor() or "unknown",
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "total_ram_gb": round(vm.total / (1024**3), 2),
        "available_ram_gb": round(vm.available / (1024**3), 2),
        "gpu_acceleration": "NOT_ASSUMED (CPU-first required)",
        "npu_acceleration": "NOT_ASSUMED (unverified)",
    }


def benchmark_ollama(base_url: str = "http://127.0.0.1:11434", model: str = "qwen3:8b") -> dict[str, Any]:
    try:
        import httpx
    except ImportError as exc:
        return {"status": "UNAVAILABLE", "reason": f"httpx missing: {exc}"}

    proc = psutil.Process(os.getpid())
    rss_before_mb = round(proc.memory_info().rss / (1024**2), 2)

    t0 = time.perf_counter()
    try:
        tags_resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=5.0)
        tags_resp.raise_for_status()
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "connection_ms": None,
            "request_latency_ms": None,
            "tokens_per_sec": None,
            "reason": str(exc),
        }
    conn_ms = round((time.perf_counter() - t0) * 1000, 2)

    t1 = time.perf_counter()
    try:
        gen_resp = httpx.post(
            f"{base_url.rstrip('/')}/api/generate",
            json={
                "model": model,
                "prompt": "Reply with exactly: POSITRON_OK",
                "stream": False,
                "options": {"num_ctx": 1024, "num_predict": 32},
            },
            timeout=120.0,
        )
        gen_resp.raise_for_status()
        payload = gen_resp.json()
    except Exception as exc:
        return {
            "status": "ERROR",
            "connection_ms": conn_ms,
            "request_latency_ms": None,
            "tokens_per_sec": None,
            "reason": str(exc),
        }
    req_ms = round((time.perf_counter() - t1) * 1000, 2)
    eval_count = payload.get("eval_count")
    eval_duration_ns = payload.get("eval_duration")
    tps = None
    if isinstance(eval_count, int) and isinstance(eval_duration_ns, int) and eval_duration_ns > 0:
        tps = round(eval_count / (eval_duration_ns / 1e9), 2)

    rss_after_mb = round(proc.memory_info().rss / (1024**2), 2)
    return {
        "status": "MEASURED",
        "model": model,
        "connection_ms": conn_ms,
        "request_latency_ms": req_ms,
        "eval_count": eval_count,
        "tokens_per_sec": tps,
        "client_rss_before_mb": rss_before_mb,
        "client_rss_after_mb": rss_after_mb,
    }


def recommend_settings(sys_info: dict[str, Any]) -> dict[str, Any]:
    total_ram = sys_info.get("total_ram_gb", 16.0)
    return {
        "brain_enabled_at_startup": False,
        "ollama_num_ctx": 2048 if total_ram >= 12.0 else 1024,
        "ollama_max_concurrency": 1,
        "whisper_model": "base",
        "whisper_compute_type": "int8",
    }


def run_benchmark(base_url: str = "http://127.0.0.1:11434", model: str = "qwen3:8b") -> dict[str, Any]:
    sys_info = collect_system_info()
    ollama_info = benchmark_ollama(base_url=base_url, model=model)
    return {
        "system": sys_info,
        "ollama": ollama_info,
        "recommended_conservative_config": recommend_settings(sys_info),
    }


def format_text_report(report: dict[str, Any]) -> str:
    lines = ["=== POSITRON V2.5 BENCHMARK REPORT ==="]
    lines.append("-- System --")
    for k, v in report["system"].items():
        lines.append(f"  {k}: {v}")
    lines.append("-- Ollama --")
    for k, v in report["ollama"].items():
        lines.append(f"  {k}: {v}")
    lines.append("-- Recommended Conservative Config --")
    for k, v in report["recommended_conservative_config"].items():
        lines.append(f"  {k}: {v}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Positron V2.5 Benchmark")
    parser.add_argument("--json-out", default="benchmark_report.json")
    parser.add_argument("--txt-out", default="benchmark_report.txt")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:8b")
    args = parser.parse_args(argv)

    report = run_benchmark(base_url=args.ollama_url, model=args.model)
    Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = format_text_report(report)
    Path(args.txt_out).write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
