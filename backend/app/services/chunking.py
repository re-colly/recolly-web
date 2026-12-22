from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class MemoryChunk:
    content: str
    repo_ref: dict[str, Any] | None = None


def chunk_text(text: str, *, max_chars: int = 1600, overlap: int = 240) -> list[MemoryChunk]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [MemoryChunk(content=text)]
    chunks: list[MemoryChunk] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = text.rfind("\n", start, end)
            if boundary > start + max_chars // 2:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            chunks.append(MemoryChunk(content=piece))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def chunk_code(
    text: str, *, path: str, start_line: int = 1, max_chars: int = 800, overlap: int = 100
) -> list[MemoryChunk]:
    chunks: list[MemoryChunk] = []
    lines = text.splitlines()
    current: list[str] = []
    current_start = start_line
    current_len = 0

    def flush(end_line: int) -> None:
        nonlocal current, current_start, current_len
        if not current:
            return
        chunks.append(
            MemoryChunk(
                content="\n".join(current),
                repo_ref={
                    "path": path,
                    "start_line": current_start,
                    "end_line": end_line,
                },
            )
        )
        current = []
        current_len = 0

    for offset, line in enumerate(lines):
        current.append(line)
        current_len += len(line) + 1
        if current_len >= max_chars:
            flush(start_line + offset)
            current_start = start_line + offset + 1
    flush(start_line + len(lines) - 1)
    return chunks


def chunk_symbols(text: str, *, path: str) -> list[MemoryChunk]:
    """Prefer function/class boundaries when the file is source code."""
    matches = list(
        re.finditer(
            r"(?m)^(?:export\s+)?(?:async\s+)?(?:def|class|function|const\s+\w+\s*=\s*\()",
            text,
        )
    )
    if len(matches) < 2:
        return chunk_code(text, path=path)
    chunks: list[MemoryChunk] = []
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        piece = text[start:end].strip()
        if not piece:
            continue
        line = text.count("\n", 0, start) + 1
        chunks.append(
            MemoryChunk(
                content=piece,
                repo_ref={
                    "path": path,
                    "start_line": line,
                    "end_line": line + piece.count("\n"),
                },
            )
        )
    return chunks
