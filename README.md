# Recolly

A Discord-style workspace where a dev team chats with a shared AI agent, connects
GitHub repositories for read-only review, and builds a searchable team memory of
decisions, bugs and reasoning.

## Repository

- [`backend/`](backend/) — FastAPI API, WebSocket service and workers
- [`docs/specs/`](docs/specs/) — product requirements and technical design
- [`docs/superpowers/plans/`](docs/superpowers/plans/) — implementation plans

## Plan

The MVP build plan is at
[`docs/superpowers/plans/2026-12-10-team-ai-workspace-mvp.md`](docs/superpowers/plans/2026-12-10-team-ai-workspace-mvp.md).
The current build is backend-only; frontend tasks are deferred.

## Status

Backend implementation in progress. Start with `make dev` and `make test`.
