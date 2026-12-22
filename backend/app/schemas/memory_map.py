from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class MapNode(BaseModel):
    id: str  # "<kind>:<id>"
    kind: Literal["person", "channel", "decision", "repository"]
    label: str
    weight: int = 1


class MapEdge(BaseModel):
    source: str
    target: str
    kind: Literal["posted", "decided_in", "took_part", "cited"]
    weight: int = 1


class MemoryMapOut(BaseModel):
    nodes: list[MapNode]
    edges: list[MapEdge]
