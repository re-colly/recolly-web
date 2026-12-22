from __future__ import annotations

import re
from typing import Any

PR_PATTERNS = (
    re.compile(r"(?i)\b(?:pr|pull\s*request|pull)\s*#?\s*(\d{1,7})\b"),
    re.compile(r"(?i)/pull/(\d{1,7})\b"),
    re.compile(r"(?i)(?:^|\s)#(\d{1,7})\b"),
)
HEX_TOKEN = re.compile(r"\b[a-f0-9]{7,40}\b", re.IGNORECASE)


def extract_repo_ref(text: str | None) -> dict[str, Any]:
    """Extract commit/PR references mentioned in natural-language or repo text."""
    value = text or ""
    refs: dict[str, Any] = {}
    for match in HEX_TOKEN.finditer(value):
        token = match.group(0)
        if len(token) == 40 or (
            any(char.isdigit() for char in token) and any(char.isalpha() for char in token)
        ):
            refs["commit_sha"] = token.lower()
            break
    for pattern in PR_PATTERNS:
        match = pattern.search(value)
        if match:
            refs["pr_number"] = int(match.group(1))
            break
    return refs
