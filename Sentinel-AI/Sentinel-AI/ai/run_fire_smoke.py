"""Independent real-time fire and smoke detection from the phone stream."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import cv2
from ultralytics import YOLO

from camera_config import get_configured_camera_url

MODEL_PATH = Path(__file__).resolve().parent / "models" / "fire_smoke_best.pt"
API_URL = "http://127.0.0.1:8000/api/incidents"
CONFIDENCE_THRESHOLD = 0.50
REQUIRED_CONSECUTIVE_FRAMES = 5
INCIDENT_COOLDOWN_SECONDS = 30.0
EVIDENCE_DIRECTORY = Path(__file__).resolve().parents[1] / "storage" / "evidence"
CAMERA_ID = "PHONE-CAM-01"
CAMERA_LOCATION = os.getenv("SENTINEL_CAMERA_LOCATION", "Sentinel AI Demo Site")
WINDOW_NAME = "Sentinel AI - Fire and Smoke Detection"
RECONNECT_DELAY_SECONDS = 2.0
STREAM_READ_FAILURE_LIMIT = 10


class IncidentApiClient:
    def __init__(self, endpoint: str = API_URL, timeout: float = 5.0) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def create_incident(self, incident_type: str, confidence: float, evidence_image: Path) -> dict[str, Any]:
        payload = {
            "incident_type": incident_type,
            "camera_id": CAMERA_ID,
            "location": CAMERA_LOCATION,
            "confidence": confidence,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "evidence_image": str(evidence_image),
            "evidence_video": None,
        }
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class FireSmokeDetector:
    def __init__(self, model_path: Path = MODEL_PATH, api_client: IncidentApiClient | None = None) -> None:
        if not model_path.exists():
            raise FileNotFoundError(f"Fire/smoke model not found: {model_path}")

        self.model = YOLO(str(model_path))
        self._validate_model_classes()
        self.api_client = api_client or IncidentApiClient()
        self.consecutive_frames = {"FIRE": 0, "SMOKE": 0}
        self.last_incident_at: dict[str, float] = {}
        self.status_message = "Waiting for detections"

    def _validate_model_classes(self) -> None:
        model_names = {str(name).lower() for name in self.model.names.values()}
        if not {"fire", "smoke"}.issubset(model_names):
            raise ValueError(f"Model must contain fire and smoke classes; found {self.model.names}")

    def run(self, stream_url: str | None = None) -> None:
        stream_url = stream_url or get_configured_camera_url()
        camera = cv2.VideoCapture(stream_url)
        if not camera.isOpened():
            camera.release()
            raise RuntimeError(f"Could not open phone stream: {stream_url}")

        print(f"Opened phone stream: {stream_url}")
        previous_frame_time = time.perf_counter()
        failed_reads = 0
        try:
            while True:
                success, frame = camera.read()
                if not success:
                    failed_reads += 1
                    self.status_message = f"Stream read failed ({failed_reads}/{STREAM_READ_FAILURE_LIMIT})"
                    if failed_reads >= STREAM_READ_FAILURE_LIMIT:
                        print("Phone stream disconnected; stopping detector.")
                        break
                    time.sleep(RECONNECT_DELAY_SECONDS)
                    continue

                failed_reads = 0
                processed_frame = self._process_frame(frame)
                current_time = time.perf_counter()
                elapsed = current_time - previous_frame_time
                fps = 1.0 / elapsed if elapsed > 0 else 0.0
                previous_frame_time = current_time
                cv2.putText(processed_frame, f"FPS: {fps:.1f}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2, cv2.LINE_AA)
                cv2.putText(processed_frame, self.status_message, (10, 62), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2, cv2.LINE_AA)
                cv2.imshow(WINDOW_NAME, processed_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        except KeyboardInterrupt:
            print("Detector stopped by Ctrl+C.")
        finally:
            camera.release()
            cv2.destroyAllWindows()

    def _process_frame(self, frame: Any) -> Any:
        try:
            results = self.model(frame, conf=CONFIDENCE_THRESHOLD, verbose=False)
        except Exception as exc:
            self.status_message = f"Inference error: {exc}"
            return frame

        best_detections: dict[str, tuple[float, tuple[int, int, int, int]]] = {}
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                confidence = float(box.conf[0].cpu())
                class_id = int(box.cls[0].cpu())
                label = str(result.names[class_id]).lower()
                incident_type = label.upper()
                if label not in {"fire", "smoke"} or confidence < CONFIDENCE_THRESHOLD:
                    continue
                coordinates = tuple(int(value) for value in box.xyxy[0].cpu().tolist())
                if incident_type not in best_detections or confidence > best_detections[incident_type][0]:
                    best_detections[incident_type] = (confidence, coordinates)

        for incident_type in ("FIRE", "SMOKE"):
            detection = best_detections.get(incident_type)
            self.consecutive_frames[incident_type] = self.consecutive_frames[incident_type] + 1 if detection else 0
            if detection:
                confidence, (x1, y1, x2, y2) = detection
                color = (0, 0, 255) if incident_type == "FIRE" else (255, 200, 0)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, f"{incident_type} {confidence:.2f}", (x1, max(y1 - 10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
                if self.consecutive_frames[incident_type] >= REQUIRED_CONSECUTIVE_FRAMES:
                    self._confirm_incident(frame, incident_type, confidence)

        counters = " | ".join(f"{kind}: {self.consecutive_frames[kind]}/{REQUIRED_CONSECUTIVE_FRAMES}" for kind in ("FIRE", "SMOKE"))
        cv2.putText(frame, counters, (10, frame.shape[0] - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
        return frame

    def _confirm_incident(self, frame: Any, incident_type: str, confidence: float) -> None:
        now = time.monotonic()
        last_created = self.last_incident_at.get(incident_type)
        if last_created is not None and now - last_created < INCIDENT_COOLDOWN_SECONDS:
            remaining = INCIDENT_COOLDOWN_SECONDS - (now - last_created)
            self.status_message = f"{incident_type} confirmed; cooldown {remaining:.0f}s"
            return

        evidence_image = self._save_evidence(frame, incident_type)
        if evidence_image is None:
            self.status_message = f"{incident_type} confirmed; evidence save failed"
            return

        try:
            incident = self.api_client.create_incident(incident_type, confidence, evidence_image)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            self.status_message = f"{incident_type} confirmed; API failed"
            print(f"Could not create {incident_type} incident: {exc}")
            return

        self.last_incident_at[incident_type] = now
        incident_id = incident.get("incident_id", "<unknown>")
        self.status_message = f"Incident created: {incident_type} {incident_id}"
        print(f"Created {incident_type} incident {incident_id}")

    @staticmethod
    def _save_evidence(frame: Any, incident_type: str) -> Path | None:
        EVIDENCE_DIRECTORY.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        evidence_path = EVIDENCE_DIRECTORY / f"{incident_type.lower()}_{timestamp}.jpg"
        return evidence_path if cv2.imwrite(str(evidence_path), frame) else None


def main() -> None:
    try:
        FireSmokeDetector().run()
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        print(f"Fire/smoke detector could not start: {exc}")


if __name__ == "__main__":
    main()