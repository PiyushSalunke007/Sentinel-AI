"""Runnable entry point for restricted-zone intrusion detection."""

import argparse
import os

from intrusion_detector import IncidentApiClient, RestrictedZone, RestrictedZoneIntrusionDetector
from camera_config import get_configured_camera_url


DEFAULT_CAMERA_LOCATION = os.getenv("SENTINEL_CAMERA_LOCATION", "Sentinel AI Demo Site")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/incidents")
    parser.add_argument("--camera-id", default="webcam-0")
    parser.add_argument("--location", default=DEFAULT_CAMERA_LOCATION)
    parser.add_argument("--x1", type=int, default=200)
    parser.add_argument("--y1", type=int, default=100)
    parser.add_argument("--x2", type=int, default=600)
    parser.add_argument("--y2", type=int, default=400)
    parser.add_argument("--cooldown", type=float, default=60.0)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    RestrictedZoneIntrusionDetector(
        camera_index=get_configured_camera_url(),
        zone=RestrictedZone(args.x1, args.y1, args.x2, args.y2),
        api_client=IncidentApiClient(args.api_url),
        camera_id=args.camera_id,
        location=args.location,
        cooldown_seconds=args.cooldown,
    ).run()