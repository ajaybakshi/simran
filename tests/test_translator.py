"""Tests for the translator service."""

import pytest
from unittest.mock import AsyncMock

from app.services.translator import translate_sections
from app.models.schemas import ParsedDS, TranslatedDS


class TestTranslator:
    async def test_translate_all_sections(self):
        sarvam = AsyncMock()
        sarvam.translate_chunked = AsyncMock(side_effect=lambda text, **kw: f"[PA] {text}")

        parsed = ParsedDS(
            diagnosis="Type 2 Diabetes",
            clinical_course="Patient was treated with insulin",
            medications_on_discharge="Metformin 500mg BD",
            discharge_advice="Follow diabetic diet",
            follow_up="See Dr. Gupta on 22/01",
            emergency_instructions="Return if fever > 101F",
            raw_text="raw",
        )

        result = await translate_sections(sarvam, parsed, "pa-IN")

        assert isinstance(result, TranslatedDS)
        assert result.language == "pa-IN"
        assert "[PA] Type 2 Diabetes" == result.diagnosis
        assert "[PA] Metformin 500mg BD" == result.medications_on_discharge

    async def test_empty_sections_skipped(self):
        sarvam = AsyncMock()
        sarvam.translate_chunked = AsyncMock(side_effect=lambda text, **kw: f"[PA] {text}")

        parsed = ParsedDS(
            diagnosis="Fracture",
            raw_text="raw",
        )

        result = await translate_sections(sarvam, parsed, "pa-IN")
        assert result.diagnosis == "[PA] Fracture"
        assert result.clinical_course == ""
        # translate_chunked should only be called for non-empty sections
        assert sarvam.translate_chunked.call_count == 1

    async def test_translation_failure_fallback(self):
        sarvam = AsyncMock()
        sarvam.translate_chunked = AsyncMock(side_effect=Exception("API error"))

        parsed = ParsedDS(diagnosis="Heart failure", raw_text="raw")
        result = await translate_sections(sarvam, parsed, "pa-IN")

        # Should fallback to original English text
        assert result.diagnosis == "Heart failure"
