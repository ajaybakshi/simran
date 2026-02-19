"""Admin API — hospital management, patient registration, DS upload."""

import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.db_models import Hospital, Patient, DischargeSummary, DSStatus
from app.models.schemas import (
    HospitalCreate, HospitalResponse, PatientCreate, PatientResponse, DSStatusResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["admin"])


# ── Hospitals ──────────────────────────────────────────────────

@router.post("/hospitals", response_model=HospitalResponse)
async def create_hospital(data: HospitalCreate, db: AsyncSession = Depends(get_db)):
    hospital = Hospital(
        name=data.name,
        code=data.code,
        default_language=data.default_language,
        supported_languages=data.supported_languages,
        escalation_phone=data.escalation_phone,
    )
    db.add(hospital)
    await db.commit()
    await db.refresh(hospital)
    return hospital


@router.get("/hospitals/{code}", response_model=HospitalResponse)
async def get_hospital(code: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Hospital).where(Hospital.code == code))
    hospital = result.scalar_one_or_none()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return hospital


# ── Patients ───────────────────────────────────────────────────

@router.post("/patients", response_model=PatientResponse)
async def register_patient(data: PatientCreate, db: AsyncSession = Depends(get_db)):
    # Find hospital
    result = await db.execute(select(Hospital).where(Hospital.code == data.hospital_code))
    hospital = result.scalar_one_or_none()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    # Check if patient already exists for this hospital
    result = await db.execute(
        select(Patient).where(
            Patient.hospital_id == hospital.id,
            Patient.phone_number == data.phone_number,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        return existing

    patient = Patient(
        hospital_id=hospital.id,
        phone_number=data.phone_number,
        name=data.name,
        preferred_language=data.preferred_language,
    )
    db.add(patient)
    await db.commit()
    await db.refresh(patient)
    return patient


# ── Discharge Summary Upload ──────────────────────────────────

@router.post("/discharge-summaries/upload", response_model=DSStatusResponse)
async def upload_discharge_summary(
    hospital_code: str = Form(...),
    patient_phone: str = Form(...),
    target_language: str = Form("pa-IN"),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Hospital staff uploads a DS with patient phone number."""
    # Find hospital
    result = await db.execute(select(Hospital).where(Hospital.code == hospital_code))
    hospital = result.scalar_one_or_none()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    # Find or create patient
    result = await db.execute(
        select(Patient).where(
            Patient.hospital_id == hospital.id,
            Patient.phone_number == patient_phone,
        )
    )
    patient = result.scalar_one_or_none()
    if not patient:
        patient = Patient(
            hospital_id=hospital.id,
            phone_number=patient_phone,
            preferred_language=target_language,
        )
        db.add(patient)
        await db.commit()
        await db.refresh(patient)

    # Create DS record
    ds = DischargeSummary(
        hospital_id=hospital.id,
        patient_id=patient.id,
        target_language=target_language,
        status=DSStatus.RECEIVED,
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)

    # Read file and trigger processing in background
    file_bytes = await file.read()
    filename = file.filename or "document.pdf"

    import asyncio
    from app.services.discharge_processor import process_discharge_summary_admin

    asyncio.create_task(
        process_discharge_summary_admin(ds.id, patient_phone, file_bytes, filename, target_language)
    )

    return ds


@router.get("/discharge-summaries/{ds_id}", response_model=DSStatusResponse)
async def get_ds_status(ds_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(DischargeSummary).where(DischargeSummary.id == ds_id))
    ds = result.scalar_one_or_none()
    if not ds:
        raise HTTPException(status_code=404, detail="Discharge summary not found")
    return ds
