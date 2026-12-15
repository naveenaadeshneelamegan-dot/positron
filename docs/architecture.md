# Positron V2.5 Architecture

## Two-Subsystem Separation
1. **Listener (`positron/listener/`):**
   - Lightweight service owning notification polling, bounded deduplicated queue, `ActionGate`, and authenticated local-only IPC (`127.0.0.1` + per-session 256-bit token).
   - Operates normally when the Brain is OFF and survives Brain errors.
2. **Brain (`positron/brain/`):**
   - OFF by default; explicitly toggled by the user.
   - Connects to local Ollama (`qwen3:8b`, `num_ctx=2048`, `max_concurrency=1`) with streaming, timeouts, cancellation, and `<think>` stripping.
   - Submits `ProposedAction` payloads to the Listener; never executes sends directly.

## Security Boundary
- **Confirmation Gate (`positron/listener/action_gate.py`):** Binds an `ApprovalRecord` via SHA-256 to `(action_type, recipient, message_text)` with single-use consumption and TTL expiration.
- **Untrusted Data Framing:** External notifications and chat snippets are wrapped in `<UNTRUSTED_DATA>` delimiters.
- **Ephemeral Memory:** `EphemeralSessionStore` lives in RAM only and is cleared on Brain deactivation and app shutdown.
