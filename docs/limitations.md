# Known Limitations (Positron V2.5)

1. **Windows Notification Database Access:** `WindowsWpnNotificationProvider` reads `wpndatabase.db` in read-only copy mode. If Windows `WpnUserService` or OS ACLs lock or deny access, Positron honestly reports `notification_capture_verified = False` and continues running without crashing.
2. **WhatsApp Desktop UI Automation:** Mode B direct UIA chat inspection is not enabled by default because WhatsApp Desktop UI trees change across updates. Mode C safely falls back to copying the **explicitly approved** message to the Windows clipboard for manual sending.
3. **CPU-Only Inference Latency:** `qwen3:8b` on CPU (16 GB RAM) has noticeable latency; Positron enforces `max_concurrency=1`, `num_ctx=2048`, and UI cancellation to remain responsive.
4. **Hardware Acceleration:** Integrated Intel GPU and Intel AI Boost NPU acceleration are not assumed or enabled.
5. **TTS Backend:** Uses Piper CLI if configured and present on disk, otherwise falls back to local Windows SAPI (`SAPI.SpVoice`).
