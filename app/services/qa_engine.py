"""Q&A engine — interactive Q&A with context retrieval, guardrails, and voice support."""

import logging
from datetime import datetime, timedelta

from pywa import WhatsApp

from app.clients.sarvam import SarvamClient
from app.clients.whatsapp import send_text, send_audio
from app.config import get_settings
from app.models.db_models import MessageDirection, MessageType
from app.prompts.system_prompt import SIMRAN_SYSTEM_PROMPT, SIMRAN_CONTEXT_TEMPLATE
from app.services.conversation import (
    get_patient_by_phone, get_latest_ds, get_or_create_conversation,
    save_message, get_conversation_history,
)
from app.services.guardrails import check_input, check_output

logger = logging.getLogger(__name__)
settings = get_settings()


def _get_sarvam() -> SarvamClient:
    import app.main as main_module
    return SarvamClient(main_module.http_session)


async def handle_text_question(wa: WhatsApp, phone: str, text: str):
    """Handle a text Q&A question from a patient."""
    sarvam = _get_sarvam()

    # Find patient and their discharge summary
    patient = await get_patient_by_phone(phone)
    if not patient:
        await send_text(wa, phone, "Please send your discharge summary first, then I can answer questions about it.")
        return

    ds = await get_latest_ds(phone)
    if not ds:
        await send_text(wa, phone, "I don't have a discharge summary for you yet. Please send it as a photo or PDF.")
        return

    language = patient.preferred_language or settings.default_language

    # Check DS staleness
    if ds.created_at < datetime.utcnow() - timedelta(days=settings.ds_expiry_days):
        await send_text(
            wa, phone,
            f"Your discharge summary is from {ds.created_at.strftime('%d/%m/%Y')}. "
            "Please follow up with your doctor for current advice."
        )
        return

    # Get/create conversation
    conv = await get_or_create_conversation(patient.id, ds.id, language)

    # Save incoming message
    await save_message(conv.id, MessageDirection.IN, text_content=text)

    # Detect language if not English
    detected_lang = language
    try:
        detected_lang = await sarvam.detect_language(text)
    except Exception:
        pass

    # Translate to English for guardrails (if needed)
    english_text = text
    if detected_lang != "en-IN":
        try:
            english_text = await sarvam.translate(text, source_language=detected_lang, target_language="en-IN")
        except Exception:
            english_text = text

    # Layer 1: Input guardrails
    guardrail = await check_input(english_text, sarvam, language)
    if not guardrail.passed:
        # Translate response if needed
        response = guardrail.response
        if detected_lang != "en-IN" and language != "en-IN":
            try:
                response = await sarvam.translate(response, source_language="en-IN", target_language=language)
            except Exception:
                pass

        await save_message(
            conv.id, MessageDirection.OUT, text_content=response,
            guardrail_triggered=True, guardrail_reason=guardrail.reason,
        )
        await send_text(wa, phone, response)
        return

    # Build context from discharge summary
    sections = ds.translated_sections or ds.parsed_sections or {}
    context = SIMRAN_CONTEXT_TEMPLATE.format(
        patient_name=sections.get("patient_name", "N/A"),
        diagnosis=sections.get("diagnosis", "N/A"),
        clinical_course=sections.get("clinical_course", "N/A"),
        treatment_given=sections.get("treatment_given", "N/A"),
        medications=sections.get("medications_on_discharge", "N/A"),
        discharge_advice=sections.get("discharge_advice", "N/A"),
        follow_up=sections.get("follow_up", "N/A"),
        emergency_instructions=sections.get("emergency_instructions", "N/A"),
    )

    # Build messages with history
    history = await get_conversation_history(conv.id)
    messages = [
        {"role": "system", "content": SIMRAN_SYSTEM_PROMPT + "\n\n" + context},
        *history,
        {"role": "user", "content": text},
    ]

    # Layer 2: Constrained generation
    response = await sarvam.chat(messages, temperature=0.3, max_tokens=500)

    # Layer 3: Output guardrails
    output_check = check_output(response, language)
    if not output_check.passed:
        response = output_check.response
        await save_message(
            conv.id, MessageDirection.OUT, text_content=response,
            guardrail_triggered=True, guardrail_reason=output_check.reason,
        )
        await send_text(wa, phone, response)
        return

    # Translate response to patient's language if needed
    if language != "en-IN":
        try:
            response = await sarvam.translate(response, source_language="en-IN", target_language=language)
        except Exception:
            pass  # Send English if translation fails

    # Save and send
    await save_message(conv.id, MessageDirection.OUT, text_content=response)
    await send_text(wa, phone, response)


async def handle_voice_question(wa: WhatsApp, phone: str, audio_bytes: bytes):
    """Handle a voice Q&A question — STT → text pipeline → TTS."""
    sarvam = _get_sarvam()

    # Step 1: STT
    try:
        stt_result = await sarvam.speech_to_text(audio_bytes, language="unknown")
        transcript = stt_result["transcript"]
        detected_lang = stt_result["language_code"]
    except Exception as e:
        logger.error(f"STT failed: {e}")
        await send_text(wa, phone, "Could not understand your voice note. Please try again or type your question.")
        return

    if not transcript.strip():
        await send_text(wa, phone, "Could not understand your voice note. Please try again or type your question.")
        return

    logger.info(f"Voice transcript from {phone}: '{transcript[:80]}' (lang: {detected_lang})")

    # Find patient
    patient = await get_patient_by_phone(phone)
    if not patient:
        await send_text(wa, phone, "Please send your discharge summary first.")
        return

    ds = await get_latest_ds(phone)
    if not ds:
        await send_text(wa, phone, "I don't have a discharge summary for you yet. Please send it as a photo or PDF.")
        return

    language = detected_lang or patient.preferred_language or settings.default_language

    # Get/create conversation
    conv = await get_or_create_conversation(patient.id, ds.id, language)

    # Save incoming voice message
    await save_message(
        conv.id, MessageDirection.IN, transcription=transcript,
        message_type=MessageType.VOICE, detected_language=detected_lang,
    )

    # Translate to English for guardrails
    english_text = transcript
    if detected_lang != "en-IN":
        try:
            english_text = await sarvam.translate(transcript, source_language=detected_lang, target_language="en-IN")
        except Exception:
            english_text = transcript

    # Input guardrails
    guardrail = await check_input(english_text, sarvam, language)
    if not guardrail.passed:
        response = guardrail.response
        if language != "en-IN":
            try:
                response = await sarvam.translate(response, source_language="en-IN", target_language=language)
            except Exception:
                pass

        await save_message(
            conv.id, MessageDirection.OUT, text_content=response,
            guardrail_triggered=True, guardrail_reason=guardrail.reason,
        )

        # Send text + audio response
        await send_text(wa, phone, response)
        try:
            audio_response = await sarvam.text_to_speech(response, language)
            import tempfile, os
            tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
            tmp.write(audio_response)
            tmp.close()
            await send_audio(wa, phone, tmp.name)
            os.unlink(tmp.name)
        except Exception:
            pass
        return

    # Build context
    sections = ds.translated_sections or ds.parsed_sections or {}
    context = SIMRAN_CONTEXT_TEMPLATE.format(
        patient_name=sections.get("patient_name", "N/A"),
        diagnosis=sections.get("diagnosis", "N/A"),
        clinical_course=sections.get("clinical_course", "N/A"),
        treatment_given=sections.get("treatment_given", "N/A"),
        medications=sections.get("medications_on_discharge", "N/A"),
        discharge_advice=sections.get("discharge_advice", "N/A"),
        follow_up=sections.get("follow_up", "N/A"),
        emergency_instructions=sections.get("emergency_instructions", "N/A"),
    )

    history = await get_conversation_history(conv.id)
    messages = [
        {"role": "system", "content": SIMRAN_SYSTEM_PROMPT + "\n\n" + context},
        *history,
        {"role": "user", "content": transcript},
    ]

    response = await sarvam.chat(messages, temperature=0.3, max_tokens=500)

    # Output guardrails
    output_check = check_output(response, language)
    if not output_check.passed:
        response = output_check.response

    # Translate to patient's language
    if language != "en-IN":
        try:
            response = await sarvam.translate(response, source_language="en-IN", target_language=language)
        except Exception:
            pass

    # Save response
    guardrail_triggered = not output_check.passed
    await save_message(
        conv.id, MessageDirection.OUT, text_content=response,
        guardrail_triggered=guardrail_triggered,
        guardrail_reason=output_check.reason if guardrail_triggered else None,
    )

    # Send text transcript + audio
    await send_text(wa, phone, response)

    try:
        audio_response = await sarvam.text_to_speech(response, language)
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp.write(audio_response)
        tmp.close()
        await send_audio(wa, phone, tmp.name)
        os.unlink(tmp.name)
    except Exception as e:
        logger.warning(f"TTS for voice response failed: {e}")
