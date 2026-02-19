"""Translator — chunked translation with native script output."""

import asyncio
import logging
import re

from app.clients.sarvam import SarvamClient
from app.config import get_settings
from app.models.schemas import ParsedDS, ReviewResult, TranslatedDS
from app.prompts.translation_prompt import TRANSLATION_SYSTEM_PROMPT, TRANSLATION_USER_TEMPLATE

settings = get_settings()

_LANGUAGE_DISPLAY = {
    "pa-IN": "Punjabi (Gurmukhi script)",
    "hi-IN": "Hindi (Devanagari script)",
}


def _patient_context(parsed: ParsedDS) -> str:
    parts = []
    if parsed.patient_name:
        parts.append(f"Name: {parsed.patient_name}")
    if parsed.gender:
        parts.append(f"Gender: {parsed.gender}")
    if parsed.age:
        parts.append(f"Age: {parsed.age}")
    return ", ".join(parts) if parts else "Not specified"

logger = logging.getLogger(__name__)

# Sections to translate (in order)
TRANSLATABLE_SECTIONS = [
    "diagnosis",
    "discharge_condition",
    "clinical_course",
    "treatment_given",
    "medications_on_discharge",
    "discharge_advice",
    "follow_up",
    "emergency_instructions",
]

# ── Abbreviation protection ────────────────────────────────────────────────
# These terms are protected from translation with numbered placeholders.
# The Sarvam API strips/garbles abbreviations — protecting them preserves
# clinical accuracy (ICD codes, lab names, severity scores, disease acronyms).

# Explicit list of medical abbreviations to protect (matched as whole words)
_MEDICAL_ABBREVIATIONS = [
    # Lab values
    "HbA1c", "HbA", "Hb", "TLC", "WBC", "RBC", "PaO2", "PaCO2", "HCO3",
    "SpO2", "FSBS", "FBS", "PPBS", "RBS", "CRP", "PCT", "ESR", "ABG",
    "eGFR", "GFR", "INR", "ALT", "AST", "LDH", "ALP", "GGT", "SGOT",
    "SGPT", "TSH", "T3", "T4", "BUN", "LFT", "CBC", "BMI", "PSA",
    "Na", "Cl", "Ca", "Mg",
    # Clinical scores
    "CURB-65", "APACHE", "SOFA", "MEWS", "NEWS", "GCS", "PSI",
    # Disease/condition abbreviations
    "T2DM", "T1DM", "CAP", "HAP", "VAP", "COPD", "CAD", "CKD", "AKI",
    "UTI", "DVT", "PE", "MI", "CVA", "TIA", "HDU", "ICU", "CCU", "NICU",
    # Investigations / imaging
    "HRCT", "CXR", "ECG", "EEG", "USG", "MRI", "CT", "PA",
    # Dosing routes/frequencies
    "OPD", "ER", "ED",
]

# Sorted longest-first so HbA1c is matched before Hb
_ABBREVIATIONS_SORTED = sorted(_MEDICAL_ABBREVIATIONS, key=len, reverse=True)

# ICD-10 code pattern: letter + 2 digits + optional decimal (e.g. J18.9, K80.20)
_ICD_PATTERN = re.compile(r'\b[A-Z]\d{2}(?:\.\d+)?\b')

# Placeholder format — numeric markers unlikely to be modified by translation API
_PLACEHOLDER_RE = re.compile(r'#MED\d+#')


def _protect_terms(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Replace medical abbreviations and ICD codes with numbered placeholders.

    Returns (protected_text, mapping) where mapping is [(placeholder, original), ...].
    Placeholders are restored after translation by _restore_terms().
    """
    mapping: list[tuple[str, str]] = []

    def make_placeholder(term: str) -> str:
        key = f"#MED{len(mapping)}#"
        mapping.append((key, term))
        return key

    # Protect ICD codes first (e.g. J18.9, K80.20)
    text = _ICD_PATTERN.sub(lambda m: make_placeholder(m.group()), text)

    # Protect known medical abbreviations (word-boundary aware, longest first)
    for abbr in _ABBREVIATIONS_SORTED:
        text = re.sub(
            r'\b' + re.escape(abbr) + r'\b',
            lambda m: make_placeholder(m.group()),
            text,
        )

    return text, mapping


def _restore_terms(text: str, mapping: list[tuple[str, str]]) -> str:
    """Restore original abbreviations from placeholders."""
    for placeholder, original in mapping:
        text = text.replace(placeholder, original)
    return text


# ── Medical glossary ───────────────────────────────────────────────────────
# Post-translation corrections for known model errors:
# wrong word sense, leaked artefacts, meaning reversals, hallucinated content.

MEDICAL_GLOSSARY = {
    "pa-IN": {
        # Terminology: ਗੁੱਟ = wrist; ਪੱਥਰੀ = stone (gallstone)
        "ਗੁੱਟੀਆਂ": "ਪੱਥਰੀਆਂ",
        "ਗੁੱਟਾ": "ਪੱਥਰੀ",
        "ਗੁੱਟ": "ਪੱਥਰੀ",
        # Emergency location: "go back" → "go to Emergency Room"
        "ਵਾਪਸ ਜਾਓ": "ਐਮਰਜੈਂਸੀ ਰੂਮ ਵਿੱਚ ਜਾਓ",
        # "Laboratory:" mistranslated as ਇਮਾਰਤ (building)
        "ਇਮਾਰਤ:": "ਪ੍ਰਯੋਗਸ਼ਾਲਾ ਜਾਂਚਾਂ:",
        "ਇਮਾਰਤ ਜਾਂਚਾਂ": "ਪ੍ਰਯੋਗਸ਼ਾਲਾ ਜਾਂਚਾਂ",
        # Medication "held during illness" reversed to "given during illness"
        "ਬਿਮਾਰੀ ਦੌਰਾਨ ਲਗਾਇਆ ਗਿਆ, ਦੁਬਾਰਾ ਸ਼ੁਰੂ ਕੀਤੀ": "ਬਿਮਾਰੀ ਦੌਰਾਨ ਰੋਕੀ ਗਈ ਸੀ, ਦੁਬਾਰਾ ਸ਼ੁਰੂ ਕੀਤੀ",
        "ਬਿਮਾਰੀ ਦੌਰਾਨ ਲਗਾਇਆ ਗਿਆ": "ਬਿਮਾਰੀ ਦੌਰਾਨ ਰੋਕੀ ਗਈ ਸੀ",
        # Gendered hallucination in treatment section
        "ਇੱਕ ਔਰਤ ਲਈ ਸਾਹ ਲੈਣ ਵਿੱਚ ਸਹਾਇਤਾ:": "ਸਾਹ ਲੈਣ ਵਿੱਚ ਸਹਾਇਤਾ:",
        "ਔਰਤ ਲਈ ਸਾਹ ਲੈਣ ਵਿੱਚ ਸਹਾਇਤਾ:": "ਸਾਹ ਲੈਣ ਵਿੱਚ ਸਹਾਇਤਾ:",
        # Leaked translation instruction artefact
        "ਇਹ ਅਨੁਵਾਦ ਹੈ:": "",
        "ਇਹ ਅਨੁਵਾਦ ਹੈ": "",
    },
    "hi-IN": {
        # Terminology
        "कलाई": "पथरी",
        # Emergency location
        "वापस जाएं": "आपातकालीन कक्ष में जाएं",
        # Laboratory mistranslation
        "इमारत:": "प्रयोगशाला जाँच:",
        # Leaked artefact
        "यह अनुवाद है:": "",
        "यह अनुवाद है": "",
    },
}


def _apply_glossary(text: str, language: str) -> str:
    """Apply medical terminology corrections post-translation."""
    for wrong, correct in MEDICAL_GLOSSARY.get(language, {}).items():
        text = text.replace(wrong, correct)
    return text


# ── Main translation function ──────────────────────────────────────────────

async def translate_sections(
    sarvam: SarvamClient,
    parsed: ParsedDS,
    target_language: str = "pa-IN",
) -> TranslatedDS:
    """Translate all sections of a parsed discharge summary."""
    logger.info(f"Translating {len(TRANSLATABLE_SECTIONS)} sections to {target_language}")

    translated = {}
    for section_name in TRANSLATABLE_SECTIONS:
        text = getattr(parsed, section_name, "")
        if not text.strip():
            translated[section_name] = ""
            continue

        try:
            # Protect abbreviations and ICD codes before translation
            protected_text, mapping = _protect_terms(text)
            logger.debug(f"{section_name}: protected {len(mapping)} terms")

            result = await sarvam.translate_chunked(
                text=protected_text,
                source_language="en-IN",
                target_language=target_language,
            )

            # Restore protected terms, then apply glossary corrections
            result = _restore_terms(result, mapping)
            result = _apply_glossary(result, target_language)
            translated[section_name] = result
            logger.debug(f"Translated {section_name}: {len(text)} → {len(result)} chars")
        except Exception as e:
            logger.error(f"Translation failed for {section_name}: {e}")
            translated[section_name] = text  # Fallback to original

    return TranslatedDS(language=target_language, **translated)


# ── Sonnet translation ─────────────────────────────────────────────────────────

async def _translate_one_section_sonnet(
    client,
    section_name: str,
    text: str,
    parsed: ParsedDS,
    language: str,
) -> str:
    """Translate a single section with Claude. Returns original English on error."""
    if not text.strip():
        return ""

    user_content = TRANSLATION_USER_TEMPLATE.format(
        language=_LANGUAGE_DISPLAY.get(language, language),
        patient_context=_patient_context(parsed),
        section_name=section_name.replace("_", " ").title(),
        text=text,
    )

    try:
        result = await asyncio.wait_for(
            client.messages_create(
                model=settings.translation_model,
                system=TRANSLATION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_content}],
                max_tokens=4096,
                temperature=0.1,
            ),
            timeout=120,
        )
        return result.strip()
    except Exception as e:
        logger.error(f"Sonnet translation failed for '{section_name}': {e} — keeping English")
        return text


async def translate_sections_sonnet(
    client,
    parsed: ParsedDS,
    target_language: str = "pa-IN",
) -> TranslatedDS:
    """Translate all sections in parallel using Claude Sonnet."""
    logger.info(f"Translating {len(TRANSLATABLE_SECTIONS)} sections to {target_language} via Sonnet")

    tasks = [
        _translate_one_section_sonnet(client, section, getattr(parsed, section, ""), parsed, target_language)
        for section in TRANSLATABLE_SECTIONS
    ]
    results = await asyncio.gather(*tasks)

    translated = {section: result for section, result in zip(TRANSLATABLE_SECTIONS, results)}
    return TranslatedDS(language=target_language, **translated)


# ── Review-aware translation entry point ──────────────────────────────────────

def _apply_corrections(translated: TranslatedDS, review: ReviewResult) -> TranslatedDS:
    """Apply Claude corrected_text for any section that has one."""
    updates = {}
    for section, sr in review.sections.items():
        if sr.corrected_text:
            updates[section] = sr.corrected_text
    if not updates:
        return translated
    return translated.model_copy(update=updates)


async def _retry_failed_sections(
    sarvam: SarvamClient,
    client,
    parsed: ParsedDS,
    translated: TranslatedDS,
    review: ReviewResult,
    language: str,
) -> TranslatedDS:
    """For each critical section: re-translate (Sarvam) → re-review (Claude) → Claude-correct if still failing."""
    from app.services.review_agent import _review_one_section

    updates = {}
    for section, sr in review.sections.items():
        if sr.severity != "critical":
            continue

        english_text = getattr(parsed, section, "")
        if not english_text.strip():
            continue

        logger.info(f"Retrying translation for critical section '{section}'")
        try:
            protected_text, mapping = _protect_terms(english_text)
            new_translation = await sarvam.translate_chunked(
                text=protected_text,
                source_language="en-IN",
                target_language=language,
            )
            new_translation = _restore_terms(new_translation, mapping)
            new_translation = _apply_glossary(new_translation, language)

            # Re-review the retried translation
            new_sr = await _review_one_section(
                client=client,
                section_name=section,
                english_text=english_text,
                translated_text=new_translation,
                language=language,
            )

            if new_sr.passed:
                updates[section] = new_translation
                logger.info(f"Retry passed for '{section}'")
            elif new_sr.corrected_text:
                updates[section] = new_sr.corrected_text
                logger.info(f"Retry still failing for '{section}' — using Claude correction")
            else:
                # Best-effort: use retried translation even if still flagged
                updates[section] = new_translation
                logger.warning(f"Retry still failing for '{section}' and no Claude correction — using best-effort")

        except Exception as e:
            logger.error(f"Retry translation failed for '{section}': {e} — keeping original")

    if not updates:
        return translated
    return translated.model_copy(update=updates)


async def translate_and_review(
    sarvam: SarvamClient,
    parsed: ParsedDS,
    target_language: str = "pa-IN",
    http_session=None,
) -> tuple[TranslatedDS, ReviewResult]:
    """Public entry point: translate → review → apply corrections.

    Uses Claude Sonnet for translation when ANTHROPIC_API_KEY is set.
    Falls back to Sarvam translate (+ skips review) when key is absent.
    """
    from app.services.review_agent import _make_anthropic_client, review_translation

    client = _make_anthropic_client(http_session)

    if client is None:
        # No Anthropic key — Sarvam translate, no review
        translated = await translate_sections(sarvam, parsed, target_language)
        return translated, ReviewResult(
            passed=True,
            review_skipped=True,
            skip_reason="ANTHROPIC_API_KEY not set",
        )

    # Sonnet translation (all sections in parallel)
    translated = await translate_sections_sonnet(client, parsed, target_language)

    # Review pass 1
    review = await review_translation(client, parsed, translated, attempt=1)
    logger.info(
        f"Review 1: passed={review.passed} "
        f"critical={review.critical_issues} total={review.total_issues}"
    )

    # Apply corrections (warnings and criticals)
    translated = _apply_corrections(translated, review)

    if review.passed or settings.review_max_retries < 1:
        return translated, review

    # Review pass 2 — verify corrections landed correctly
    review2 = await review_translation(client, parsed, translated, attempt=2)
    logger.info(
        f"Review 2: passed={review2.passed} "
        f"critical={review2.critical_issues} total={review2.total_issues}"
    )
    translated = _apply_corrections(translated, review2)
    return translated, review2
