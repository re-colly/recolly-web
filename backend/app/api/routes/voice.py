from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, require_workspace_role
from app.core.db import get_session
from app.services.providers.base import NoProviderKeyError, ProviderError
from app.services.voice import transcribe

router = APIRouter(tags=["voice"])

MAX_BYTES = 8 * 1024 * 1024  # about four minutes of the 16 kHz mono audio the web app sends


class TranscriptOut(BaseModel):
    text: str


@router.post("/workspaces/{workspace_id}/transcriptions", response_model=TranscriptOut)
async def create(
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_role()),
    session: AsyncSession = Depends(get_session),
) -> TranscriptOut:
    """The request body is a WAV file. The caller posts the text as a normal message."""
    audio = bytearray()
    async for chunk in request.stream():
        audio += chunk
        if len(audio) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="this recording is too long")
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="send a WAV recording"
        )
    try:
        text = await transcribe(
            session, workspace_id=ctx.workspace_id, user_id=ctx.user.id, audio=bytes(audio)
        )
    except NoProviderKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    except ProviderError as exc:
        code = 429 if exc.kind == "rate_limited" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc)) from None
    await session.commit()
    return TranscriptOut(text=text)
