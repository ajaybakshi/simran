"""Tests for the Sarvam client — translate chunking logic."""

import pytest
from unittest.mock import AsyncMock

from app.clients.sarvam import SarvamClient


class TestTranslateChunked:
    async def test_short_text_no_chunking(self):
        session = AsyncMock()
        client = SarvamClient(session)
        client.translate = AsyncMock(return_value="ਛੋਟਾ ਟੈਕਸਟ")

        result = await client.translate_chunked("Short text", chunk_size=1900)
        assert result == "ਛੋਟਾ ਟੈਕਸਟ"
        assert client.translate.call_count == 1

    async def test_long_text_chunked(self):
        session = AsyncMock()
        client = SarvamClient(session)
        # Lambda needs to accept positional args: (text, source_language, target_language)
        client.translate = AsyncMock(side_effect=lambda *args, **kw: f"[T]{args[0]}")

        # Create text longer than chunk size
        long_text = ". ".join([f"Sentence {i}" for i in range(100)])
        result = await client.translate_chunked(long_text, chunk_size=200)

        assert client.translate.call_count > 1
        assert "[T]" in result


class TestTextToSpeechLong:
    async def test_short_text_no_chunking(self):
        session = AsyncMock()
        client = SarvamClient(session)
        client.text_to_speech = AsyncMock(return_value=b"audio-bytes")

        result = await client.text_to_speech_long("Short text")
        assert result == b"audio-bytes"
        assert client.text_to_speech.call_count == 1

    async def test_long_text_chunked_and_concatenated(self):
        session = AsyncMock()
        client = SarvamClient(session)
        client.text_to_speech = AsyncMock(return_value=b"chunk")

        # Need >2400 chars to trigger chunking. Each "ਵਾਕ XX। " is ~8 chars.
        long_text = "। ".join([f"ਵਾਕ {i} ਇਹ ਇੱਕ ਲੰਮਾ ਵਾਕ ਹੈ ਜੋ ਟੈਕਸਟ ਨੂੰ ਵਧਾਉਂਦਾ ਹੈ" for i in range(100)])
        assert len(long_text) > 2400  # Sanity check

        result = await client.text_to_speech_long(long_text)

        assert client.text_to_speech.call_count > 1
        assert b"chunk" in result
