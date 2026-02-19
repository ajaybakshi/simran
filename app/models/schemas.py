"""Pydantic schemas for request/response models."""

from datetime import datetime
from pydantic import BaseModel


class ParsedDS(BaseModel):
    """Structured sections extracted from a discharge summary."""
    patient_name: str | None = None
    age: str | None = None
    gender: str | None = None
    admission_date: str | None = None
    discharge_date: str | None = None
    diagnosis: str = ""
    discharge_condition: str = ""
    clinical_course: str = ""
    treatment_given: str = ""
    medications_on_discharge: str = ""
    discharge_advice: str = ""
    follow_up: str = ""
    emergency_instructions: str = ""
    raw_text: str = ""


class TranslatedDS(BaseModel):
    """Translated sections in target language."""
    language: str
    diagnosis: str = ""
    discharge_condition: str = ""
    clinical_course: str = ""
    treatment_given: str = ""
    medications_on_discharge: str = ""
    discharge_advice: str = ""
    follow_up: str = ""
    emergency_instructions: str = ""


class HospitalCreate(BaseModel):
    name: str
    code: str
    default_language: str = "pa-IN"
    supported_languages: list[str] = ["pa-IN", "hi-IN"]
    escalation_phone: str | None = None


class HospitalResponse(BaseModel):
    id: int
    name: str
    code: str
    default_language: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PatientCreate(BaseModel):
    hospital_code: str
    phone_number: str
    name: str | None = None
    preferred_language: str = "pa-IN"


class PatientResponse(BaseModel):
    id: int
    phone_number: str
    name: str | None
    preferred_language: str
    consent_given: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class DSUpload(BaseModel):
    hospital_code: str
    patient_phone: str
    target_language: str = "pa-IN"


class DSStatusResponse(BaseModel):
    id: int
    status: str
    target_language: str
    processing_duration_seconds: float | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SectionReview(BaseModel):
    section: str
    passed: bool
    issues: list[str] = []
    severity: str = "ok"           # "ok" | "warning" | "critical"
    corrected_text: str | None = None


class ReviewResult(BaseModel):
    passed: bool
    attempt: int = 1
    sections: dict[str, SectionReview] = {}
    reviewer_model: str = ""
    review_skipped: bool = False
    skip_reason: str = ""
    total_issues: int = 0
    critical_issues: int = 0
