# Simran — WhatsApp Patient Communicator

## What This Is
Simran translates English hospital discharge summaries into regional Indian languages (Punjabi, Hindi) and delivers them via WhatsApp as translated PDFs + audio summaries, with interactive Q&A.

## Stack
- **Framework**: FastAPI (async) with PyWa (WhatsApp SDK)
- **AI/NLP**: Sarvam AI (Translate, TTS Bulbul v3, STT Saaras v3, Sarvam-M LLM, Vision OCR)
- **Database**: PostgreSQL + asyncpg + SQLAlchemy 2.0 async
- **PDF**: fpdf2 + Google Noto Sans fonts (Gurmukhi, Devanagari)
- **Config**: pydantic-settings
- **HTTP**: aiohttp with tenacity retry

## Running

```bash
cd Simran
source venv/bin/activate

# Database
alembic upgrade head

# Dev server
uvicorn app.main:app --reload --port 8000

# Scripts
python scripts/test_sarvam_apis.py   # Test API connectivity
python scripts/seed_hospital.py       # Seed Livasa Hospital
python scripts/download_fonts.py      # Download Noto fonts
```

## Environment Variables
Copy `.env.example` to `.env` and fill in:
- `SARVAM_API_KEY` — Sarvam AI API key (required)
- `WHATSAPP_TOKEN` — Meta WhatsApp Cloud API token (required)
- `WHATSAPP_PHONE_NUMBER_ID` — WhatsApp Business phone number ID
- `WHATSAPP_VERIFY_TOKEN` — Webhook verification token
- `DATABASE_URL` — PostgreSQL connection string

## Architecture

```
WhatsApp → PyWa webhook → FastAPI → Async Pipeline:
  OCR (Sarvam Vision) → Parse (Sarvam-M) → Translate (Sarvam) → PDF (fpdf2) + Audio (TTS)
  → Send back via WhatsApp

Q&A: Patient question → Guardrails → Sarvam-M (grounded in DS) → Guardrails → Reply
Voice: STT → Q&A pipeline → TTS → Audio reply
```

## Key Files
- `app/main.py` — FastAPI app, lifespan, PyWa init
- `app/clients/sarvam.py` — All Sarvam API calls
- `app/services/discharge_processor.py` — Main orchestrator
- `app/services/qa_engine.py` — Q&A with guardrails
- `app/routers/webhook.py` — WhatsApp message handlers

## Testing
```bash
pytest tests/ -v
python scripts/test_sarvam_apis.py
```

## Multi-Tenancy
All data is scoped by `hospital_id`. File storage: `storage/{hospital_code}/`.
