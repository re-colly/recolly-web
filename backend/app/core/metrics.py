from __future__ import annotations

from collections import defaultdict
from threading import Lock

_COUNTERS: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
_SUMMARIES: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[int, float]] = defaultdict(
    lambda: (0, 0.0)
)
_GAUGES: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
_LOCK = Lock()

PREFIX = "recolly_"


def increment(name: str, value: float = 1.0, **labels: str) -> None:
    key = (name, tuple(sorted(labels.items())))
    with _LOCK:
        _COUNTERS[key] += value


def observe(name: str, value: float, **labels: str) -> None:
    key = (name, tuple(sorted(labels.items())))
    with _LOCK:
        count, total = _SUMMARIES[key]
        _SUMMARIES[key] = (count + 1, total + value)


def set_gauge(name: str, value: float, **labels: str) -> None:
    key = (name, tuple(sorted(labels.items())))
    with _LOCK:
        _GAUGES[key] = value


def reset_metrics() -> None:
    with _LOCK:
        _COUNTERS.clear()
        _SUMMARIES.clear()
        _GAUGES.clear()


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    rendered = ",".join(f'{key}="{_escape_label(value)}"' for key, value in labels)
    return "{" + rendered + "}"


def render_prometheus() -> str:
    lines: list[str] = []
    with _LOCK:
        for (name, labels), value in sorted(_COUNTERS.items()):
            rendered = f"{PREFIX}{name}{_labels(labels)}"
            lines.append(f"# TYPE {PREFIX}{name} counter")
            lines.append(f"{rendered} {value:g}")
        for (name, labels), (count, total) in sorted(_SUMMARIES.items()):
            rendered = f"{PREFIX}{name}{_labels(labels)}"
            lines.append(f"# TYPE {PREFIX}{name} summary")
            lines.append(f"{rendered}_count {count}")
            lines.append(f"{rendered}_sum {total:g}")
        for (name, labels), value in sorted(_GAUGES.items()):
            rendered = f"{PREFIX}{name}{_labels(labels)}"
            lines.append(f"# TYPE {PREFIX}{name} gauge")
            lines.append(f"{rendered} {value:g}")
    return "\n".join(lines) + ("\n" if lines else "")
