from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.incident import IncidentCreate, IncidentEscalate, IncidentRead, IncidentVerify
from app.services.incidents import (
    IncidentNotFoundError,
    InvalidIncidentTransitionError,
    create_incident,
    escalate_incident,
    get_incident_by_public_id,
    list_incidents,
    verify_incident,
)

router = APIRouter(prefix="/api", tags=["incidents"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, IncidentNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    if isinstance(exc, InvalidIncidentTransitionError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/incidents", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
def create_incident_endpoint(payload: IncidentCreate, db: Session = Depends(get_db)) -> IncidentRead:
    return IncidentRead.model_validate(create_incident(db, payload))


@router.get("/incidents", response_model=list[IncidentRead])
def list_incidents_endpoint(db: Session = Depends(get_db)) -> list[IncidentRead]:
    return [IncidentRead.model_validate(item) for item in list_incidents(db)]


@router.get("/incidents/{incident_id}", response_model=IncidentRead)
def get_incident_endpoint(incident_id: str, db: Session = Depends(get_db)) -> IncidentRead:
    try:
        return IncidentRead.model_validate(get_incident_by_public_id(db, incident_id))
    except IncidentNotFoundError as exc:
        raise _http_error(exc) from exc


@router.post("/incidents/{incident_id}/verify", response_model=IncidentRead)
def verify_incident_endpoint(
    incident_id: str,
    payload: IncidentVerify,
    db: Session = Depends(get_db),
) -> IncidentRead:
    try:
        return IncidentRead.model_validate(verify_incident(db, incident_id, payload))
    except (IncidentNotFoundError, InvalidIncidentTransitionError) as exc:
        raise _http_error(exc) from exc


@router.post("/incidents/{incident_id}/escalate", response_model=IncidentRead)
def escalate_incident_endpoint(
    incident_id: str,
    payload: IncidentEscalate,
    db: Session = Depends(get_db),
) -> IncidentRead:
    try:
        return IncidentRead.model_validate(escalate_incident(db, incident_id, payload))
    except (IncidentNotFoundError, InvalidIncidentTransitionError) as exc:
        raise _http_error(exc) from exc
