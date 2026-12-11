"""Real-time generic object detection from the default webcam."""

from __future__ import annotations

import time

import cv2
from ultralytics import YOLO


MODEL_NAME = "yolo11n.pt"
WINDOW_NAME = "Sentinel AI - Object Detection"


class WebcamDetector:
    """Run generic YOLO object detection on frames from a webcam."""

    def __init__(self, model_name: str = MODEL_NAME, camera_index: int = 0) -> None:
        self.model = YOLO(model_name)
        self.camera_index = camera_index

    def run(self) -> None:
        """Capture, detect, annotate, and display frames until Q is pressed."""
        camera = cv2.VideoCapture(self.camera_index)
        if not camera.isOpened():
            camera.release()
            raise RuntimeError(
                f"Could not open webcam at index {self.camera_index}."
            )

        previous_frame_time = time.perf_counter()
        try:
            while True:
                success, frame = camera.read()
                if not success:
                    print("Could not read a frame from the webcam.")
                    break

                # Keep this generic inference step separate from future incident rules.
                results = self.model(frame, verbose=False)
                annotated_frame = self._annotate_frame(frame, results)

                current_frame_time = time.perf_counter()
                elapsed = current_frame_time - previous_frame_time
                fps = 1.0 / elapsed if elapsed > 0 else 0.0
                previous_frame_time = current_frame_time
                cv2.putText(
                    annotated_frame,
                    f"FPS: {fps:.1f}",
                    (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 0),
                    2,
                    cv2.LINE_AA,
                )

                cv2.imshow(WINDOW_NAME, annotated_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            # Release camera and GUI resources on Q, read failure, or an exception.
            camera.release()
            cv2.destroyAllWindows()

    @staticmethod
    def _annotate_frame(frame, results):
        """Draw each model prediction without adding application-specific events."""
        for result in results:
            names = result.names
            for box in result.boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                confidence = float(box.conf[0])
                class_id = int(box.cls[0])
                label = f"{names[class_id]} {confidence:.2f}"

                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                cv2.putText(
                    frame,
                    label,
                    (x1, max(y1 - 10, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2,
                    cv2.LINE_AA,
                )

        return frame


def main() -> None:
    """Start detection with the default webcam."""
    WebcamDetector().run()


if __name__ == "__main__":
    main()