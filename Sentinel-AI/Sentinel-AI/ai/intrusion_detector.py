"""Restricted-zone intrusion detection using YOLO tracking and a webcam."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import cv2
from ultralytics import YOLO


MODEL_NAME = "yolo11n.pt"
PERSON_CLASS_ID = 0
DEFAULT_CAMERA_INDEX = 0
DEFAULT_API_URL = "http://127.0.0.1:8000/api/incidents"
DEFAULT_EVIDENCE_DIRECTORY = Path("storage") / "evidence"
DEFAULT_CAMERA_LOCATION = os.getenv("SENTINEL_CAMERA_LOCATION", "Sentinel AI Demo Site")
WINDOW_NAME = "Sentinel AI - Restricted Zone Intrusion"
RESTRICTED_ZONE_FRAME_RATIO = 0.45


@dataclass(frozen=True)
class RestrictedZone:
    """A rectangular zone represented by its top-left and bottom-right corners."""

    x1: int = 200
    y1: int = 100
    x2: int = 600
    y2: int = 400

    @classmethod
    def centered_for_frame(cls, frame_width: int, frame_height: int) -> "RestrictedZone":
        zone_width = int(frame_width * RESTRICTED_ZONE_FRAME_RATIO)
        zone_height = int(frame_height * RESTRICTED_ZONE_FRAME_RATIO)
        x1 = (frame_width - zone_width) // 2
        y1 = (frame_height - zone_height) // 2
        return cls(x1, y1, x1 + zone_width, y1 + zone_height)

    def contains(self, x: int, y: int) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2

    def draw(self, frame: Any) -> None:
        cv2.rectangle(
            frame,
            (self.x1, self.y1),
            (self.x2, self.y2),
            (0, 0, 255),
            2,
        )
        cv2.putText(
            frame,
            "RESTRICTED ZONE",
            (self.x1, max(self.y1 - 10, 24)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2,
            cv2.LINE_AA,
        )


class IncidentApiClient:
    """Small client for the existing incident creation endpoint."""

    def __init__(self, endpoint: str = DEFAULT_API_URL, timeout: float = 5.0) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def create_intrusion_incident(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class RestrictedZoneIntrusionDetector:
    """Track people and create one DETECTED incident per qualifying zone entry."""

    def __init__(
        self,
        model_name: str = MODEL_NAME,
        camera_index: int = DEFAULT_CAMERA_INDEX,
        zone: RestrictedZone | None = None,
        api_client: IncidentApiClient | None = None,
        camera_id: str = "webcam-0",
        location: str = DEFAULT_CAMERA_LOCATION,
        cooldown_seconds: float = 60.0,
        evidence_directory: Path = DEFAULT_EVIDENCE_DIRECTORY,
    ) -> None:
        self.model = YOLO(model_name)
        self.camera_index = camera_index
        self.zone = zone or RestrictedZone()
        self.api_client = api_client or IncidentApiClient()
        self.camera_id = camera_id
        self.location = location
        self.cooldown_seconds = cooldown_seconds
        self.evidence_directory = evidence_directory
        self._inside_tracks: set[int] = set()
        self._last_incident_by_track: dict[int, float] = {}

    def run(self) -> None:
        """Run the webcam loop until Q is pressed."""
        camera = cv2.VideoCapture(self.camera_index)
        if not camera.isOpened():
            camera.release()
            raise RuntimeError(f"Could not open camera source: {self.camera_index}.")

        previous_frame_time = time.perf_counter()
        try:
            while True:
                success, frame = camera.read()
                if not success:
                    print("Could not read a frame from the webcam.")
                    break

                frame_height, frame_width = frame.shape[:2]
                self.zone = RestrictedZone.centered_for_frame(frame_width, frame_height)

                # persist=True keeps a stable tracker ID for each person across frames.
                results = self.model.track(
                    frame,
                    persist=True,
                    classes=[PERSON_CLASS_ID],
                    verbose=False,
                )
                self._process_results(frame, results)
                self.zone.draw(frame)

                current_frame_time = time.perf_counter()
                elapsed = current_frame_time - previous_frame_time
                fps = 1.0 / elapsed if elapsed > 0 else 0.0
                previous_frame_time = current_frame_time
                cv2.putText(
                    frame,
                    f"FPS: {fps:.1f}",
                    (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 0),
                    2,
                    cv2.LINE_AA,
                )

                cv2.imshow(WINDOW_NAME, frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            camera.release()
            cv2.destroyAllWindows()

    def _process_results(self, frame: Any, results: Any) -> None:
        currently_inside: set[int] = set()
        for result in results:
            if result.boxes is None or result.boxes.id is None:
                continue

            track_ids = result.boxes.id.int().cpu().tolist()
            for box, track_id in zip(result.boxes, track_ids):
                x1, y1, x2, y2 = map(int, box.xyxy[0].cpu().tolist())
                center_x = (x1 + x2) // 2
                center_y = (y1 + y2) // 2
                confidence = float(box.conf[0].cpu())
                is_inside = self.zone.contains(center_x, center_y)
                if is_inside:
                    currently_inside.add(track_id)

                color = (0, 0, 255) if is_inside else (0, 255, 0)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.circle(frame, (center_x, center_y), 4, color, -1)
                cv2.putText(
                    frame,
                    f"person #{track_id} {confidence:.2f}",
                    (x1, max(y1 - 10, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    color,
                    2,
                    cv2.LINE_AA,
                )

                entered_zone = is_inside and track_id not in self._inside_tracks
                if entered_zone and self._can_create_incident(track_id):
                    self._create_incident(frame, track_id, confidence)

        self._inside_tracks = currently_inside

    def _can_create_incident(self, track_id: int) -> bool:
        now = time.monotonic()
        last_incident = self._last_incident_by_track.get(track_id)
        if last_incident is not None and now - last_incident < self.cooldown_seconds:
            return False
        self._last_incident_by_track[track_id] = now
        return True

    def _create_incident(self, frame: Any, track_id: int, confidence: float) -> None:
        evidence_image = self._save_evidence(frame, track_id)
        payload: dict[str, Any] = {
            "incident_type": "INTRUSION",
            "camera_id": self.camera_id,
            "location": self.location,
            "confidence": confidence,
            "detected_at": datetime.now(timezone.utc).isoformat(),
        }
        if evidence_image is not None:
            payload["evidence_image"] = str(evidence_image)

        try:
            incident = self.api_client.create_intrusion_incident(payload)
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            print(f"Could not create intrusion incident for track {track_id}: {exc}")
            return

        print(f"Created intrusion incident {incident.get('incident_id', '<unknown>')}")

    def _save_evidence(self, frame: Any, track_id: int) -> Path | None:
        self.evidence_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        evidence_path = self.evidence_directory / f"intrusion_{track_id}_{timestamp}.jpg"
        if cv2.imwrite(str(evidence_path), frame):
            return evidence_path
        return None