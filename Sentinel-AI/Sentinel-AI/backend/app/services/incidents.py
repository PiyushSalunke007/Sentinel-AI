from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import IncidentStatus, VerificationDecision, utc_now
from app.models.incident import Incident
from app.schemas.incident import IncidentCreate, IncidentEscalate, IncidentVerify


class IncidentNotFoundError(Exception):
    pass


class InvalidIncidentTransitionError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _next_incident_id(db: Session) -> str:
    prefix = f"INC-{utc_now().strftime('%Y%m%d')}-"
    latest = db.scalar(
        select(func.max(Incident.incident_id)).where(Incident.incident_id.like(f"{prefix}%"))
    )
    sequence = 1
    if latest:
        sequence = int(latest.rsplit("-", 1)[-1]) + 1
    return f"{prefix}{sequence:06d}"


def get_incident_by_public_id(db: Session, incident_id: str) -> Incident:
    incident = db.scalar(select(Incident).where(Incident.incident_id == incident_id))
    if incident is None:
        raise IncidentNotFoundError(incident_id)
    return incident


def list_incidents(db: Session) -> list[Incident]:
    return list(db.scalars(select(Incident).order_by(Incident.created_at.asc())).all())


def create_incident(db: Session, payload: IncidentCreate) -> Incident:
    detected_at = payload.detected_at or utc_now()
    last_error: Exception | None = None

    for _ in range(5):
        incident = Incident(
            incident_id=_next_incident_id(db),
            incident_type=payload.incident_type.value,
            status=IncidentStatus.DETECTED.value,
            severity=None,
            confidence=payload.confidence,
            camera_id=payload.camera_id,
            location=payload.location,
            detected_at=detected_at,
            evidence_image=payload.evidence_image,
            evidence_video=payload.evidence_video,
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        db.add(incident)
        try:
            db.commit()
            db.refresh(incident)
            return incident
        except IntegrityError as exc:
            db.rollback()
            last_error = exc

    raise InvalidIncidentTransitionError("Unable to allocate a unique incident ID") from last_error


def verify_incident(db: Session, incident_id: str, payload: IncidentVerify) -> Incident:
    incident = get_incident_by_public_id(db, incident_id)
    if incident.status != IncidentStatus.DETECTED.value:
        raise InvalidIncidentTransitionError(
            f"Incident {incident_id} cannot be verified from status {incident.status}"
        )

    now = utc_now()
    if payload.decision is VerificationDecision.TRUE:
        incident.status = IncidentStatus.VERIFIED.value
    else:
        incident.status = IncidentStatus.FALSE_POSITIVE.value

    incident.verified_by = payload.verified_by.strip()
    incident.verified_at = now
    incident.updated_at = now
    db.commit()
    db.refresh(incident)
    return incident


def escalate_incident(db: Session, incident_id: str, payload: IncidentEscalate) -> Incident:
    incident = get_incident_by_public_id(db, incident_id)
    if incident.status != IncidentStatus.VERIFIED.value:
        raise InvalidIncidentTransitionError(
            f"Incident {incident_id} cannot be escalated from status {incident.status}"
        )

    now = utc_now()
    incident.status = IncidentStatus.ESCALATED.value
    incident.severity = payload.severity.value
    incident.escalated_at = now
    incident.updated_at = now
    db.commit()
    db.refresh(incident)
    return incident
