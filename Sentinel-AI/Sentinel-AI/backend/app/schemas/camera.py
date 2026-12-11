from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


def validate_camera_url(value: str) -> str:
    stream_url = value.strip()
    if not stream_url or len(stream_url) > 2048:
        raise ValueError("Enter a camera stream URL up to 2048 characters long.")
    if any(character.isspace() for character in stream_url):
        raise ValueError("The camera URL cannot contain whitespace.")

    try:
        parsed = urlsplit(stream_url)
        hostname = parsed.hostname
        parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid camera stream URL.") from exc

    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or parsed.path in {"", "/"}
    ):
        raise ValueError(
            "Use a full HTTP or HTTPS camera stream endpoint, such as "
            "http://192.168.0.105:8080/videofeed (not the camera homepage)."
        )
    return stream_url


class CameraConfigurationUpdate(BaseModel):
    stream_url: str = Field(min_length=1, max_length=2048)

    @field_validator("stream_url")
    @classmethod
    def validate_stream_url(cls, value: str) -> str:
        return validate_camera_url(value)


class CameraConfigurationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stream_url: str


class CameraConnectionTest(BaseModel):
    stream_url: str = Field(min_length=1, max_length=2048)

    @field_validator("stream_url")
    @classmethod
    def validate_stream_url(cls, value: str) -> str:
        return validate_camera_url(value)


class CameraConnectionResult(BaseModel):
    reachable: bool
    message: str
