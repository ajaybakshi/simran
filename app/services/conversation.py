"""Session management, conversation history, language preferences."""

import logging
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models.db_models import (
    Patient, DischargeSummary, Conversation, Message,
    MessageDirection, MessageType, DSStatus,
)
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


async def get_patient_by_phone(phone: str) -> Patient | None:
    """Find a patient by phone number."""
    async with async_session() as db:
        result = await db.execute(select(Patient).where(Patient.phone_number == phone))
        return result.scalar_one_or_none()


async def get_latest_ds(phone: str) -> DischargeSummary | None:
    """Get the most recent completed discharge summary for a patient."""
    async with async_session() as db:
        result = await db.execute(
            select(DischargeSummary)
            .join(Patient)
            .where(
                Patient.phone_number == phone,
                DischargeSummary.status == DSStatus.COMPLETED,
            )
            .order_by(DischargeSummary.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()


async def get_or_create_conversation(
    patient_id: int,
    ds_id: int,
    language: str,
) -> Conversation:
    """Get active conversation or create a new one."""
    async with async_session() as db:
        result = await db.execute(
            select(Conversation).where(
                Conversation.patient_id == patient_id,
                Conversation.discharge_summary_id == ds_id,
                Conversation.is_active == True,
            )
        )
        conv = result.scalar_one_or_none()

        if not conv:
            conv = Conversation(
                patient_id=patient_id,
                discharge_summary_id=ds_id,
                language=language,
            )
            db.add(conv)
            await db.commit()
            await db.refresh(conv)

        return conv


async def save_message(
    conversation_id: int,
    direction: MessageDirection,
    text_content: str | None = None,
    message_type: MessageType = MessageType.TEXT,
    transcription: str | None = None,
    detected_language: str | None = None,
    guardrail_triggered: bool = False,
    guardrail_reason: str | None = None,
) -> Message:
    """Save a message to the conversation."""
    async with async_session() as db:
        msg = Message(
            conversation_id=conversation_id,
            direction=direction,
            message_type=message_type,
            text_content=text_content,
            transcription=transcription,
            detected_language=detected_language,
            guardrail_triggered=guardrail_triggered,
            guardrail_reason=guardrail_reason,
        )
        db.add(msg)

        # Update conversation last_message_at
        await db.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(last_message_at=datetime.utcnow())
        )

        await db.commit()
        await db.refresh(msg)
        return msg


async def get_conversation_history(conversation_id: int, limit: int | None = None) -> list[dict]:
    """Get recent messages for context window."""
    limit = limit or settings.qa_context_window
    async with async_session() as db:
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = result.scalars().all()

    # Reverse to chronological order
    messages = list(reversed(messages))

    history = []
    for msg in messages:
        role = "user" if msg.direction == MessageDirection.IN else "assistant"
        content = msg.text_content or msg.transcription or ""
        if content:
            history.append({"role": role, "content": content})

    return history


async def update_patient_language(phone: str, language: str):
    """Update a patient's preferred language."""
    async with async_session() as db:
        result = await db.execute(select(Patient).where(Patient.phone_number == phone))
        patient = result.scalar_one_or_none()
        if patient:
            patient.preferred_language = language
            await db.commit()
            logger.info(f"Updated language for {phone} to {language}")
