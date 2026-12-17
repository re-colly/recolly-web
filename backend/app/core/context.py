from __future__ import annotations

from contextvars import ContextVar
from uuid import UUID

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[UUID | None] = ContextVar("user_id", default=None)
workspace_id_var: ContextVar[UUID | None] = ContextVar("workspace_id", default=None)


def set_request_id(value: str | None) -> None:
    request_id_var.set(value)


def set_user_id(value: UUID | None) -> None:
    user_id_var.set(value)


def set_workspace_id(value: UUID | None) -> None:
    workspace_id_var.set(value)


def clear_context() -> None:
    request_id_var.set(None)
    user_id_var.set(None)
    workspace_id_var.set(None)


def current_request_id() -> str:
    return request_id_var.get() or "-"


def current_user_id() -> str:
    value = user_id_var.get()
    return str(value) if value else "-"


def current_workspace_id() -> str:
    value = workspace_id_var.get()
    return str(value) if value else "-"
