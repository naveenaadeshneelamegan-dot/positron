"""Privacy-preserving logging with automatic redaction."""

from __future__ import annotations

import logging
import re

_REDACT_PATTERNS = [
    re.compile(r"(?i)(message_text|body_preview|secret|token|password)\s*[:=]\s*['\"]?[^'\"\n\r]+['\"]?"),
]


def redact_sensitive_text(text: str) -> str:
    """Redact potential sensitive fields from log strings."""
    result = text
    for pat in _REDACT_PATTERNS:
        result = pat.sub(r"\1=[REDACTED]", result)
    return result


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root Positron logger with sensitive-data redaction."""
    logger = logging.getLogger("positron")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
    return logger
