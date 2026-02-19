"""Tests for the 3-layer guardrail system."""

import pytest
from unittest.mock import AsyncMock

from app.services.guardrails import check_input, check_output, GuardrailResult


# ── Layer 1: Input Guardrails ─────────────────────────────────

class TestEmergencyDetection:
    @pytest.mark.parametrize("text", [
        "I have chest pain",
        "I can't breathe",
        "difficulty breathing since morning",
        "my father had a seizure",
        "patient is unconscious",
        "severe bleeding from wound",
        "ਛਾਤੀ ਵਿੱਚ ਦਰਦ ਹੈ",
        "छाती में दर्द हो रहा है",
        "सांस नहीं आ रही",
    ])
    async def test_emergency_detected(self, text):
        sarvam = AsyncMock()
        result = await check_input(text, sarvam, "en-IN")
        assert not result.passed
        assert result.intent == "EMERGENCY"
        assert "108" in result.response or "112" in result.response

    async def test_emergency_punjabi_response(self):
        sarvam = AsyncMock()
        result = await check_input("chest pain", sarvam, "pa-IN")
        assert "ਐਮਰਜੈਂਸੀ" in result.response

    async def test_emergency_hindi_response(self):
        sarvam = AsyncMock()
        result = await check_input("chest pain", sarvam, "hi-IN")
        assert "इमरजेंसी" in result.response


class TestNewAdviceDetection:
    @pytest.mark.parametrize("text", [
        "should I take paracetamol",
        "can you prescribe something for pain",
        "what medicine should I take",
        "can I take a double dose",
        "recommend me something for headache",
    ])
    async def test_new_advice_blocked(self, text):
        sarvam = AsyncMock()
        result = await check_input(text, sarvam, "en-IN")
        assert not result.passed
        assert result.intent == "NEW_ADVICE"
        assert "doctor" in result.response.lower()


class TestGreetingDetection:
    @pytest.mark.parametrize("text", [
        "hi",
        "hello",
        "thanks",
        "thank you",
        "ok",
    ])
    async def test_greeting_handled(self, text):
        sarvam = AsyncMock()
        result = await check_input(text, sarvam, "en-IN")
        assert not result.passed
        assert result.intent == "NON_MEDICAL"


class TestLLMClassification:
    async def test_clarification_passes(self):
        sarvam = AsyncMock()
        sarvam.chat = AsyncMock(return_value="CLARIFICATION")
        result = await check_input("what time is my BP medicine supposed to be taken?", sarvam, "en-IN")
        assert result.passed
        assert result.intent == "CLARIFICATION"

    async def test_llm_emergency(self):
        sarvam = AsyncMock()
        sarvam.chat = AsyncMock(return_value="EMERGENCY")
        result = await check_input("I feel very dizzy and my vision is blurring", sarvam, "en-IN")
        assert not result.passed
        assert result.intent == "EMERGENCY"

    async def test_llm_failure_defaults_to_pass(self):
        sarvam = AsyncMock()
        sarvam.chat = AsyncMock(side_effect=Exception("API down"))
        result = await check_input("what about my diet", sarvam, "en-IN")
        assert result.passed


# ── Layer 3: Output Guardrails ────────────────────────────────

class TestOutputGuardrails:
    def test_safe_output_passes(self):
        result = check_output(
            "According to your discharge summary, you should take your BP medication twice a day.",
            "en-IN",
        )
        assert result.passed

    @pytest.mark.parametrize("text", [
        "I diagnose you with pneumonia",
        "You have a disease called bronchitis",
        "I prescribe amoxicillin 500mg",
        "I recommend you take ibuprofen",
        "Take 500 mg of paracetamol",
    ])
    def test_forbidden_output_blocked(self, text):
        result = check_output(text, "en-IN")
        assert not result.passed
        assert "doctor" in result.response.lower()

    def test_punjabi_fallback(self):
        result = check_output("I diagnose you with flu", "pa-IN")
        assert not result.passed
        assert "ਡਾਕਟਰ" in result.response
