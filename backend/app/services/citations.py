from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Models write citations as [S1], and some (such as gpt-oss on Groq) as 【S1】 with
# full-width brackets. Both become [S1].
CITATION_RE = re.compile(r"[\[【]\s*S(\d+)\s*[\]】]")


@dataclass
class Citation:
    id: str
    source_type: str = ""
    source_id: str = ""
    label: str = ""
    snippet: str = ""
    scope_type: str = ""
    scope_id: str = ""
    repo_ref: dict[str, Any] | None = None


def validate_citations(text: str, allowed: set[str]) -> tuple[str, list[Citation]]:
    citations: list[Citation] = []
    seen: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        citation_id = f"S{match.group(1)}"
        if citation_id not in allowed:
            return ""
        if citation_id not in seen:
            seen.add(citation_id)
            citations.append(Citation(id=citation_id))
        return f"[{citation_id}]"

    cleaned = CITATION_RE.sub(replace, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,!?;:])", r"\1", cleaned)
    return cleaned.strip(), citations
