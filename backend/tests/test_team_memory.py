"""Decision alerts, answer explanations, catch-up summaries, the memory map and voice notes."""

from __future__ import annotations

import uuid

import pytest

from app.core.db import SessionLocal, set_request_context
from app.models.channel import Channel, ChannelMember
from app.models.decision import Decision
from app.models.memory import MemoryItem
from app.models.message import Message
from app.models.provider_key import ProviderKey
from app.services.agent import AgentJob, run_agent_job
from app.services.decision_alerts import check_message, parse_verdict
from app.services.key_vault import encrypt_key
from app.services.providers.base import ProviderError, TextDelta

WAV = b"RIFF\x00\x00\x00\x00WAVEfmt "


async def _key(session, ws, *, owner_type="workspace"):
    await set_request_context(session, user_id=ws.owner_id, workspace_id=ws.id)
    encrypted = encrypt_key("AIza" + "k" * 35)
    session.add(
        ProviderKey(
            workspace_id=ws.id if owner_type == "workspace" else None,
            owner_type=owner_type,
            owner_id=ws.id if owner_type == "workspace" else ws.owner_id,
            provider="gemini",
            tier="paid",
            ciphertext=encrypted.ciphertext,
            key_version=encrypted.key_version,
            last4="kkkk",
        )
    )
    await session.commit()


async def _restricted(session, ws) -> uuid.UUID:
    """A channel only the owner is in."""
    await set_request_context(session, user_id=ws.owner_id, workspace_id=ws.id)
    channel = Channel(
        workspace_id=ws.id, name="leads", visibility="restricted", created_by=ws.owner_id
    )
    session.add(channel)
    await session.flush()
    session.add(ChannelMember(workspace_id=ws.id, channel_id=channel.id, user_id=ws.owner_id))
    await session.commit()
    return channel.id


async def _decision(session, ws, channel_id, title="Use Redis for pubsub") -> uuid.UUID:
    await set_request_context(session, user_id=ws.owner_id, workspace_id=ws.id)
    row = Decision(
        workspace_id=ws.id,
        channel_id=channel_id,
        title=title,
        summary="Redis carries chat events between servers.",
        status="confirmed",
        proposed_by=ws.owner_id,
        confirmed_by=ws.owner_id,
        source_message_ids=[],
    )
    session.add(row)
    await session.commit()
    return row.id


async def _message(session, ws, body, *, channel_id=None, author_id=None) -> uuid.UUID:
    author_id = author_id or ws.member_id
    await set_request_context(session, user_id=author_id, workspace_id=ws.id)
    row = Message(
        workspace_id=ws.id,
        channel_id=channel_id or ws.channel_id,
        author_id=author_id,
        author_type="user",
        body=body,
        citations=[],
        status="complete",
    )
    session.add(row)
    await session.commit()
    return row.id


@pytest.fixture
def ai(monkeypatch):
    """Replaces the AI provider. Set ``ai.reply``; read ``ai.prompts``."""

    class Fake:
        reply = ""
        prompts: list[str] = []

    fake = Fake()
    fake.prompts = []

    async def generate(messages, keys, *, stream=True):
        fake.prompts.append(messages[-1].content)
        yield TextDelta(text=fake.reply, provider="gemini", key_owner=keys[0].owner_type)

    monkeypatch.setattr("app.services.ai.generate_with_fallback", generate)
    monkeypatch.setattr("app.services.agent.generate_with_fallback", generate)
    return fake


def test_verdict_parsing_rejects_anything_unexpected():
    assert parse_verdict('```json\n{"decision": 2, "reason": "No"}\n```', 2) == (1, "No")
    for raw in (
        "no json",
        '{"decision": null, "reason": ""}',
        '{"decision": 3, "reason": "x"}',
        '{"decision": true, "reason": "x"}',
        '{"decision": 1}',
        "{broken}",
    ):
        assert parse_verdict(raw, 2) is None


async def test_message_against_a_decision_is_flagged_and_dismissed(
    client, session, seeded_workspace, auth_headers, ai
):
    ws = seeded_workspace
    await _key(session, ws)
    decision_id = await _decision(session, ws, ws.channel_id)
    message_id = await _message(session, ws, "Let's drop Redis and poll the database instead")
    ai.reply = '{"decision": 1, "reason": "The team chose Redis."}'
    await check_message(ws.id, ws.channel_id, message_id, ws.member_id)

    url = f"/channels/{ws.channel_id}/messages"
    member, owner = auth_headers(ws.member_id), auth_headers(ws.owner_id)
    [shown] = (await client.get(url, headers=owner)).json()
    assert shown["alert"]["decision_id"] == str(decision_id)
    assert shown["alert"]["reason"] == "The team chose Redis."

    assert (
        await client.delete(f"/messages/{message_id}/alert", headers=member)
    ).status_code == 204
    [after] = (await client.get(url, headers=owner)).json()
    assert after["alert"] is None


async def test_only_author_or_admin_dismisses(client, session, seeded_workspace, auth_headers, ai):
    ws = seeded_workspace
    await _key(session, ws)
    await _decision(session, ws, ws.channel_id)
    message_id = await _message(
        session, ws, "Let's drop Redis for polling now", author_id=ws.owner_id
    )
    ai.reply = '{"decision": 1, "reason": "The team chose Redis."}'
    await check_message(ws.id, ws.channel_id, message_id, ws.owner_id)
    url = f"/messages/{message_id}/alert"
    assert (await client.delete(url, headers=auth_headers(ws.member_id))).status_code == 403
    assert (await client.delete(url, headers=auth_headers(ws.owner_id))).status_code == 204


async def test_restricted_decisions_never_reach_other_channels(session, seeded_workspace, ai):
    ws = seeded_workspace
    await _key(session, ws)
    await _decision(session, ws, await _restricted(session, ws))
    message_id = await _message(
        session, ws, "Let's drop Redis and use polling", author_id=ws.owner_id
    )
    ai.reply = '{"decision": 1, "reason": "x"}'
    await check_message(ws.id, ws.channel_id, message_id, ws.owner_id)
    assert ai.prompts == []


async def test_unrelated_messages_and_disabled_alerts_cost_nothing(
    client, session, seeded_workspace, auth_headers, ai
):
    ws = seeded_workspace
    await _key(session, ws)
    await _decision(session, ws, ws.channel_id)
    unrelated = await _message(session, ws, "Lunch is at noon today everyone")
    await check_message(ws.id, ws.channel_id, unrelated, ws.member_id)
    changed = await client.patch(
        f"/workspaces/{ws.id}/settings",
        json={"decision_alerts": False},
        headers=auth_headers(ws.owner_id),
    )
    assert changed.json()["settings"]["decision_alerts"] is False
    related = await _message(session, ws, "Let's drop Redis and use polling")
    await check_message(ws.id, ws.channel_id, related, ws.member_id)
    assert ai.prompts == []


async def test_deleting_a_decision_forgets_it(client, session, seeded_workspace, auth_headers):
    ws = seeded_workspace
    decision_id = await _decision(session, ws, ws.channel_id)
    await set_request_context(session, user_id=ws.owner_id, workspace_id=ws.id)
    session.add(
        MemoryItem(
            workspace_id=ws.id,
            source_type="decision",
            source_id=decision_id,
            scope_type="channel",
            scope_id=ws.channel_id,
            content="Decision: Use Redis",
            embedding_model="m",
        )
    )
    await session.commit()
    url = f"/channels/{ws.channel_id}/decisions/{decision_id}"
    assert (await client.delete(url, headers=auth_headers(ws.member_id))).status_code == 403
    assert (await client.delete(url, headers=auth_headers(ws.owner_id))).status_code == 204
    async with SessionLocal() as check:
        await set_request_context(check, user_id=ws.owner_id, workspace_id=ws.id)
        assert (await check.scalars(MemoryItem.__table__.select())).all() == []


async def _remember(session, ws, channel_id, content):
    from app.core.config import get_settings

    await set_request_context(session, user_id=ws.owner_id, workspace_id=ws.id)
    session.add(
        MemoryItem(
            workspace_id=ws.id,
            source_type="message",
            source_id=uuid.uuid4(),
            scope_type="channel",
            scope_id=channel_id,
            content=content,
            embedding_model=get_settings().gemini_embedding_model,
        )
    )
    await session.commit()


async def test_channel_answers_skip_restricted_channels_and_can_be_explained(
    client, session, seeded_workspace, auth_headers, ai, monkeypatch
):
    ws = seeded_workspace

    async def no_embedding(*args, **kwargs):
        raise ProviderError("fatal", "offline")

    monkeypatch.setattr("app.services.memory.embed_texts", no_embedding)
    await _key(session, ws)
    leads = await _restricted(session, ws)
    await _remember(session, ws, ws.channel_id, "redis is used for pubsub")
    await _remember(session, ws, leads, "redis budget is secret")
    question = await _message(session, ws, "@agent redis", author_id=ws.owner_id)
    ai.reply = "Pubsub [S1]."
    await run_agent_job(
        AgentJob(
            workspace_id=ws.id,
            scope_type="channel",
            scope_id=ws.channel_id,
            message_id=question,
            asker_id=ws.owner_id,
        )
    )
    # The owner may read #leads, but everyone in #general reads this answer.
    assert "secret" not in ai.prompts[0]

    member = auth_headers(ws.member_id)
    messages = (await client.get(f"/channels/{ws.channel_id}/messages", headers=member)).json()
    answer = next(item for item in messages if item["author_type"] == "agent")
    shown = await client.get(f"/messages/{answer['id']}/explanation", headers=member)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["recorded"] and body["audience"] == "public_channel"
    assert [(item["id"], item["used"]) for item in body["sources"]] == [("S1", True)]
    asked = await client.get(f"/messages/{question}/explanation", headers=member)
    assert asked.status_code == 404


async def test_catch_up_uses_ai_or_plain_facts(
    client, session, seeded_workspace, auth_headers, ai
):
    ws = seeded_workspace
    url = f"/channels/{ws.channel_id}/catch-up"
    member = auth_headers(ws.member_id)
    assert (await client.post(url, headers=member)).json()["source_count"] == 0
    message_id = await _message(session, ws, "We shipped the API")
    plain = (await client.post(url, headers=member)).json()
    assert plain["written_by_ai"] is False and "We shipped the API" in plain["body"]

    await _key(session, ws)
    ai.reply = "**What happened**\n- The API shipped [S1] [S9]"
    result = (await client.post(f"{url}?days=1", headers=member)).json()
    assert result["written_by_ai"] is True
    assert result["body"] == "**What happened**\n- The API shipped [S1]"
    assert [item["source_id"] for item in result["citations"]] == [str(message_id)]

    leads = await _restricted(session, ws)
    assert (await client.post(f"/channels/{leads}/catch-up", headers=member)).status_code == 404


async def test_memory_map_only_shows_visible_channels(
    client, session, seeded_workspace, auth_headers
):
    ws = seeded_workspace
    leads = await _restricted(session, ws)
    await _message(session, ws, "hi")
    await _message(session, ws, "secret", channel_id=leads, author_id=ws.owner_id)
    shown = await _decision(session, ws, ws.channel_id)
    hidden = await _decision(session, ws, leads, title="Hire two people")
    url = f"/workspaces/{ws.id}/memory-map"
    member = (await client.get(url, headers=auth_headers(ws.member_id))).json()
    ids = {node["id"] for node in member["nodes"]}
    assert {f"channel:{ws.channel_id}", f"decision:{shown}", f"person:{ws.member_id}"} <= ids
    assert not {f"channel:{leads}", f"decision:{hidden}"} & ids
    owner = (await client.get(url, headers=auth_headers(ws.owner_id))).json()
    assert f"decision:{hidden}" in {node["id"] for node in owner["nodes"]}


async def test_voice_note_transcription(
    client, session, seeded_workspace, auth_headers, monkeypatch
):
    ws = seeded_workspace
    url = f"/workspaces/{ws.id}/transcriptions"
    member = auth_headers(ws.member_id)
    assert (await client.post(url, content=b"nope", headers=member)).status_code == 422
    no_key = await client.post(url, content=WAV, headers=member)
    assert no_key.status_code == 422 and "key" in no_key.json()["detail"]
    await _key(session, ws)

    async def fake(self, audio):
        assert audio == WAV
        return "Ship it on Friday"

    monkeypatch.setattr("app.services.providers.gemini.GeminiProvider.transcribe", fake)
    done = await client.post(url, content=WAV, headers=member)
    assert done.json() == {"text": "Ship it on Friday"}


async def test_thread_can_include_its_first_message(
    client, session, seeded_workspace, auth_headers
):
    ws = seeded_workspace
    member = auth_headers(ws.member_id)
    url = f"/channels/{ws.channel_id}/messages"
    root = (await client.post(url, json={"body": "root"}, headers=member)).json()["id"]
    await client.post(url, json={"body": "reply", "thread_root_id": root}, headers=member)
    rows = await client.get(f"{url}?thread_root_id={root}&include_root=true", headers=member)
    assert [row["body"] for row in rows.json()] == ["root", "reply"]
