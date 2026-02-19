"""Simran — WhatsApp Patient Communicator."""

import logging
from contextlib import asynccontextmanager

import aiohttp
from fastapi import FastAPI

from app.config import get_settings
from app.database import init_db

logger = logging.getLogger(__name__)
settings = get_settings()

# Shared aiohttp session (created in lifespan)
http_session: aiohttp.ClientSession | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global http_session

    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting Simran...")

    # Init database
    await init_db()
    logger.info("Database initialized")

    # Create shared HTTP session
    http_session = aiohttp.ClientSession()

    # Init PyWa WhatsApp client
    from pywa import WhatsApp
    from pywa.types import Message as WaMessage, CallbackButton, MediaUrlResponse

    wa = WhatsApp(
        phone_id=settings.whatsapp_phone_number_id,
        token=settings.whatsapp_token,
        server=app,
        verify_token=settings.whatsapp_verify_token,
        app_id=int(settings.whatsapp_app_id) if settings.whatsapp_app_id else None,
        app_secret=settings.whatsapp_app_secret or None,
        callback_url_path="/webhook",
    )
    app.state.wa = wa
    app.state.http_session = http_session
    logger.info("WhatsApp client initialized")

    # Register message handlers
    from app.routers.webhook import register_handlers
    register_handlers(wa)
    logger.info("Webhook handlers registered")

    yield

    # Cleanup
    if http_session:
        await http_session.close()
    logger.info("Simran stopped")


app = FastAPI(
    title="Simran",
    description="WhatsApp Patient Communicator — discharge summary translation",
    version="0.1.0",
    lifespan=lifespan,
)

# Mount routers
from app.routers.health import router as health_router
from app.routers.admin import router as admin_router

app.include_router(health_router)
app.include_router(admin_router, prefix="/api/v1/admin")
