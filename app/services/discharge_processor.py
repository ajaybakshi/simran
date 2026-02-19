"""Discharge summary processor — orchestrates OCR → parse → translate → PDF → audio → send."""

import asyncio
import logging
import time
from datetime import datetime
from pathlib import Path

from pywa import WhatsApp
from sqlalchemy import select

from app.clients.sarvam import SarvamClient
from app.clients.whatsapp import get_storage_path, send_text, send_document, send_audio
from app.config import get_settings
from app.database import async_session
from app.models.db_models import Hospital, Patient, DischargeSummary, DSStatus
from app.services.audio_generator import generate_audio_files
from app.services.document_parser import parse_document
from app.services.pdf_generator import generate_pdf
from app.services.translator import translate_and_review

logger = logging.getLogger(__name__)
settings = get_settings()


async def _get_or_create_patient(phone: str, hospital_id: int) -> tuple[Patient, int]:
    """Find or create a patient by phone number."""
    async with async_session() as db:
        result = await db.execute(
            select(Patient).where(
                Patient.phone_number == phone,
                Patient.hospital_id == hospital_id,
            )
        )
        patient = result.scalar_one_or_none()
        if not patient:
            patient = Patient(
                hospital_id=hospital_id,
                phone_number=phone,
                preferred_language=settings.default_language,
            )
            db.add(patient)
            await db.commit()
            await db.refresh(patient)
        return patient, patient.id


async def _get_default_hospital() -> Hospital | None:
    """Get the first hospital (for pilot, there's only one)."""
    async with async_session() as db:
        result = await db.execute(select(Hospital).limit(1))
        return result.scalar_one_or_none()


async def process_discharge_summary(
    wa: WhatsApp,
    phone: str,
    file_bytes: bytes,
    filename: str,
    target_language: str | None = None,
):
    """Full pipeline: process a discharge summary sent via WhatsApp.

    Called from webhook handler when patient/family sends a document or image.
    """
    t0 = time.time()

    # Get hospital (pilot: default hospital)
    hospital = await _get_default_hospital()
    if not hospital:
        await send_text(wa, phone, "System not configured. Please contact hospital staff.")
        return

    hospital_code = hospital.code

    # Get or create patient
    patient, patient_id = await _get_or_create_patient(phone, hospital.id)
    language = target_language or patient.preferred_language or settings.default_language

    # Create DS record
    async with async_session() as db:
        ds = DischargeSummary(
            hospital_id=hospital.id,
            patient_id=patient_id,
            target_language=language,
            status=DSStatus.DOWNLOADING,
        )
        db.add(ds)
        await db.commit()
        await db.refresh(ds)
        ds_id = ds.id

    try:
        # Get HTTP session from the app
        import app.main as main_module
        sarvam = SarvamClient(main_module.http_session)

        # Save original file
        storage = get_storage_path(hospital_code, f"ds/{ds_id}")
        original_path = str(storage / filename)
        with open(original_path, "wb") as f:
            f.write(file_bytes)

        await _update_ds_status(ds_id, DSStatus.OCR_IN_PROGRESS, original_file_path=original_path)

        # Step 1: OCR + Parse
        parsed = await parse_document(sarvam, file_bytes, filename, http_session=main_module.http_session)
        await _update_ds_status(
            ds_id, DSStatus.TRANSLATING,
            raw_extracted_text=parsed.raw_text,
            parsed_sections=parsed.model_dump(),
        )

        # Step 2: Translate + Review
        await _update_ds_status(ds_id, DSStatus.REVIEWING)
        translated, review = await translate_and_review(
            sarvam, parsed, language, http_session=main_module.http_session
        )
        await _update_ds_status(
            ds_id, DSStatus.GENERATING_PDF,
            translated_sections=translated.model_dump(),
            review_result=review.model_dump(),
        )

        # Step 3: Generate PDF + Audio (in parallel)
        pdf_path = str(storage / "translated.pdf")
        diagnosis_audio_path = str(storage / "diagnosis.mp3")
        advice_audio_path = str(storage / "advice.mp3")

        pdf_path, (diag_audio, adv_audio) = await asyncio.gather(
            asyncio.to_thread(generate_pdf, translated, parsed, pdf_path, hospital.name),
            generate_audio_files(sarvam, translated, diagnosis_audio_path, advice_audio_path, parsed),
        )

        await _update_ds_status(
            ds_id, DSStatus.SENDING,
            translated_pdf_path=pdf_path,
            audio_diagnosis_path=diag_audio,
            audio_advice_path=adv_audio,
        )

        # Step 4: Send results via WhatsApp
        lang_name = "ਪੰਜਾਬੀ" if language == "pa-IN" else "हिन्दी"
        await send_document(
            wa, phone, pdf_path,
            filename=f"discharge_summary_{lang_name}.pdf",
            caption=f"Your translated discharge summary ({lang_name})"
        )

        if diag_audio:
            await send_audio(wa, phone, diag_audio)

        if adv_audio:
            await send_audio(wa, phone, adv_audio)

        await send_text(
            wa, phone,
            f"Here are your translated discharge instructions.\n\n"
            f"Feel free to ask me any questions about your instructions — "
            f"just type your question or send a voice note!"
        )

        duration = time.time() - t0
        await _update_ds_status(
            ds_id, DSStatus.COMPLETED,
            processing_duration_seconds=duration,
            completed_at=datetime.utcnow(),
        )
        logger.info(f"DS {ds_id} completed in {duration:.1f}s")

    except Exception as e:
        logger.exception(f"DS processing failed for {phone}")
        await _update_ds_status(ds_id, DSStatus.FAILED)
        await send_text(wa, phone, "Something went wrong processing your document. Please try again or contact hospital staff.")


async def process_discharge_summary_admin(
    ds_id: int,
    patient_phone: str,
    file_bytes: bytes,
    filename: str,
    target_language: str,
):
    """Process a DS uploaded via admin API. Sends results to patient via WhatsApp."""
    t0 = time.time()

    try:
        import app.main as main_module
        wa = main_module.app.state.wa
        sarvam = SarvamClient(main_module.http_session)

        # Get DS and hospital info
        async with async_session() as db:
            result = await db.execute(select(DischargeSummary).where(DischargeSummary.id == ds_id))
            ds = result.scalar_one()
            result = await db.execute(select(Hospital).where(Hospital.id == ds.hospital_id))
            hospital = result.scalar_one()

        hospital_code = hospital.code
        storage = get_storage_path(hospital_code, f"ds/{ds_id}")

        # Save original
        original_path = str(storage / filename)
        with open(original_path, "wb") as f:
            f.write(file_bytes)

        await _update_ds_status(ds_id, DSStatus.OCR_IN_PROGRESS, original_file_path=original_path)

        # Notify patient
        await send_text(wa, patient_phone, "Your hospital has sent your discharge summary. Translating now...")

        # OCR + Parse
        parsed = await parse_document(sarvam, file_bytes, filename, http_session=main_module.http_session)
        await _update_ds_status(
            ds_id, DSStatus.TRANSLATING,
            raw_extracted_text=parsed.raw_text,
            parsed_sections=parsed.model_dump(),
        )

        # Translate + Review
        await _update_ds_status(ds_id, DSStatus.REVIEWING)
        translated, review = await translate_and_review(
            sarvam, parsed, target_language, http_session=main_module.http_session
        )
        await _update_ds_status(
            ds_id, DSStatus.GENERATING_PDF,
            translated_sections=translated.model_dump(),
            review_result=review.model_dump(),
        )

        # PDF + Audio (parallel)
        pdf_path = str(storage / "translated.pdf")
        diagnosis_audio_path = str(storage / "diagnosis.mp3")
        advice_audio_path = str(storage / "advice.mp3")

        pdf_path, (diag_audio, adv_audio) = await asyncio.gather(
            asyncio.to_thread(generate_pdf, translated, parsed, pdf_path, hospital.name),
            generate_audio_files(sarvam, translated, diagnosis_audio_path, advice_audio_path, parsed),
        )

        await _update_ds_status(
            ds_id, DSStatus.SENDING,
            translated_pdf_path=pdf_path,
            audio_diagnosis_path=diag_audio,
            audio_advice_path=adv_audio,
        )

        # Send via WhatsApp
        lang_name = "ਪੰਜਾਬੀ" if target_language == "pa-IN" else "हिन्दी"
        await send_document(
            wa, patient_phone, pdf_path,
            filename=f"discharge_summary_{lang_name}.pdf",
            caption=f"Your translated discharge summary ({lang_name})"
        )

        if diag_audio:
            await send_audio(wa, patient_phone, diag_audio)
        if adv_audio:
            await send_audio(wa, patient_phone, adv_audio)

        await send_text(
            wa, patient_phone,
            f"Here are your translated discharge instructions.\n\n"
            f"Feel free to ask me any questions — type or send a voice note!"
        )

        duration = time.time() - t0
        await _update_ds_status(
            ds_id, DSStatus.COMPLETED,
            processing_duration_seconds=duration,
            completed_at=datetime.utcnow(),
        )
        logger.info(f"Admin DS {ds_id} completed in {duration:.1f}s")

    except Exception as e:
        logger.exception(f"Admin DS processing failed: {ds_id}")
        await _update_ds_status(ds_id, DSStatus.FAILED)


async def resend_latest(wa: WhatsApp, phone: str):
    """Resend the most recent translated materials to a patient."""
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
        ds = result.scalar_one_or_none()

    if not ds:
        await send_text(wa, phone, "No previous discharge summary found. Please send a new one.")
        return

    if ds.translated_pdf_path:
        lang_name = "ਪੰਜਾਬੀ" if ds.target_language == "pa-IN" else "हिन्दी"
        await send_document(wa, phone, ds.translated_pdf_path, f"discharge_summary_{lang_name}.pdf")
    if ds.audio_diagnosis_path:
        await send_audio(wa, phone, ds.audio_diagnosis_path)
    if ds.audio_advice_path:
        await send_audio(wa, phone, ds.audio_advice_path)

    await send_text(wa, phone, "Here are your translated materials again. Ask me if you have questions!")


async def _update_ds_status(ds_id: int, status: DSStatus, **kwargs):
    """Update discharge summary status and optional fields."""
    async with async_session() as db:
        result = await db.execute(select(DischargeSummary).where(DischargeSummary.id == ds_id))
        ds = result.scalar_one()
        ds.status = status
        for key, value in kwargs.items():
            setattr(ds, key, value)
        await db.commit()
