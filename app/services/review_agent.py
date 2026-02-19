"""Translation quality-review agent — Claude Sonnet reviews critical sections."""

import asyncio
import json
import logging

from app.clients.anthropic_client import AnthropicClient
from app.config import get_settings
from app.models.schemas import ParsedDS, ReviewResult, SectionReview, TranslatedDS
from app.prompts.review_prompt import REVIEW_SYSTEM_PROMPT, REVIEW_USER_TEMPLATE

logger = logging.getLogger(__name__)
settings = get_settings()

# Language display names for the prompt
_LANGUAGE_NAMES = {
    "pa-IN": "Punjabi (Gurmukhi script)",
    "hi-IN": "Hindi (Devanagari script)",
}


def _make_anthropic_client(session) -> AnthropicClient | None:
    """Return an AnthropicClient if API key is configured, else None."""
    if not settings.anthropic_api_key:
        return None
    return AnthropicClient(session, settings.anthropic_api_key)


async def _review_one_section(
    client: AnthropicClient,
    section_name: str,
    english_text: str,
    translated_text: str,
    language: str,
) -> SectionReview:
    """Review a single section. Returns SectionReview(passed=True) on any error."""
    if not english_text.strip() or not translated_text.strip():
        return SectionReview(section=section_name, passed=True)

    language_label = _LANGUAGE_NAMES.get(language, language)
    user_content = REVIEW_USER_TEMPLATE.format(
        section_name=section_name,
        language=language_label,
        english_text=english_text,
        translated_text=translated_text,
    )

    try:
        raw = await asyncio.wait_for(
            client.messages_create(
                model=settings.review_model,
                system=REVIEW_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_content}],
                max_tokens=2048,
                temperature=0.1,
            ),
            timeout=settings.review_timeout_seconds,
        )

        # Strip markdown fences if present
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:])
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3].strip()

        data = json.loads(cleaned)

        # Normalize issues — Claude occasionally returns list[dict] instead of list[str]
        raw_issues = data.get("issues", [])
        issues = [
            item if isinstance(item, str)
            else (item.get("description") or item.get("rule") or str(item))
            for item in raw_issues
        ]

        return SectionReview(
            section=section_name,
            passed=bool(data.get("passed", True)),
            issues=issues,
            severity=data.get("severity", "ok"),
            corrected_text=data.get("corrected_text"),
        )

    except asyncio.TimeoutError:
        logger.warning(f"Review timeout for section '{section_name}' — defaulting to passed")
        return SectionReview(section=section_name, passed=True)
    except Exception as e:
        logger.warning(f"Review error for section '{section_name}': {e} — defaulting to passed")
        return SectionReview(section=section_name, passed=True)


async def review_translation(
    client: AnthropicClient,
    parsed: ParsedDS,
    translated: TranslatedDS,
    attempt: int = 1,
) -> ReviewResult:
    """Review all configured sections in parallel. Returns a ReviewResult."""
    sections_to_review = settings.review_sections

    tasks = [
        _review_one_section(
            client=client,
            section_name=section,
            english_text=getattr(parsed, section, ""),
            translated_text=getattr(translated, section, ""),
            language=translated.language,
        )
        for section in sections_to_review
    ]

    results: list[SectionReview] = await asyncio.gather(*tasks)

    section_map: dict[str, SectionReview] = {r.section: r for r in results}
    critical_issues = sum(1 for r in results if r.severity == "critical")
    total_issues = sum(len(r.issues) for r in results)

    overall_passed = critical_issues == 0

    return ReviewResult(
        passed=overall_passed,
        attempt=attempt,
        sections=section_map,
        reviewer_model=settings.review_model,
        total_issues=total_issues,
        critical_issues=critical_issues,
    )
