"""Document parser — OCR + LLM section extraction.

OCR strategy (two tiers):
  Tier 1: pdfplumber — local text extraction, free, instant.
           Works for typed/digital PDFs (covers ~80% of hospital discharge summaries).
           Used when extracted text is >= MIN_TEXT_CHARS characters.
  Tier 2: Sarvam /parse/parsepdf — cloud OCR for scanned or image-based PDFs.
           Falls back to this when pdfplumber yields too little text.
"""

import asyncio
import io
import json
import logging
import re

import pdfplumber

from app.clients.sarvam import SarvamClient
from app.config import get_settings
from app.models.schemas import ParsedDS
from app.prompts.parsing_prompt import PARSING_SYSTEM_PROMPT

settings = get_settings()

logger = logging.getLogger(__name__)


def _inject_severity_scores(parsed_sections: dict, raw_text: str) -> dict:
    """Extract clinical severity scores from raw text and inject into clinical_course if missing.

    Severity scores (CURB-65, PSI, GCS, APACHE etc.) are structured and easily
    regex-extracted. The LLM may deprioritise them under token pressure.
    """
    clinical_course = parsed_sections.get("clinical_course", "")

    scores_to_inject = []
    patterns = [
        r'CURB-65\s+Score\s*:\s*[^\n]+',
        r'CURB-65\s*:\s*[^\n]+',
        r'PSI\s+Class\s*:\s*[^\n]+',
        r'PSI\s+Score\s*:\s*[^\n]+',
        r'APACHE\s+(?:II\s+)?Score\s*:\s*[^\n]+',
        r'SOFA\s+Score\s*:\s*[^\n]+',
        r'Severity\s+Score\s*:\s*[^\n]+',
    ]

    for pattern in patterns:
        match = re.search(pattern, raw_text, re.IGNORECASE)
        if match:
            score_text = match.group().strip()
            if score_text not in clinical_course:
                scores_to_inject.append(score_text)
                logger.info(f"Injecting severity score: {score_text[:60]}")

    if scores_to_inject:
        parsed_sections["clinical_course"] = "\n".join(scores_to_inject) + "\n\n" + clinical_course

    return parsed_sections


_ABSENCE_NOTE_PATTERNS = [
    re.compile(
        r'[\.,;]?\s*ASA\s+Grade\s*:?\s*(not\s+stated|not\s+documented|not\s+mentioned|not\s+recorded|not\s+given|not\s+explicitly\s+stated|not\s+specified)',
        re.IGNORECASE,
    ),
    re.compile(
        r'[\.,;]?\s*Procedure\s+Performed?\s*:?\s*(not\s+stated|not\s+documented|not\s+mentioned|not\s+recorded|none)',
        re.IGNORECASE,
    ),
]


def _clean_absence_notes(sections: dict) -> dict:
    """Strip fabricated absence notes that Sarvam-M adds despite prompt instructions."""
    for field in ("diagnosis", "discharge_condition", "treatment_given"):
        text = sections.get(field, "")
        if not text:
            continue
        for pattern in _ABSENCE_NOTE_PATTERNS:
            text = pattern.sub("", text).strip().rstrip(".,;")
        sections[field] = text
    return sections


def _recover_truncated_json(text: str) -> dict:
    """Best-effort recovery of a JSON object truncated mid-stream.

    Tries progressively shorter substrings until json.loads succeeds.
    The last complete key-value pair is preserved; the truncated field is dropped.
    """
    # Walk backwards from the last '",' or '"}' to find a clean boundary
    for end in range(len(text), 0, -1):
        candidate = text[:end].rstrip()
        # Try closing the object if it isn't already closed
        for suffix in ("", '"}', '"}}', "}"):
            try:
                return json.loads(candidate + suffix)
            except json.JSONDecodeError:
                pass
    return {}


# Minimum characters from pdfplumber to consider it a usable text PDF.
# Below this, the PDF is likely scanned/image-based — fall back to Sarvam OCR.
MIN_TEXT_CHARS = 200


def _extract_text_local(file_bytes: bytes) -> str:
    """Tier 1: Extract text from a PDF using pdfplumber (local, no API)."""
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
        text = "\n\n".join(pages).strip()
        logger.info(f"pdfplumber extracted {len(text)} chars from {len(pages)} pages")
        return text
    except Exception as e:
        logger.warning(f"pdfplumber failed: {e}")
        return ""


async def _extract_text_sarvam(sarvam: SarvamClient, file_bytes: bytes, filename: str) -> str:
    """Tier 2: Extract text via Sarvam Vision OCR (handles scanned/image PDFs)."""
    logger.info(f"Falling back to Sarvam OCR for {filename}")
    return await sarvam.ocr_document(file_bytes, filename)


async def _parse_sections_sonnet(client, raw_text: str) -> dict:
    """Parse sections using Claude Sonnet — higher output capacity, no truncation."""
    raw = await asyncio.wait_for(
        client.messages_create(
            model=settings.translation_model,
            system=PARSING_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"Extract sections from this discharge summary:\n\n{raw_text}"}],
            max_tokens=8192,
            temperature=0.1,
        ),
        timeout=120,
    )

    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        logger.warning("Sonnet JSON parse failed — attempting truncation recovery")
        recovered = _recover_truncated_json(cleaned)
        if recovered:
            logger.info(f"Sonnet truncation recovery succeeded, extracted {len(recovered)} fields")
        else:
            logger.warning("Sonnet truncation recovery failed")
        return recovered


async def parse_document(
    sarvam: SarvamClient, file_bytes: bytes, filename: str, http_session=None
) -> ParsedDS:
    """OCR a document and extract structured sections.

    1. Try pdfplumber (local) — fast path for typed PDFs
    2. Fall back to Sarvam Vision OCR if text is too sparse
    3. Claude Sonnet LLM (when ANTHROPIC_API_KEY set) or Sarvam-M → structured JSON sections
    """
    # --- Tier 1: local extraction ---
    raw_text = ""
    if filename.lower().endswith(".pdf"):
        raw_text = _extract_text_local(file_bytes)

    # --- Tier 2: Sarvam OCR fallback ---
    if len(raw_text) < MIN_TEXT_CHARS:
        if raw_text:
            logger.info(f"pdfplumber text too sparse ({len(raw_text)} chars) — trying Sarvam OCR")
        raw_text = await _extract_text_sarvam(sarvam, file_bytes, filename)

    if not raw_text.strip():
        raise ValueError("Could not extract text from document (both local and Sarvam OCR failed)")

    logger.info(f"Final extracted text: {len(raw_text)} chars")

    # --- LLM: extract structured sections ---
    from app.services.review_agent import _make_anthropic_client

    anthropic_client = _make_anthropic_client(http_session)

    if anthropic_client is not None:
        logger.info("Extracting sections via Claude Sonnet (8192 token budget)...")
        try:
            sections = await _parse_sections_sonnet(anthropic_client, raw_text)
        except Exception as e:
            logger.warning(f"Claude Sonnet parse failed ({e}) — falling back to Sarvam-M")
            anthropic_client = None

    if anthropic_client is None:
        logger.info("Extracting sections via Sarvam-M...")
        messages = [
            {"role": "system", "content": PARSING_SYSTEM_PROMPT},
            {"role": "user", "content": f"Extract sections from this discharge summary:\n\n{raw_text}"},
        ]
        response = await sarvam.chat(messages, temperature=0.1, max_tokens=4096)

        try:
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3]
                cleaned = cleaned.strip()

            sections = json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("JSON parse failed — attempting truncation recovery")
            sections = _recover_truncated_json(cleaned)
            if sections:
                logger.info(f"Truncation recovery succeeded, extracted {len(sections)} fields")
            else:
                logger.warning("Truncation recovery failed, falling back to raw text only")
                sections = {}

    # Inject severity scores that the LLM may have dropped under token pressure
    sections = _inject_severity_scores(sections, raw_text)
    sections = _clean_absence_notes(sections)

    return ParsedDS(
        patient_name=sections.get("patient_name", ""),
        age=sections.get("age", ""),
        gender=sections.get("gender", ""),
        admission_date=sections.get("admission_date", ""),
        discharge_date=sections.get("discharge_date", ""),
        diagnosis=sections.get("diagnosis", ""),
        discharge_condition=sections.get("discharge_condition", ""),
        clinical_course=sections.get("clinical_course", ""),
        treatment_given=sections.get("treatment_given", ""),
        medications_on_discharge=sections.get("medications_on_discharge", ""),
        discharge_advice=sections.get("discharge_advice", ""),
        follow_up=sections.get("follow_up", ""),
        emergency_instructions=sections.get("emergency_instructions", ""),
        raw_text=raw_text,
    )
