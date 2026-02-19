"""Test Sarvam AI API connectivity — verifies all endpoints are reachable."""

import asyncio
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import aiohttp
from app.config import get_settings
from app.clients.sarvam import SarvamClient


async def main():
    settings = get_settings()
    if not settings.sarvam_api_key:
        print("ERROR: SARVAM_API_KEY not set in .env")
        return

    print(f"Sarvam API Key: {settings.sarvam_api_key[:8]}...")
    print(f"Base URL: {settings.sarvam_base_url}\n")

    async with aiohttp.ClientSession() as session:
        sarvam = SarvamClient(session)

        # 1. Translate
        print("1. Testing Translate API...")
        try:
            result = await sarvam.translate(
                "Your diagnosis is Type 2 Diabetes Mellitus",
                source_language="en-IN",
                target_language="pa-IN",
            )
            print(f"   OK: '{result}'")
        except Exception as e:
            print(f"   FAILED: {e}")

        # 2. TTS
        print("\n2. Testing TTS API (Bulbul v3)...")
        try:
            audio = await sarvam.text_to_speech(
                "ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਮੈਂ ਸਿਮਰਨ ਹਾਂ",
                language="pa-IN",
            )
            print(f"   OK: {len(audio)} bytes of audio")
        except Exception as e:
            print(f"   FAILED: {e}")

        # 3. Chat (Sarvam-M)
        print("\n3. Testing Chat API (Sarvam-M)...")
        try:
            result = await sarvam.chat([
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": "What is a discharge summary? Reply in 1 sentence."},
            ])
            print(f"   OK: '{result}'")
        except Exception as e:
            print(f"   FAILED: {e}")

        # 4. Language Detection
        print("\n4. Testing Language Detection...")
        try:
            lang = await sarvam.detect_language("ਮੈਨੂੰ ਮੇਰੀ ਦਵਾਈ ਬਾਰੇ ਦੱਸੋ")
            print(f"   OK: detected '{lang}'")
        except Exception as e:
            print(f"   FAILED: {e}")

        print("\n--- All tests complete ---")


if __name__ == "__main__":
    asyncio.run(main())
