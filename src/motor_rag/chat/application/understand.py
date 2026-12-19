"""Completar una pregunta de seguimiento antes de buscarla (ADR 0023)."""

from collections.abc import Sequence
from uuid import UUID

from motor_rag.ai.api import (
    AIError,
    CallLedger,
    ChatProvider,
    ChatRequest,
    Purpose,
    Usage,
    worst_case,
)
from motor_rag.chat.domain.follow_up import clean_rewrite, joined, looks_like_follow_up
from motor_rag.chat.domain.prompts import REWRITE, rewrite_request

MAX_TOKENS = 400
TIMEOUT_SECONDS = 10


def understand(
    user_id: UUID,
    question: str,
    previous: Sequence[str],
    *,
    provider: ChatProvider,
    ledger: CallLedger,
) -> str:
    """La pregunta con la que conviene buscar. Es la misma si ya se entiende sola.

    Si el modelo no responde o se acabó la cuota, se junta con la anterior.
    """
    if not previous or not looks_like_follow_up(question):
        return question
    request = ChatRequest(
        REWRITE.system,
        rewrite_request(previous, question),
        max_tokens=MAX_TOKENS,
        temperature=0.0,
        timeout=TIMEOUT_SECONDS,
    )
    usage = Usage()
    try:
        call = ledger.reserve(
            user_id, Purpose.REWRITE, provider.model, worst_case(provider.model, request)
        )
    except AIError:
        return joined(previous, question)
    try:
        stream = provider.stream(request)
        try:
            text = "".join(stream)
        finally:
            stream.close()
            usage = stream.usage
    except AIError:
        return joined(previous, question)
    finally:
        ledger.settle(call, usage)
    return clean_rewrite(text) or joined(previous, question)
