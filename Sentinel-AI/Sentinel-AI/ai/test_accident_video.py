"""Run vehicle-only inference on a prerecorded video without creating incidents."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import cv2
from ultralytics import YOLO

from run_accident import CONFIDENCE_THRESHOLD, MODEL_PATH, VEHICLE_CLASSES

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIDEO = PROJECT_ROOT / "storage" / "clips" / "traffic-sao-paulo.mp4"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--video",
        type=Path,
        default=DEFAULT_VIDEO,
        help=f"Prerecorded video file (default: {DEFAULT_VIDEO})",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="Seconds between sampled frames (default: 3)",
    )
    parser.add_argument(
        "--confidence",
        type=float,
        default=CONFIDENCE_THRESHOLD,
        help=f"Detection confidence threshold (default: {CONFIDENCE_THRESHOLD})",
    )
    return parser.parse_args(argv)


def run_video_inference(
    video_path: Path,
    model_path: Path = MODEL_PATH,
    sample_interval_seconds: float = 3.0,
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
) -> Counter[str]:
    if not video_path.is_file():
        raise FileNotFoundError(f"Prerecorded video not found: {video_path}")
    if sample_interval_seconds <= 0:
        raise ValueError("Sample interval must be greater than zero.")
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("Confidence threshold must be between 0 and 1.")

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Could not open prerecorded video: {video_path}")

    try:
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = capture.get(cv2.CAP_PROP_FPS)
        frame_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if frame_count <= 0 or fps <= 0:
            raise RuntimeError(f"Video has invalid frame metadata: {video_path}")

        duration_seconds = frame_count / fps
        print(
            f"Video: {video_path} ({frame_width}x{frame_height}, "
            f"{duration_seconds:.1f}s, {fps:.2f} FPS)"
        )
        print("Inference-only mode: this test does not create incidents or evidence.")
        model = YOLO(str(model_path))
        counts: Counter[str] = Counter()
        sampled_frames = 0
        frame_step = max(1, round(fps * sample_interval_seconds))

        for frame_position in range(0, frame_count, frame_step):
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_position)
            success, frame = capture.read()
            if not success:
                continue

            results = model(
                frame,
                conf=confidence_threshold,
                classes=list(VEHICLE_CLASSES),
                verbose=False,
            )
            sampled_frames += 1
            for result in results:
                if result.boxes is None:
                    continue
                for box in result.boxes:
                    class_id = int(box.cls[0].cpu())
                    counts[VEHICLE_CLASSES[class_id]] += 1

        if sampled_frames == 0:
            raise RuntimeError(f"No readable video frames were sampled from: {video_path}")

        print(f"Sampled frames: {sampled_frames}")
        print(f"Vehicle detections: {dict(counts) if counts else 'none'}")
        return counts
    finally:
        capture.release()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        run_video_inference(
            args.video,
            sample_interval_seconds=args.interval,
            confidence_threshold=args.confidence,
        )
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        print(f"Vehicle video test failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
