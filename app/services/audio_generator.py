"""Audio generator — 2 TTS audio files (diagnosis + advice)."""

import logging

from app.clients.sarvam import SarvamClient
from app.models.schemas import ParsedDS, TranslatedDS

logger = logging.getLogger(__name__)

# Intro templates per language
_INTROS = {
    "pa-IN": {
        "greeting": "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ।",
        "i_am": "ਮੈਂ ਸਿਮਰਨ ਹਾਂ।",
        "prefix_male": "ਸ਼੍ਰੀਮਾਨ",
        "prefix_female": "ਸ਼੍ਰੀਮਤੀ",
        "diagnosis": "ਇਹ ਰਿਕਾਰਡਿੰਗ {prefix} {name} ਦੇ ਡਿਸਚਾਰਜ ਸਾਰਾਂਸ਼ ਦਾ ਵੇਰਵਾ ਦੇਣ ਲਈ ਹੈ, ਜੋ {date} ਨੂੰ ਘਰ ਗਏ ਸਨ।",
        "advice": "ਇਹ ਰਿਕਾਰਡਿੰਗ {prefix} {name} ਦੀ ਛੁੱਟੀ ਤੋਂ ਬਾਅਦ ਦੀ ਸਲਾਹ ਬਾਰੇ ਹੈ, ਜੋ {date} ਨੂੰ ਘਰ ਗਏ ਸਨ।",
    },
    "hi-IN": {
        "greeting": "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ।",
        "i_am": "मैं सिमरन हूँ।",
        "prefix_male": "श्रीमान",
        "prefix_female": "श्रीमती",
        "diagnosis": "यह रिकॉर्डिंग {prefix} {name} के अस्पताल से छुट्टी के सारांश का वर्णन करने के लिए है, जिन्हें {date} को छुट्टी दी गई।",
        "advice": "यह रिकॉर्डिंग {prefix} {name} की छुट्टी के बाद की सलाह के बारे में है, जिन्हें {date} को छुट्टी दी गई।",
    },
}


def _build_intro(parsed: ParsedDS, language: str, audio_type: str) -> str:
    """Build the spoken intro for an audio file."""
    tmpl = _INTROS.get(language, _INTROS["hi-IN"])

    is_female = "f" in (parsed.gender or "").lower()
    prefix = tmpl["prefix_female"] if is_female else tmpl["prefix_male"]
    name = parsed.patient_name or ""
    date = parsed.discharge_date or ""

    description = tmpl[audio_type].format(prefix=prefix, name=name, date=date)
    return f"{tmpl['greeting']}\n{tmpl['i_am']}\n{description}"


async def generate_audio_files(
    sarvam: SarvamClient,
    translated: TranslatedDS,
    diagnosis_path: str,
    advice_path: str,
    parsed: ParsedDS | None = None,
) -> tuple[str, str]:
    """Generate 2 audio files from translated sections.

    Audio 1: Diagnosis + clinical course (what happened)
    Audio 2: Discharge advice + medications + follow-up (what to do)

    Returns (diagnosis_audio_path, advice_audio_path).
    """
    language = translated.language

    # Audio 1: Diagnosis summary
    diagnosis_parts = []
    if parsed:
        diagnosis_parts.append(_build_intro(parsed, language, "diagnosis"))
    if translated.diagnosis:
        diagnosis_parts.append(translated.diagnosis)
    if translated.discharge_condition:
        diagnosis_parts.append(translated.discharge_condition)
    if translated.clinical_course:
        diagnosis_parts.append(translated.clinical_course)
    if translated.treatment_given:
        diagnosis_parts.append(translated.treatment_given)

    diagnosis_text = "\n\n".join(diagnosis_parts)

    # Audio 2: Advice summary
    advice_parts = []
    if parsed:
        advice_parts.append(_build_intro(parsed, language, "advice"))
    if translated.discharge_advice:
        advice_parts.append(translated.discharge_advice)
    if translated.medications_on_discharge:
        advice_parts.append(translated.medications_on_discharge)
    if translated.follow_up:
        advice_parts.append(translated.follow_up)
    if translated.emergency_instructions:
        advice_parts.append(translated.emergency_instructions)

    advice_text = "\n\n".join(advice_parts)

    # Generate audio
    if diagnosis_text.strip():
        logger.info(f"Generating diagnosis audio ({len(diagnosis_text)} chars)")
        audio_bytes = await sarvam.text_to_speech_long(diagnosis_text, language)
        with open(diagnosis_path, "wb") as f:
            f.write(audio_bytes)
        logger.info(f"Diagnosis audio: {diagnosis_path} ({len(audio_bytes)} bytes)")
    else:
        logger.warning("No diagnosis text to generate audio for")
        diagnosis_path = ""

    if advice_text.strip():
        logger.info(f"Generating advice audio ({len(advice_text)} chars)")
        audio_bytes = await sarvam.text_to_speech_long(advice_text, language)
        with open(advice_path, "wb") as f:
            f.write(audio_bytes)
        logger.info(f"Advice audio: {advice_path} ({len(audio_bytes)} bytes)")
    else:
        logger.warning("No advice text to generate audio for")
        advice_path = ""

    return diagnosis_path, advice_path
