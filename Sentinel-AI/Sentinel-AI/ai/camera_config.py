"""Read the configured camera stream from the local Sentinel backend."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

CAMERA_CONFIGURATION_URL = os.getenv(
    "SENTINEL_CAMERA_CONFIG_URL",
    "http://127.0.0.1:8000/api/camera",
)


def get_configured_camera_url() -> str:
    try:
        with urlopen(CAMERA_CONFIGURATION_URL, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Could not read camera settings from the local Sentinel backend. "
            "Start the backend and save a camera URL before launching this detector."
        ) from exc

    stream_url = payload.get("stream_url") if isinstance(payload, dict) else None
    if not isinstance(stream_url, str) or not stream_url:
        raise RuntimeError("The Sentinel backend returned an invalid camera configuration.")
    return stream_url
