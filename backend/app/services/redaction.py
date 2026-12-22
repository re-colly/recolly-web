from __future__ import annotations

import math
import re
from dataclasses import dataclass

SPECIFIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{12,}")),
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.S,
        ),
    ),
]

GENERIC_CANDIDATE = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/=_-]{20,}(?![A-Za-z0-9+/=_-])")


@dataclass
class RedactionResult:
    text: str
    hits: list[str]


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for char in value:
        counts[char] = counts.get(char, 0) + 1
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def redact_secrets(text: str) -> RedactionResult:
    hits: list[str] = []
    redacted = text
    for name, pattern in SPECIFIC_PATTERNS:
        if pattern.search(redacted):
            redacted = pattern.sub(f"[REDACTED:{name}]", redacted)
            hits.append(name)

    def replace_generic(match: re.Match[str]) -> str:
        value = match.group(0)
        if shannon_entropy(value) >= 4.0 and len(value) >= 20:
            if "generic_high_entropy" not in hits:
                hits.append("generic_high_entropy")
            return "[REDACTED:generic_high_entropy]"
        return value

    redacted = GENERIC_CANDIDATE.sub(replace_generic, redacted)
    return RedactionResult(text=redacted, hits=hits)
