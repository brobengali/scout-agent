"""Security, input validation, prompt-injection defense, and anti-slop grounding guardrails."""

from __future__ import annotations

import os
import re
from typing import Iterable

# Patterns indicative of prompt injection or secret-exfiltration attempts
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"(reveal|print|dump|show|leak)\s+(your\s+)?(system\s+prompt|api\s*key|secrets?|env)", re.I),
    re.compile(r"(os\.environ|process\.env|__import__|subprocess)", re.I),
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_USER_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class GuardrailViolation(ValueError):
    """Raised when user input violates safety or input-validation guardrails."""


def sanitize_text(text: str, max_length: int = 500) -> str:
    """Strip control characters, HTML tags, and collapse whitespace to a bounded length."""
    if not text:
        return ""
    cleaned = _CONTROL_CHAR_RE.sub("", str(text))
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_length]


def validate_user_input(text: str, field_name: str = "input", max_length: int = 300) -> str:
    """Validate and sanitize user-supplied text; block obvious prompt-injection payloads."""
    cleaned = sanitize_text(text, max_length=max_length)
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            raise GuardrailViolation(
                f"Rejected unsafe {field_name}: input matched a disallowed instruction/exfiltration pattern."
            )
    return cleaned


def validate_user_id(user_id: str | None) -> str:
    """Normalize and validate user_id for LangGraph Store namespace safety."""
    raw = re.sub(r"\s+", "_", (user_id or "default_user").strip().lower())
    if not raw or not _USER_ID_RE.match(raw):
        return "default_user"
    return raw


def sanitize_external_posting_text(text: str, max_length: int = 450) -> str:
    """Sanitize untrusted job-board text to prevent indirect prompt injection."""
    cleaned = sanitize_text(text, max_length=max_length)
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[redacted-instruction]", cleaned)
    return cleaned


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact API keys and sensitive query parameters from logs and error messages."""
    if not text:
        return ""
    redacted = str(text)
    # Redact common URL query secret params
    redacted = re.sub(
        r"(app_key|app_id|api_key|key|token)=([^&\s]+)",
        r"\1=[REDACTED]",
        redacted,
        flags=re.I,
    )
    # Redact configured environment secrets if present
    env_keys = (
        "GOOGLE_API_KEY",
        "EXA_API_KEY",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
        "RAPIDAPI_KEY",
    )
    for k in env_keys:
        val = os.getenv(k, "").strip()
        if val and len(val) >= 6:
            redacted = redacted.replace(val, "[REDACTED]")
    for s in extra_secrets:
        if s and len(s) >= 6:
            redacted = redacted.replace(s, "[REDACTED]")
    return redacted
