"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    app_name: str = "Simran"
    debug: bool = False

    # Database
    database_url: str = "postgresql+asyncpg://simran:simran@localhost:5432/simran"

    # Sarvam AI
    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"

    # Sarvam model defaults
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_voice: str = "simran"
    sarvam_tts_pace: float = 0.85
    sarvam_stt_model: str = "saaras:v3"
    sarvam_chat_model: str = "sarvam-m"
    sarvam_chat_temperature: float = 0.3
    sarvam_chat_max_tokens: int = 500

    # WhatsApp Cloud API
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "simran-verify-token"
    whatsapp_app_id: str = ""
    whatsapp_app_secret: str = ""

    # Storage
    storage_path: str = "./storage"

    # Translation
    translation_chunk_size: int = 1900  # chars per Sarvam Translate request
    default_language: str = "pa-IN"  # Punjabi

    # Translation quality review
    anthropic_api_key: str = ""
    translation_model: str = "claude-sonnet-4-6"
    review_model: str = "claude-sonnet-4-6"
    review_max_retries: int = 1
    review_timeout_seconds: int = 30
    review_sections: list[str] = [
        "diagnosis",
        "medications_on_discharge",
        "discharge_advice",
        "follow_up",
        "emergency_instructions",
    ]

    # Q&A
    qa_context_window: int = 5  # last N messages for context
    ds_expiry_days: int = 30  # discharge summary staleness threshold

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
