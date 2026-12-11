import pytest
from fastapi.testclient import TestClient
from urllib.error import URLError

from ai import camera_config as ai_camera_config
from app import database
from app.api import camera as camera_api
from app.config import settings
from app.main import app
from app.services import camera as camera_service

DEFAULT_CAMERA_URL = settings.camera_stream_url


def test_camera_configuration_has_default_and_persists(client: TestClient) -> None:
    initial = client.get("/api/camera")
    assert initial.status_code == 200
    assert initial.json() == {"stream_url": DEFAULT_CAMERA_URL}

    updated_url = "http://192.168.0.42:8080/videofeed"
    response = client.put("/api/camera", json={"stream_url": updated_url})
    assert response.status_code == 200
    assert response.json() == {"stream_url": updated_url}

    database.init_db()
    assert client.get("/api/camera").json() == {"stream_url": updated_url}


@pytest.mark.parametrize(
    "stream_url",
    [
        "http://192.168.0.105:8080/",
        "ftp://192.168.0.105:8080/videofeed",
        "http://user:password@192.168.0.105:8080/videofeed",
        "not a url",
    ],
)
def test_camera_configuration_rejects_invalid_urls(client: TestClient, stream_url: str) -> None:
    response = client.put("/api/camera", json={"stream_url": stream_url})
    assert response.status_code == 422


def test_camera_connection_test_reports_reachable_stream(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        camera_api,
        "test_camera_connection",
        lambda stream_url: (True, "Camera stream endpoint responded successfully."),
    )

    response = client.post("/api/camera/test", json={"stream_url": DEFAULT_CAMERA_URL})
    assert response.status_code == 200
    assert response.json() == {
        "reachable": True,
        "message": "Camera stream endpoint responded successfully.",
    }


def test_camera_connection_test_reports_unreachable_stream(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        camera_api,
        "test_camera_connection",
        lambda stream_url: (False, "The camera stream timed out."),
    )

    response = client.post("/api/camera/test", json={"stream_url": DEFAULT_CAMERA_URL})
    assert response.status_code == 200
    assert response.json() == {"reachable": False, "message": "The camera stream timed out."}


def test_stream_probe_accepts_video_content_type(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeHeaders:
        def get_content_type(self) -> str:
            return "multipart/x-mixed-replace"

    class FakeResponse:
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self, _size: int) -> bytes:
            return b"--frame"

    monkeypatch.setattr(camera_service, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    assert camera_service.test_camera_connection(DEFAULT_CAMERA_URL) == (
        True,
        "Camera stream endpoint responded successfully.",
    )


def test_stream_probe_rejects_camera_homepage(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeHeaders:
        def get_content_type(self) -> str:
            return "text/html"

    class FakeResponse:
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

    monkeypatch.setattr(camera_service, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    reachable, message = camera_service.test_camera_connection(DEFAULT_CAMERA_URL)
    assert not reachable
    assert "/videofeed" in message


def test_stream_probe_reports_timeout_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    def timeout(*_args, **_kwargs):
        raise URLError(TimeoutError())

    monkeypatch.setattr(camera_service, "urlopen", timeout)
    assert camera_service.test_camera_connection(DEFAULT_CAMERA_URL) == (
        False,
        "The camera stream timed out.",
    )


def test_detector_reads_url_from_local_configuration_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self) -> bytes:
            return b'{"stream_url":"http://192.168.0.44:8080/video"}'

    monkeypatch.setattr(ai_camera_config, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    assert ai_camera_config.get_configured_camera_url() == "http://192.168.0.44:8080/video"


def test_camera_configuration_is_local_client_only() -> None:
    with TestClient(app, client=("192.168.1.20", 50000)) as external_client:
        response = external_client.get("/api/camera")
    assert response.status_code == 403
