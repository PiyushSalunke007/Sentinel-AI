from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import IncidentStatus, IncidentType, Severity, VerificationDecision


class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    incident_type: IncidentType
    camera_id: str | None = None
    location: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    detected_at: datetime | None = None
    evidence_image: str | None = None
    evidence_video: str | None = None


class IncidentVerify(BaseModel):
    decision: VerificationDecision
    verified_by: str = Field(min_length=1, max_length=128)


class IncidentEscalate(BaseModel):
    severity: Severity


class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: str
    incident_type: IncidentType
    status: IncidentStatus
    severity: Severity | None
    confidence: float | None
    camera_id: str | None
    location: str | None
    detected_at: datetime
    verified_at: datetime | None
    escalated_at: datetime | None
    verified_by: str | None
    evidence_image: str | None
    evidence_video: str | None
    created_at: datetime
    updated_at: datetime
