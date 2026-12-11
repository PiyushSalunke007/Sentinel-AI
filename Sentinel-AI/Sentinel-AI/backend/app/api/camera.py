import ipaddress

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.camera import CameraConfiguration
from app.schemas.camera import (
    CameraConfigurationRead,
    CameraConfigurationUpdate,
    CameraConnectionResult,
    CameraConnectionTest,
)
from app.services.camera import get_camera_configuration, test_camera_connection, update_camera_configuration

router = APIRouter(prefix="/api/camera", tags=["camera"])


def require_local_client(request: Request) -> None:
    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Camera configuration is available only to local clients.",
        )


@router.get("", response_model=CameraConfigurationRead, dependencies=[Depends(require_local_client)])
def read_camera_configuration(db: Session = Depends(get_db)) -> CameraConfiguration:
    return get_camera_configuration(db)


@router.put("", response_model=CameraConfigurationRead, dependencies=[Depends(require_local_client)])
def save_camera_configuration(
    payload: CameraConfigurationUpdate,
    db: Session = Depends(get_db),
) -> CameraConfiguration:
    return update_camera_configuration(db, payload.stream_url)


@router.post(
    "/test",
    response_model=CameraConnectionResult,
    dependencies=[Depends(require_local_client)],
)
def test_camera_configuration(payload: CameraConnectionTest) -> CameraConnectionResult:
    reachable, message = test_camera_connection(payload.stream_url)
    return CameraConnectionResult(reachable=reachable, message=message)
