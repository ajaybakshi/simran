"""Seed Livasa Hospital into the database."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import async_session, init_db
from app.models.db_models import Hospital


async def main():
    await init_db()

    async with async_session() as db:
        # Check if already exists
        from sqlalchemy import select
        result = await db.execute(select(Hospital).where(Hospital.code == "LIVASA"))
        existing = result.scalar_one_or_none()

        if existing:
            print(f"Livasa Hospital already exists (id={existing.id})")
            return

        hospital = Hospital(
            name="Livasa Hospital",
            code="LIVASA",
            default_language="pa-IN",
            supported_languages=["pa-IN", "hi-IN"],
            escalation_phone="+911800000000",
            settings={
                "tts_voice": "simran",
                "tts_pace": 0.85,
                "branding": "Livasa Hospital, Punjab",
            },
        )
        db.add(hospital)
        await db.commit()
        await db.refresh(hospital)
        print(f"Created Livasa Hospital (id={hospital.id})")


if __name__ == "__main__":
    asyncio.run(main())
