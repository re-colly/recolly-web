from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_current_user, require_workspace_role
from app.core.config import get_settings
from app.core.db import get_session, set_request_context
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.explain import ExplanationOut
from app.schemas.private_chat import (
    ConversationCreate,
    ConversationOut,
    PrivateMessageCreate,
    PrivateMessageOut,
    ShareCreate,
    ShareOut,
    SharePreviewCreate,
    SharePreviewMessage,
)
from app.services.channels import ChannelError
from app.services.events import publish_event
from app.services.explain import explain_private_message
from app.services.private_chat import (
    PrivateChatError,
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    list_messages,
    post_message,
)
from app.services.providers.base import NoProviderKeyError
from app.services.redaction import redact_secrets
from app.services.shares import ShareError, share_conversation, unshare
from app.services.workspaces import workspace_settings
from app.workers.queue import enqueue_agent_job, enqueue_share_index

router = APIRouter(tags=["private-chat"])


def _error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=getattr(exc, "status_code", 400),
        detail=getattr(exc, "detail", "error"),
    )


def _private_event(message) -> dict:
    return {
        "id": str(message.id),
        "workspace_id": str(message.workspace_id),
        "conversation_id": str(message.conversation_id),
        "role": message.role,
        "body": message.body,
        "citations": message.citations,
        "status": message.status,
        "created_at": message.created_at,
    }


@router.post(
    "/workspaces/{workspace_id}/private-conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create(
    payload: ConversationCreate,
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> ConversationOut:
    conversation = await create_conversation(
        session, workspace_id=ctx.workspace_id, user_id=ctx.user.id, title=payload.title
    )
    await session.commit()
    return ConversationOut.model_validate(conversation)


@router.get(
    "/workspaces/{workspace_id}/private-conversations",
    response_model=list[ConversationOut],
)
async def index(
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> list[ConversationOut]:
    conversations = await list_conversations(
        session, workspace_id=ctx.workspace_id, user_id=ctx.user.id
    )
    return [ConversationOut.model_validate(conversation) for conversation in conversations]


@router.delete(
    "/private-conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def destroy_conversation(
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        removed_messages = await delete_conversation(
            session, conversation_id=conversation_id, user_id=user.id
        )
    except PrivateChatError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    for workspace_id, channel_id, message_id in removed_messages:
        await publish_event(
            workspace_id,
            "channel",
            channel_id,
            {
                "type": "message.deleted",
                "message_id": str(message_id),
                "message": {
                    "id": str(message_id),
                    "workspace_id": str(workspace_id),
                    "channel_id": str(channel_id),
                },
            },
        )


@router.get(
    "/private-conversations/{conversation_id}/messages",
    response_model=list[PrivateMessageOut],
)
async def messages(
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[PrivateMessageOut]:
    try:
        await get_conversation(session, conversation_id=conversation_id, user_id=user.id)
        rows = await list_messages(session, conversation_id=conversation_id)
    except PrivateChatError as exc:
        raise _error(exc) from None
    return [PrivateMessageOut.model_validate(row) for row in rows]


@router.post(
    "/private-conversations/{conversation_id}/messages",
    response_model=PrivateMessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def send(
    conversation_id: UUID,
    payload: PrivateMessageCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PrivateMessageOut:
    try:
        conversation = await get_conversation(
            session, conversation_id=conversation_id, user_id=user.id
        )
        message = await post_message(
            session, conversation=conversation, user=user, body=payload.body
        )
    except PrivateChatError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()
    await publish_event(
        conversation.workspace_id,
        "private",
        conversation.id,
        {"type": "message.created", "message": _private_event(message)},
    )
    await enqueue_agent_job(
        workspace_id=conversation.workspace_id,
        scope_type="private",
        scope_id=conversation.id,
        message_id=message.id,
        asker_id=user.id,
    )
    return PrivateMessageOut.model_validate(message)


@router.post(
    "/private-conversations/{conversation_id}/share/preview",
    response_model=list[SharePreviewMessage],
)
async def share_preview(
    conversation_id: UUID,
    payload: SharePreviewCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[SharePreviewMessage]:
    """Show what sharing would copy, after redaction. Nothing is saved."""
    try:
        await get_conversation(session, conversation_id=conversation_id, user_id=user.id)
        rows = await list_messages(session, conversation_id=conversation_id)
    except PrivateChatError as exc:
        raise _error(exc) from None
    wanted = set(payload.message_ids)
    selected = [row for row in rows if row.id in wanted]
    if len(selected) != len(wanted):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="one or more messages were not found"
        )
    # Bodies are redacted when saved as well, so count every marker.
    bodies = [(row.id, redact_secrets(row.body).text) for row in selected]
    return [
        SharePreviewMessage(id=row_id, body=body, redactions=body.count("[REDACTED:"))
        for row_id, body in bodies
    ]


@router.post(
    "/private-conversations/{conversation_id}/share",
    response_model=ShareOut,
    status_code=status.HTTP_201_CREATED,
)
async def share(
    conversation_id: UUID,
    payload: ShareCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ShareOut:
    inline = get_settings().run_jobs_inline
    try:
        conversation = await get_conversation(
            session, conversation_id=conversation_id, user_id=user.id
        )
        target_scope_type = payload.target_scope_type
        target_scope_id = payload.target_scope_id
        if target_scope_type is None:
            await set_request_context(
                session, user_id=user.id, workspace_id=conversation.workspace_id
            )
            workspace = await session.get(Workspace, conversation.workspace_id)
            target_scope_type = (
                workspace_settings(workspace)["default_share_scope"]
                if workspace is not None
                else "channel"
            )
        if target_scope_id is None:
            if target_scope_type == "workspace":
                target_scope_id = conversation.workspace_id
            else:
                raise ShareError(422, "target_scope_id is required when sharing to a channel")
        share_row = await share_conversation(
            session,
            conversation=conversation,
            message_ids=payload.message_ids,
            target_scope_type=target_scope_type,
            target_scope_id=target_scope_id,
            shared_by=user.id,
            index_content=inline,
        )
    except (PrivateChatError, ShareError, ChannelError) as exc:
        await session.rollback()
        raise _error(exc) from None
    except NoProviderKeyError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    await session.commit()
    if not inline:
        await enqueue_share_index(share_id=share_row.id, shared_by=user.id)
    return ShareOut(
        id=share_row.id,
        source_conversation_id=share_row.source_conversation_id,
        target_scope_type=share_row.target_scope_type,
        target_scope_id=share_row.target_scope_id,
        copied_message_ids=share_row.copied_message_ids,
        created_at=share_row.created_at,
    )


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_share(
    share_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await unshare(session, share_id=share_id, user_id=user.id)
    except ShareError as exc:
        await session.rollback()
        raise _error(exc) from None
    await session.commit()


@router.get("/private-messages/{message_id}/explanation", response_model=ExplanationOut)
async def explanation(
    message_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ExplanationOut:
    try:
        return await explain_private_message(session, message_id=message_id, user_id=user.id)
    except PrivateChatError as exc:
        raise _error(exc) from None
