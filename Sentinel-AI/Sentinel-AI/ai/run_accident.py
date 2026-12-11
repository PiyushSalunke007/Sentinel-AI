"""Vision-based vehicle accident candidate detection from the phone stream.

This detector uses image-space motion and vehicle interactions to identify
accident candidates. A single camera cannot establish physical collision with
certainty, so human verification is required before severity and escalation.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import cv2
from ultralytics import YOLO

if __package__:
    from .camera_config import get_configured_camera_url
else:
    from camera_config import get_configured_camera_url

MODEL_PATH = Path(__file__).resolve().parents[1] / "yolo11n.pt"
API_URL = "http://127.0.0.1:8000/api/incidents"
EVIDENCE_DIRECTORY = Path(__file__).resolve().parents[1] / "storage" / "evidence"
CAMERA_ID = "PHONE-CAM-01"
CAMERA_LOCATION = os.getenv("SENTINEL_CAMERA_LOCATION", "Sentinel AI Demo Site")
WINDOW_NAME = "Sentinel AI - Vehicle Accident Detection"

CONFIDENCE_THRESHOLD = 0.50
REQUIRED_COLLISION_FRAMES = 3
REQUIRED_POST_EVENT_FRAMES = 5
INCIDENT_COOLDOWN_SECONDS = 30.0
STATIONARY_SPEED_THRESHOLD = 0.35
COLLISION_DISTANCE_THRESHOLD = 2.0
IOU_THRESHOLD = 0.05
SUDDEN_DECELERATION_RATIO = 0.45
SUDDEN_DIRECTION_CHANGE_DEGREES = 55.0
MIN_SPEED_FOR_MOTION_CHANGE = 0.75
HISTORY_LENGTH = 12
STREAM_READ_FAILURE_LIMIT = 10
RECONNECT_DELAY_SECONDS = 2.0

VEHICLE_CLASSES = {
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}


@dataclass
class VehicleObservation:
    track_id: int
    class_name: str
    confidence: float
    center_x: float
    center_y: float
    width: float
    height: float
    timestamp: float
    frame_index: int
    displacement: float = 0.0
    normalized_speed: float = 0.0
    speed_change: float = 0.0
    direction_change: float = 0.0

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (
            self.center_x - self.width / 2,
            self.center_y - self.height / 2,
            self.center_x + self.width / 2,
            self.center_y + self.height / 2,
        )


@dataclass
class TrackHistory:
    observations: deque[VehicleObservation] = field(
        default_factory=lambda: deque(maxlen=HISTORY_LENGTH)
    )

    def add(self, observation: VehicleObservation) -> VehicleObservation:
        previous = self.observations[-1] if self.observations else None
        if previous is not None:
            elapsed = max(observation.timestamp - previous.timestamp, 1e-3)
            dx = observation.center_x - previous.center_x
            dy = observation.center_y - previous.center_y
            observation.displacement = math.hypot(dx, dy)
            scale = max((previous.height + observation.height) / 2, 1.0)
            observation.normalized_speed = observation.displacement / scale / elapsed
            observation.speed_change = previous.normalized_speed - observation.normalized_speed
            if len(self.observations) >= 2:
                before_previous = self.observations[-2]
                old_dx = previous.center_x - before_previous.center_x
                old_dy = previous.center_y - before_previous.center_y
                observation.direction_change = direction_change_degrees(
                    old_dx,
                    old_dy,
                    dx,
                    dy,
                )
        self.observations.append(observation)
        return observation


@dataclass
class CollisionState:
    track_ids: tuple[int, int]
    collision_frames: int = 0
    post_event_frames: int = 0
    last_seen_frame: int = 0
    max_overlap_signal: float = 0.0
    max_motion_signal: float = 0.0
    confirmed: bool = False
    reported: bool = False
    confirmation_confidence: float = 0.0


def direction_change_degrees(
    previous_dx: float,
    previous_dy: float,
    current_dx: float,
    current_dy: float,
) -> float:
    previous_magnitude = math.hypot(previous_dx, previous_dy)
    current_magnitude = math.hypot(current_dx, current_dy)
    if previous_magnitude == 0 or current_magnitude == 0:
        return 0.0
    cosine = (
        previous_dx * current_dx + previous_dy * current_dy
    ) / (previous_magnitude * current_magnitude)
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def intersection_over_union(
    first: VehicleObservation,
    second: VehicleObservation,
) -> float:
    first_x1, first_y1, first_x2, first_y2 = first.bbox
    second_x1, second_y1, second_x2, second_y2 = second.bbox
    intersection_width = max(0.0, min(first_x2, second_x2) - max(first_x1, second_x1))
    intersection_height = max(0.0, min(first_y2, second_y2) - max(first_y1, second_y1))
    intersection = intersection_width * intersection_height
    first_area = max(0.0, first_x2 - first_x1) * max(0.0, first_y2 - first_y1)
    second_area = max(0.0, second_x2 - second_x1) * max(0.0, second_y2 - second_y1)
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def motion_change_signal(vehicle: VehicleObservation) -> float:
    if vehicle.speed_change > 0 and vehicle.normalized_speed <= (
        vehicle.speed_change * SUDDEN_DECELERATION_RATIO
    ):
        deceleration_signal = min(
            1.0,
            vehicle.speed_change / max(vehicle.normalized_speed, 1e-6),
        )
    else:
        deceleration_signal = 0.0
    direction_signal = (
        min(1.0, vehicle.direction_change / SUDDEN_DIRECTION_CHANGE_DEGREES)
        if vehicle.normalized_speed >= MIN_SPEED_FOR_MOTION_CHANGE
        else 0.0
    )
    return max(deceleration_signal, direction_signal)


class IncidentApiClient:
    def __init__(self, endpoint: str = API_URL, timeout: float = 5.0) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def create_accident_incident(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class AccidentDetector:
    def __init__(
        self,
        model_path: Path = MODEL_PATH,
        api_client: IncidentApiClient | None = None,
        camera_id: str = CAMERA_ID,
        location: str = CAMERA_LOCATION,
        evidence_directory: Path = EVIDENCE_DIRECTORY,
    ) -> None:
        self.model = YOLO(str(model_path))
        self.api_client = api_client or IncidentApiClient()
        self.camera_id = camera_id
        self.location = location
        self.evidence_directory = evidence_directory
        self.track_histories: dict[int, TrackHistory] = {}
        self.collision_states: dict[tuple[int, int], CollisionState] = {}
        self.last_incident_at: float | None = None
        self.frame_index = 0
        self.event_state = "NORMAL TRAFFIC"
        self.status_message = "Waiting for vehicle detections"
        self._last_frame: Any | None = None

    def run(self, stream_url: str | None = None, prerecorded: bool = False) -> None:
        stream_url = stream_url or get_configured_camera_url()
        camera = cv2.VideoCapture(stream_url)
        if not camera.isOpened():
            camera.release()
            source_type = "prerecorded video" if prerecorded else "phone stream"
            raise RuntimeError(f"Could not open {source_type}: {stream_url}")

        source_type = "prerecorded video" if prerecorded else "phone stream"
        print(f"Opened {source_type}: {stream_url}")
        previous_frame_time = time.perf_counter()
        failed_reads = 0
        try:
            while True:
                success, frame = camera.read()
                if not success:
                    if prerecorded:
                        print("Prerecorded video finished.")
                        break
                    failed_reads += 1
                    self.status_message = (
                        f"Stream read failed ({failed_reads}/{STREAM_READ_FAILURE_LIMIT})"
                    )
                    if failed_reads >= STREAM_READ_FAILURE_LIMIT:
                        raise RuntimeError("Phone stream repeatedly failed to provide frames")
                    time.sleep(RECONNECT_DELAY_SECONDS)
                    continue

                failed_reads = 0
                annotated = self._process_frame(frame)
                current_time = time.perf_counter()
                elapsed = max(current_time - previous_frame_time, 1e-6)
                previous_frame_time = current_time
                fps = 1.0 / elapsed
                self._draw_status(annotated, fps)
                cv2.imshow(WINDOW_NAME, annotated)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        except KeyboardInterrupt:
            print("Accident detector stopped by Ctrl+C.")
        finally:
            camera.release()
            cv2.destroyAllWindows()

    def _process_frame(self, frame: Any) -> Any:
        self.frame_index += 1
        timestamp = time.monotonic()
        try:
            results = self.model.track(
                frame,
                persist=True,
                classes=list(VEHICLE_CLASSES),
                conf=CONFIDENCE_THRESHOLD,
                verbose=False,
            )
        except Exception as exc:
            self.event_state = "NORMAL TRAFFIC"
            self.status_message = f"Inference error: {exc}"
            return frame

        vehicles = self._read_vehicles(results, timestamp)
        for vehicle in vehicles:
            self._draw_vehicle(frame, vehicle)

        candidate = self._update_collision_states(vehicles)
        if candidate is not None:
            self._draw_pair(frame, candidate, vehicles)
        self._remove_stale_collision_states()
        self._last_frame = frame.copy()
        return frame

    def _read_vehicles(self, results: Any, timestamp: float) -> list[VehicleObservation]:
        vehicles: list[VehicleObservation] = []
        for result in results:
            if result.boxes is None or result.boxes.id is None:
                continue
            track_ids = result.boxes.id.int().cpu().tolist()
            for box, track_id in zip(result.boxes, track_ids):
                class_id = int(box.cls[0].cpu())
                if class_id not in VEHICLE_CLASSES:
                    continue
                x1, y1, x2, y2 = box.xyxy[0].cpu().tolist()
                history = self.track_histories.setdefault(int(track_id), TrackHistory())
                observation = history.add(
                    VehicleObservation(
                        track_id=int(track_id),
                        class_name=VEHICLE_CLASSES[class_id],
                        confidence=float(box.conf[0].cpu()),
                        center_x=(x1 + x2) / 2,
                        center_y=(y1 + y2) / 2,
                        width=max(0.0, x2 - x1),
                        height=max(0.0, y2 - y1),
                        timestamp=timestamp,
                        frame_index=self.frame_index,
                    )
                )
                vehicles.append(observation)
        return vehicles

    def _update_collision_states(
        self,
        vehicles: list[VehicleObservation],
    ) -> CollisionState | None:
        current_candidate: CollisionState | None = None
        for first_index, first in enumerate(vehicles):
            for second in vehicles[first_index + 1 :]:
                pair = tuple(sorted((first.track_id, second.track_id)))
                distance = math.hypot(
                    first.center_x - second.center_x,
                    first.center_y - second.center_y,
                )
                normalized_distance = distance / max((first.height + second.height) / 2, 1.0)
                overlap = intersection_over_union(first, second)
                near_overlap = (
                    overlap >= IOU_THRESHOLD
                    or normalized_distance <= COLLISION_DISTANCE_THRESHOLD
                )
                previous_distance = self._previous_pair_distance(pair)
                approaching = previous_distance is not None and distance < previous_distance
                motion_signal = max(
                    motion_change_signal(first), motion_change_signal(second)
                )
                is_candidate = approaching and near_overlap and motion_signal > 0
                state = self.collision_states.setdefault(pair, CollisionState(pair))
                state.last_seen_frame = self.frame_index
                if is_candidate:
                    state.collision_frames += 1
                    state.max_overlap_signal = max(
                        state.max_overlap_signal,
                        min(1.0, overlap / max(IOU_THRESHOLD, 1e-6)),
                    )
                    state.max_motion_signal = max(state.max_motion_signal, motion_signal)
                elif not state.confirmed:
                    state.collision_frames = 0
                    state.post_event_frames = 0

                if state.collision_frames >= REQUIRED_COLLISION_FRAMES:
                    state.confirmed = True
                    self.event_state = "POSSIBLE COLLISION"

                if state.confirmed and not self._cooldown_active():
                    stationary = any(
                        vehicle.track_id in state.track_ids
                        and vehicle.normalized_speed <= STATIONARY_SPEED_THRESHOLD
                        for vehicle in vehicles
                    )
                    state.post_event_frames = (
                        state.post_event_frames + 1 if stationary else 0
                    )
                    if (
                        state.post_event_frames >= REQUIRED_POST_EVENT_FRAMES
                        and not state.reported
                    ):
                        state.confirmation_confidence = self._event_confidence(
                            state,
                            first,
                            second,
                        )
                        self._confirm_accident(state, vehicles)

                if state.confirmed and (
                    current_candidate is None
                    or state.post_event_frames > current_candidate.post_event_frames
                ):
                    current_candidate = state

        if self._cooldown_active():
            self.event_state = "COOLDOWN"
        elif current_candidate is None:
            self.event_state = "NORMAL TRAFFIC"
        return current_candidate

    def _previous_pair_distance(self, pair: tuple[int, int]) -> float | None:
        first_history = self.track_histories.get(pair[0])
        second_history = self.track_histories.get(pair[1])
        if not first_history or not second_history:
            return None
        if len(first_history.observations) < 2 or len(second_history.observations) < 2:
            return None
        first = first_history.observations[-2]
        second = second_history.observations[-2]
        return math.hypot(first.center_x - second.center_x, first.center_y - second.center_y)

    def _remove_stale_collision_states(self) -> None:
        oldest_frame = self.frame_index - HISTORY_LENGTH
        self.collision_states = {
            pair: state
            for pair, state in self.collision_states.items()
            if state.last_seen_frame >= oldest_frame
        }

    def _cooldown_active(self) -> bool:
        return (
            self.last_incident_at is not None
            and time.monotonic() - self.last_incident_at < INCIDENT_COOLDOWN_SECONDS
        )

    def _event_confidence(
        self,
        state: CollisionState,
        first: VehicleObservation,
        second: VehicleObservation,
    ) -> float:
        detection_signal = (first.confidence + second.confidence) / 2
        overlap_signal = min(1.0, state.max_overlap_signal)
        motion_signal = min(1.0, state.max_motion_signal)
        stationary_signal = min(
            1.0,
            state.post_event_frames / REQUIRED_POST_EVENT_FRAMES,
        )
        return round(
            max(
                0.0,
                min(
                    1.0,
                    0.25 * detection_signal
                    + 0.25 * overlap_signal
                    + 0.30 * motion_signal
                    + 0.20 * stationary_signal,
                ),
            ),
            3,
        )

    def _confirm_accident(
        self,
        state: CollisionState,
        vehicles: list[VehicleObservation],
    ) -> None:
        if state.reported:
            return
        state.reported = True
        self.event_state = "ACCIDENT CONFIRMED"
        confidence = state.confirmation_confidence
        evidence_image = self._save_evidence(confidence)
        if evidence_image is None:
            self.status_message = "Accident confirmed; evidence save failed"
            return

        payload = {
            "incident_type": "ACCIDENT",
            "camera_id": self.camera_id,
            "location": self.location,
            "confidence": confidence,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "evidence_image": str(evidence_image),
            "evidence_video": None,
        }
        try:
            incident = self.api_client.create_accident_incident(payload)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            self.status_message = f"Accident confirmed; API failed: {exc}"
            print(f"Could not create accident incident: {exc}")
            return

        self.last_incident_at = time.monotonic()
        self.status_message = f"Incident created: {incident.get('incident_id', '<unknown>')}"
        print(f"Created ACCIDENT incident {incident.get('incident_id', '<unknown>')}")

    def _save_evidence(self, confidence: float) -> Path | None:
        if self._last_frame is None:
            return None
        self.evidence_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        evidence_path = self.evidence_directory / f"accident_{timestamp}.jpg"
        evidence_frame = self._last_frame.copy()
        cv2.putText(
            evidence_frame,
            f"ACCIDENT CONFIRMED confidence={confidence:.3f}",
            (10, 92),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2,
            cv2.LINE_AA,
        )
        return evidence_path if cv2.imwrite(str(evidence_path), evidence_frame) else None

    def _draw_vehicle(self, frame: Any, vehicle: VehicleObservation) -> None:
        x1, y1, x2, y2 = map(int, vehicle.bbox)
        color = (0, 255, 0)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.circle(frame, (int(vehicle.center_x), int(vehicle.center_y)), 4, color, -1)
        label = (
            f"{vehicle.class_name} #{vehicle.track_id} {vehicle.confidence:.2f} "
            f"v={vehicle.normalized_speed:.2f}"
        )
        cv2.putText(
            frame,
            label,
            (x1, max(y1 - 10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            2,
            cv2.LINE_AA,
        )

    def _draw_pair(
        self,
        frame: Any,
        state: CollisionState,
        vehicles: list[VehicleObservation],
    ) -> None:
        involved = [vehicle for vehicle in vehicles if vehicle.track_id in state.track_ids]
        if not involved:
            return
        center_x = int(sum(vehicle.center_x for vehicle in involved) / len(involved))
        center_y = int(sum(vehicle.center_y for vehicle in involved) / len(involved))
        text = (
            f"{self.event_state} pair={state.track_ids} "
            f"collision={state.collision_frames}/{REQUIRED_COLLISION_FRAMES} "
            f"post={state.post_event_frames}/{REQUIRED_POST_EVENT_FRAMES}"
        )
        cv2.putText(
            frame,
            text,
            (max(10, center_x - 180), max(24, center_y - 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 0, 255),
            2,
            cv2.LINE_AA,
        )

    def _draw_status(self, frame: Any, fps: float) -> None:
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
        cv2.putText(
            frame,
            f"STATE: {self.event_state}",
            (10, 62),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame,
            self.status_message,
            (10, frame.shape[0] - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        self._last_frame = frame.copy()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream-url",
        help="Optional stream override; by default the saved Sentinel camera URL is used.",
    )
    parser.add_argument(
        "--video",
        type=Path,
        help="Process a prerecorded video file instead of the configured live camera stream.",
    )
    parser.add_argument("--api-url", default=API_URL)
    parser.add_argument("--camera-id", default=CAMERA_ID)
    parser.add_argument("--location", default=CAMERA_LOCATION)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.video and not args.video.is_file():
            raise FileNotFoundError(f"Prerecorded video not found: {args.video}")
        if args.video and args.stream_url:
            raise ValueError("Use either --video or --stream-url, not both.")
        stream_url = (
            str(args.video.resolve())
            if args.video
            else args.stream_url or get_configured_camera_url()
        )
        AccidentDetector(
            api_client=IncidentApiClient(args.api_url),
            camera_id=args.camera_id,
            location=args.location,
        ).run(stream_url, prerecorded=args.video is not None)
    except Exception as exc:
        print(f"Accident detector could not start: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())