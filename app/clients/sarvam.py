"""Unified Sarvam AI client — translate, TTS, STT, chat, OCR."""

import base64
import logging
import time

import aiohttp
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Retry config for transient errors
_retry = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((aiohttp.ClientError, TimeoutError)),
    reraise=True,
)


def _headers() -> dict:
    return {
        "api-subscription-key": settings.sarvam_api_key,
        "Content-Type": "application/json",
    }


def _bearer_headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.sarvam_api_key}",
        "Content-Type": "application/json",
    }


class SarvamClient:
    """Async client for all Sarvam AI APIs."""

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.base_url = settings.sarvam_base_url

    # ── Translate ──────────────────────────────────────────────

    @_retry
    async def translate(
        self,
        text: str,
        source_language: str = "en-IN",
        target_language: str = "pa-IN",
        model: str = "sarvam-translate:v1",
    ) -> str:
        """Translate text. Returns translated text in native script."""
        url = f"{self.base_url}/translate"
        payload = {
            "input": text,
            "source_language_code": source_language,
            "target_language_code": target_language,
            "model": model,
            "mode": "formal",
        }

        t0 = time.time()
        async with self.session.post(url, headers=_headers(), json=payload) as resp:
            if resp.status != 200:
                error = await resp.text()
                logger.error(f"Translate error ({resp.status}): {error[:300]}")
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=error
                )
            data = await resp.json()
            logger.debug(f"Translate ({len(text)} chars) → {time.time() - t0:.1f}s")
            return data["translated_text"]

    async def translate_chunked(
        self,
        text: str,
        source_language: str = "en-IN",
        target_language: str = "pa-IN",
        chunk_size: int | None = None,
    ) -> str:
        """Translate long text by splitting into chunks."""
        chunk_size = chunk_size or settings.translation_chunk_size
        if len(text) <= chunk_size:
            return await self.translate(text, source_language, target_language)

        # Split on sentence boundaries
        chunks = []
        current = ""
        for sentence in text.replace(". ", ".\n").split("\n"):
            if len(current) + len(sentence) + 1 > chunk_size and current:
                chunks.append(current.strip())
                current = sentence
            else:
                current = f"{current} {sentence}" if current else sentence
        if current.strip():
            chunks.append(current.strip())

        translated_parts = []
        for chunk in chunks:
            translated = await self.translate(chunk, source_language, target_language)
            translated_parts.append(translated)

        return " ".join(translated_parts)

    # ── TTS (Text-to-Speech) ──────────────────────────────────

    @_retry
    async def text_to_speech(
        self,
        text: str,
        language: str = "pa-IN",
        speaker: str | None = None,
        pace: float | None = None,
        output_format: str = "mp3",
    ) -> bytes:
        """Convert text to speech. Returns audio bytes."""
        url = f"{self.base_url}/text-to-speech"
        payload = {
            "text": text,
            "target_language_code": language,
            "speaker": speaker or settings.sarvam_tts_voice,
            "model": settings.sarvam_tts_model,
            "pace": pace or settings.sarvam_tts_pace,
            "output_audio_codec": output_format,
        }

        t0 = time.time()
        async with self.session.post(url, headers=_headers(), json=payload) as resp:
            if resp.status != 200:
                error = await resp.text()
                logger.error(f"TTS error ({resp.status}): {error[:300]}")
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=error
                )
            data = await resp.json()
            audios = data.get("audios", [])
            if not audios:
                raise ValueError("TTS returned no audio")
            logger.debug(f"TTS ({len(text)} chars) → {time.time() - t0:.1f}s")
            return base64.b64decode(audios[0])

    async def text_to_speech_long(
        self,
        text: str,
        language: str = "pa-IN",
        speaker: str | None = None,
        pace: float | None = None,
    ) -> bytes:
        """TTS for long text — chunks at 2400 chars and concatenates MP3 frames."""
        max_chars = 2400
        if len(text) <= max_chars:
            return await self.text_to_speech(text, language, speaker, pace)

        # Split on sentence boundaries
        chunks = []
        current = ""
        for sentence in text.replace("। ", "।\n").replace(". ", ".\n").split("\n"):
            if len(current) + len(sentence) + 1 > max_chars and current:
                chunks.append(current.strip())
                current = sentence
            else:
                current = f"{current} {sentence}" if current else sentence
        if current.strip():
            chunks.append(current.strip())

        audio_parts = []
        for chunk in chunks:
            audio = await self.text_to_speech(chunk, language, speaker, pace)
            audio_parts.append(audio)

        return b"".join(audio_parts)

    # ── STT (Speech-to-Text) ──────────────────────────────────

    @_retry
    async def speech_to_text(
        self,
        audio_bytes: bytes,
        language: str = "unknown",
        filename: str = "audio.ogg",
    ) -> dict:
        """Transcribe audio. Returns {transcript, language_code}."""
        url = f"{self.base_url}/speech-to-text"

        form = aiohttp.FormData()
        form.add_field("file", audio_bytes, filename=filename, content_type="audio/ogg")
        form.add_field("model", settings.sarvam_stt_model)
        form.add_field("language_code", language)

        headers = {"api-subscription-key": settings.sarvam_api_key}

        t0 = time.time()
        async with self.session.post(url, headers=headers, data=form) as resp:
            if resp.status != 200:
                error = await resp.text()
                logger.error(f"STT error ({resp.status}): {error[:300]}")
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=error
                )
            data = await resp.json()
            logger.debug(f"STT → '{data.get('transcript', '')[:60]}' ({time.time() - t0:.1f}s)")
            return {
                "transcript": data.get("transcript", ""),
                "language_code": data.get("language_code", language),
            }

    # ── Chat Completions (Sarvam-M) ──────────────────────────

    @_retry
    async def chat(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Chat completion via Sarvam-M. Returns assistant message content."""
        url = f"{self.base_url}/v1/chat/completions"
        payload = {
            "model": settings.sarvam_chat_model,
            "messages": messages,
            "temperature": temperature or settings.sarvam_chat_temperature,
            "max_tokens": max_tokens or settings.sarvam_chat_max_tokens,
        }

        t0 = time.time()
        async with self.session.post(url, headers=_bearer_headers(), json=payload) as resp:
            if resp.status != 200:
                error = await resp.text()
                logger.error(f"Chat error ({resp.status}): {error[:300]}")
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=error
                )
            data = await resp.json()
            content = data["choices"][0]["message"]["content"]
            logger.debug(f"Chat → '{content[:80]}' ({time.time() - t0:.1f}s)")
            return content

    # ── Document Intelligence (OCR) ───────────────────────────

    @_retry
    async def ocr_document(
        self,
        file_bytes: bytes,
        filename: str = "document.pdf",
        language: str = "en-IN",
    ) -> str:
        """OCR a document using Sarvam Parse. Returns extracted text."""
        url = f"{self.base_url}/parse/parsepdf"

        form = aiohttp.FormData()
        # Determine content type from filename
        if filename.endswith(".pdf"):
            content_type = "application/pdf"
        elif filename.endswith((".png", ".jpg", ".jpeg")):
            content_type = f"image/{'png' if filename.endswith('.png') else 'jpeg'}"
        else:
            content_type = "application/octet-stream"

        form.add_field("file", file_bytes, filename=filename, content_type=content_type)

        headers = {"api-subscription-key": settings.sarvam_api_key}

        t0 = time.time()
        async with self.session.post(url, headers=headers, data=form) as resp:
            if resp.status != 200:
                error = await resp.text()
                logger.error(f"OCR error ({resp.status}): {error[:300]}")
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=error
                )
            data = await resp.json()
            # parsepdf returns base64-encoded XML; decode it
            raw = data.get("data", "")
            if raw:
                try:
                    text = base64.b64decode(raw).decode("utf-8")
                except Exception:
                    text = raw
            else:
                text = str(data)
            logger.debug(f"OCR ({filename}) → {len(text)} chars ({time.time() - t0:.1f}s)")
            return text

    # ── Language Detection (via Translate auto-detect) ────────

    async def detect_language(self, text: str) -> str:
        """Detect language of text using translate API with auto-detect."""
        url = f"{self.base_url}/translate"
        payload = {
            "input": text[:500],  # Only need a sample
            "source_language_code": "auto",
            "target_language_code": "en-IN",
            "model": "mayura:v1",
        }

        async with self.session.post(url, headers=_headers(), json=payload) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get("source_language_code", "en-IN")
            return "en-IN"  # Fallback
