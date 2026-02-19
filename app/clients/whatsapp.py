"""WhatsApp media download/upload helpers."""

import logging
import os
from pathlib import Path

from pywa import WhatsApp
from pywa.types import Message as WaMessage

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def get_storage_path(hospital_code: str, subdir: str = "") -> Path:
    """Get storage path for a hospital, creating if needed."""
    path = Path(settings.storage_path) / hospital_code / subdir
    path.mkdir(parents=True, exist_ok=True)
    return path


def download_media(msg: WaMessage, hospital_code: str, subdir: str = "uploads") -> str | None:
    """Download media from a WhatsApp message to local storage. Returns file path."""
    if not msg.has_media:
        return None

    storage = get_storage_path(hospital_code, subdir)
    media = msg.media

    # Build filename from media ID + original extension
    ext = media.extension or ""
    filename = f"{media.id}{ext}"
    filepath = str(storage / filename)

    try:
        msg.download_media(filepath=str(storage), filename=filename)
        logger.info(f"Downloaded media to {filepath}")
        return filepath
    except Exception as e:
        logger.error(f"Failed to download media: {e}")
        return None


def get_media_bytes(msg: WaMessage) -> bytes | None:
    """Get media bytes from a WhatsApp message (in-memory, no disk)."""
    if not msg.has_media:
        return None
    try:
        return msg.media.get_media_bytes()
    except Exception as e:
        logger.error(f"Failed to get media bytes: {e}")
        return None


async def send_text(wa: WhatsApp, to: str, text: str):
    """Send a text message."""
    wa.send_message(to=to, text=text)


async def send_document(wa: WhatsApp, to: str, filepath: str, filename: str, caption: str = ""):
    """Send a document (PDF) via WhatsApp."""
    wa.send_document(to=to, document=filepath, filename=filename, caption=caption)


async def send_audio(wa: WhatsApp, to: str, filepath: str):
    """Send an audio file via WhatsApp."""
    wa.send_audio(to=to, audio=filepath)
