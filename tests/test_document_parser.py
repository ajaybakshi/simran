"""Tests for the document parser."""

import json
import pytest
from unittest.mock import AsyncMock

from app.services.document_parser import parse_document
from app.models.schemas import ParsedDS


SAMPLE_LLM_RESPONSE = json.dumps({
    "patient_name": "Harpreet Singh",
    "age": "55 years",
    "gender": "Male",
    "admission_date": "10/01/2026",
    "discharge_date": "15/01/2026",
    "diagnosis": "Type 2 Diabetes Mellitus with Diabetic Foot Ulcer, Left Foot",
    "clinical_course": "Patient was admitted with infected wound on left foot. IV antibiotics given. Wound debridement done on 12/01. Sugar levels stabilized with insulin.",
    "treatment_given": "IV Piperacillin-Tazobactam for 5 days, wound debridement, insulin sliding scale",
    "medications_on_discharge": "1. Metformin 500mg BD\n2. Glimepiride 1mg OD before breakfast\n3. Amoxicillin-Clavulanate 625mg TDS for 7 days\n4. Insulin Glargine 10 units at bedtime",
    "discharge_advice": "Keep wound clean and dry. Daily dressing with betadine. Diabetic diet. Walk 30 minutes daily. Check blood sugar daily.",
    "follow_up": "Dr. Gupta, Surgery OPD, 22/01/2026 at 10 AM. Bring blood sugar record.",
    "emergency_instructions": "Return immediately if: fever > 101F, wound becomes red/swollen/pus, sugar > 400 mg/dL",
})


class TestDocumentParser:
    async def test_successful_parse(self):
        sarvam = AsyncMock()
        sarvam.ocr_document = AsyncMock(return_value="Some OCR text about patient Harpreet Singh...")
        sarvam.chat = AsyncMock(return_value=SAMPLE_LLM_RESPONSE)

        result = await parse_document(sarvam, b"fake-pdf-bytes", "test.pdf")

        assert isinstance(result, ParsedDS)
        assert result.patient_name == "Harpreet Singh"
        assert "Diabetes" in result.diagnosis
        assert "Metformin" in result.medications_on_discharge
        assert "Dr. Gupta" in result.follow_up
        assert result.raw_text == "Some OCR text about patient Harpreet Singh..."

    async def test_empty_ocr_raises(self):
        sarvam = AsyncMock()
        sarvam.ocr_document = AsyncMock(return_value="")

        with pytest.raises(ValueError, match="empty"):
            await parse_document(sarvam, b"fake", "test.pdf")

    async def test_malformed_json_fallback(self):
        sarvam = AsyncMock()
        sarvam.ocr_document = AsyncMock(return_value="Some text")
        sarvam.chat = AsyncMock(return_value="This is not valid JSON at all")

        result = await parse_document(sarvam, b"fake", "test.pdf")
        assert isinstance(result, ParsedDS)
        assert result.raw_text == "Some text"
        assert result.diagnosis == ""

    async def test_json_with_code_fences(self):
        sarvam = AsyncMock()
        sarvam.ocr_document = AsyncMock(return_value="Some text")
        sarvam.chat = AsyncMock(return_value=f"```json\n{SAMPLE_LLM_RESPONSE}\n```")

        result = await parse_document(sarvam, b"fake", "test.pdf")
        assert result.patient_name == "Harpreet Singh"
