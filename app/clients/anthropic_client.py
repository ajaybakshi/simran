"""Minimal async Anthropic Messages API client using aiohttp."""

import logging

import aiohttp

logger = logging.getLogger(__name__)

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class AnthropicClient:
    def __init__(self, session: aiohttp.ClientSession, api_key: str):
        self._session = session
        self._api_key = api_key

    async def messages_create(
        self,
        model: str,
        system: str,
        messages: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.1,
    ) -> str:
        """POST /v1/messages and return the assistant text content."""
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "system": system,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        async with self._session.post(
            ANTHROPIC_API_URL, headers=headers, json=payload
        ) as resp:
            if resp.status != 200:
                body = await resp.text()
                raise RuntimeError(
                    f"Anthropic API error {resp.status}: {body[:300]}"
                )
            data = await resp.json()

        # Extract text from first content block
        content = data.get("content", [])
        if not content:
            raise RuntimeError("Anthropic API returned empty content")
        return content[0].get("text", "")
