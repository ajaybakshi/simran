"""SQLAlchemy database models."""

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, JSON, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class DSStatus(str, enum.Enum):
    RECEIVED = "received"
    DOWNLOADING = "downloading"
    OCR_IN_PROGRESS = "ocr_in_progress"
    PARSING = "parsing"
    TRANSLATING = "translating"
    REVIEWING = "reviewing"       # Between TRANSLATING and GENERATING_PDF
    GENERATING_PDF = "generating_pdf"
    GENERATING_AUDIO = "generating_audio"
    SENDING = "sending"
    COMPLETED = "completed"
    FAILED = "failed"


class MessageDirection(str, enum.Enum):
    IN = "in"
    OUT = "out"


class MessageType(str, enum.Enum):
    TEXT = "text"
    VOICE = "voice"
    DOCUMENT = "document"
    IMAGE = "image"


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    whatsapp_phone_id: Mapped[str | None] = mapped_column(String(50))
    default_language: Mapped[str] = mapped_column(String(10), default="pa-IN")
    supported_languages: Mapped[dict | None] = mapped_column(JSON, default=lambda: ["pa-IN", "hi-IN"])
    settings: Mapped[dict | None] = mapped_column(JSON)
    logo_path: Mapped[str | None] = mapped_column(String(500))
    escalation_phone: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    patients: Mapped[list["Patient"]] = relationship(back_populates="hospital")
    discharge_summaries: Mapped[list["DischargeSummary"]] = relationship(back_populates="hospital")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    phone_number: Mapped[str] = mapped_column(String(20), index=True)  # E.164
    name: Mapped[str | None] = mapped_column(String(255))
    preferred_language: Mapped[str] = mapped_column(String(10), default="pa-IN")
    consent_given: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_timestamp: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    hospital: Mapped["Hospital"] = relationship(back_populates="patients")
    discharge_summaries: Mapped[list["DischargeSummary"]] = relationship(back_populates="patient")
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="patient")


class DischargeSummary(Base):
    __tablename__ = "discharge_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    original_file_path: Mapped[str | None] = mapped_column(String(500))
    raw_extracted_text: Mapped[str | None] = mapped_column(Text)
    parsed_sections: Mapped[dict | None] = mapped_column(JSON)
    translated_sections: Mapped[dict | None] = mapped_column(JSON)
    target_language: Mapped[str] = mapped_column(String(10), default="pa-IN")
    translated_pdf_path: Mapped[str | None] = mapped_column(String(500))
    audio_diagnosis_path: Mapped[str | None] = mapped_column(String(500))
    audio_advice_path: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[DSStatus] = mapped_column(Enum(DSStatus), default=DSStatus.RECEIVED)
    review_result: Mapped[dict | None] = mapped_column(JSON)
    processing_duration_seconds: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)

    hospital: Mapped["Hospital"] = relationship(back_populates="discharge_summaries")
    patient: Mapped["Patient"] = relationship(back_populates="discharge_summaries")
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="discharge_summary")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    discharge_summary_id: Mapped[int] = mapped_column(ForeignKey("discharge_summaries.id"))
    language: Mapped[str] = mapped_column(String(10), default="pa-IN")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_message_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    patient: Mapped["Patient"] = relationship(back_populates="conversations")
    discharge_summary: Mapped["DischargeSummary"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    direction: Mapped[MessageDirection] = mapped_column(Enum(MessageDirection))
    message_type: Mapped[MessageType] = mapped_column(Enum(MessageType), default=MessageType.TEXT)
    text_content: Mapped[str | None] = mapped_column(Text)
    transcription: Mapped[str | None] = mapped_column(Text)
    detected_language: Mapped[str | None] = mapped_column(String(10))
    guardrail_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")
