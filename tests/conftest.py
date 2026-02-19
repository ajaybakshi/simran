"""Pytest configuration and fixtures."""

import os

# Override database URL for tests
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_simran.db"
os.environ["SARVAM_API_KEY"] = "test-key"
os.environ["WHATSAPP_TOKEN"] = "test-token"
os.environ["WHATSAPP_PHONE_NUMBER_ID"] = "test-phone-id"
