from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from app.models.camera import CameraConfiguration
from app.schemas.camera import validate_camera_url

CAMERA_CONFIGURATION_ID = 1
CONNECTION_TIMEOUT_SECONDS = 3
STREAM_CONTENT_TYPES = (
    "multipart/",
    "video/",
    "image/jpeg",
    "application/octet-stream",
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
)


def get_camera_configuration(db: Session) -> CameraConfiguration:
    configuration = db.get(CameraConfiguration, CAMERA_CONFIGURATION_ID)
    if configuration is None:
        raise RuntimeError("Camera configuration has not been initialized.")
    return configuration


def update_camera_configuration(db: Session, stream_url: str) -> CameraConfiguration:
    validated_url = validate_camera_url(stream_url)
    configuration = get_camera_configuration(db)
    configuration.stream_url = validated_url
    db.commit()
    db.refresh(configuration)
    return configuration


def test_camera_connection(stream_url: str) -> tuple[bool, str]:
    validated_url = validate_camera_url(stream_url)
    request = Request(validated_url, headers={"User-Agent": "Sentinel-AI-Camera-Check"})

    try:
        with urlopen(request, timeout=CONNECTION_TIMEOUT_SECONDS) as response:
            content_type = response.headers.get_content_type().lower()
            if not any(content_type.startswith(prefix) for prefix in STREAM_CONTENT_TYPES):
                return (
                    False,
                    "The URL responded, but it does not look like a video stream. "
                    "Use the camera's video endpoint (for IP Webcam, /videofeed), not its homepage.",
                )
            if not response.read(1):
                return False, "The camera endpoint closed without returning stream data."
            return True, "Camera stream endpoint responded successfully."
    except HTTPError as exc:
        return False, f"Camera endpoint returned HTTP {exc.code}."
    except (URLError, TimeoutError, OSError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, TimeoutError):
            return False, "The camera stream timed out."
        return False, f"Could not reach the camera stream: {reason}"
