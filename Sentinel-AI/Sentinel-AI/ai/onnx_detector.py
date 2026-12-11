"""Real-time webcam object detection using a YOLO11 ONNX model.

This module intentionally avoids importing ultralytics and torch. It is designed
for Windows environments where PyTorch is blocked by an Application Control
policy while ONNX Runtime remains available.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort


MODEL_PATH = Path(__file__).resolve().parent / "models" / "yolo11n.onnx"
WINDOW_NAME = "Sentinel AI - ONNX Object Detection"
CONFIDENCE_THRESHOLD = 0.25
NMS_IOU_THRESHOLD = 0.45
IMAGE_SIZE = 640

COCO_CLASSES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
]


class YOLO11ONNXDetector:
    """Run webcam inference with a YOLO11 ONNX model using ONNX Runtime."""

    def __init__(
        self,
        model_path: str | Path = MODEL_PATH,
        camera_index: int = 0,
        confidence_threshold: float = CONFIDENCE_THRESHOLD,
        iou_threshold: float = NMS_IOU_THRESHOLD,
        image_size: int = IMAGE_SIZE,
    ) -> None:
        self.model_path = Path(model_path)
        self.camera_index = camera_index
        self.confidence_threshold = confidence_threshold
        self.iou_threshold = iou_threshold
        self.image_size = image_size
        self._validate_model_exists()
        self.session = ort.InferenceSession(
            str(self.model_path),
            providers=["CPUExecutionProvider"],
        )
        self.input_meta = self.session.get_inputs()[0]
        self.output_meta = self.session.get_outputs()
        self.input_name = self.input_meta.name
        self.input_shape = self.input_meta.shape
        self._validate_input_shape()

    def _validate_model_exists(self) -> None:
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"YOLO11 ONNX model not found at {self.model_path}. "
                "Place a model named 'yolo11n.onnx' inside the ai/models folder."
            )

    def _validate_input_shape(self) -> None:
        if len(self.input_shape) != 4:
            raise ValueError(
                "Expected ONNX input with shape [batch, channels, height, width]; "
                f"got {self.input_shape}."
            )
        if self.input_shape[1] != 3:
            raise ValueError(
                "Expected 3-channel RGB input; got channel count "
                f"{self.input_shape[1]}."
            )

    @staticmethod
    def _letterbox(image: np.ndarray, new_shape: tuple[int, int]) -> tuple[np.ndarray, float, int, int]:
        height, width = image.shape[:2]
        target_h, target_w = new_shape
        scale = min(target_w / width, target_h / height)
        new_w = int(round(width * scale))
        new_h = int(round(height * scale))
        resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        pad_x = (target_w - new_w) // 2
        pad_y = (target_h - new_h) // 2
        padded = cv2.copyMakeBorder(
            resized,
            pad_y,
            target_h - new_h - pad_y,
            pad_x,
            target_w - new_w - pad_x,
            cv2.BORDER_CONSTANT,
            value=(114, 114, 114),
        )
        return padded, scale, pad_x, pad_y

    def _preprocess_frame(self, frame: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        resized, scale, pad_x, pad_y = self._letterbox(rgb, (self.image_size, self.image_size))
        input_tensor = resized.astype(np.float32) / 255.0
        input_tensor = np.transpose(input_tensor, (2, 0, 1))
        input_tensor = np.expand_dims(input_tensor, axis=0)
        return input_tensor, scale, pad_x, pad_y

    def _decode_yolo_outputs(
        self,
        raw_output: Any,
        original_width: int,
        original_height: int,
        scale: float,
        pad_x: int,
        pad_y: int,
    ) -> list[dict[str, Any]]:
        output = np.asarray(raw_output)
        if output.ndim == 3:
            output = output[0]

        if output.ndim == 2 and output.shape[0] == 84 and output.shape[1] > 84:
            output = output.T

        if output.ndim != 2 or output.shape[1] < 84:
            return []

        prepared: list[dict[str, Any]] = []
        for row in output:
            if row.size < 84:
                continue

            x_center = float(row[0])
            y_center = float(row[1])
            width = float(row[2])
            height = float(row[3])
            objectness = float(row[4])
            class_scores = row[5 : 5 + len(COCO_CLASSES)]
            if class_scores.size == 0:
                continue

            class_id = int(np.argmax(class_scores))
            class_confidence = float(class_scores[class_id])
            confidence = objectness * class_confidence
            if confidence < self.confidence_threshold:
                continue

            if np.max([x_center, y_center, width, height]) <= 1.0:
                model_width = float(self.image_size)
                model_height = float(self.image_size)
                x_center_px = x_center * model_width
                y_center_px = y_center * model_height
                width_px = width * model_width
                height_px = height * model_height
            else:
                x_center_px = x_center
                y_center_px = y_center
                width_px = width
                height_px = height

            x1 = (x_center_px - width_px / 2.0 - pad_x) / scale
            y1 = (y_center_px - height_px / 2.0 - pad_y) / scale
            x2 = (x_center_px + width_px / 2.0 - pad_x) / scale
            y2 = (y_center_px + height_px / 2.0 - pad_y) / scale

            x1 = max(0.0, min(float(original_width), x1))
            y1 = max(0.0, min(float(original_height), y1))
            x2 = max(0.0, min(float(original_width), x2))
            y2 = max(0.0, min(float(original_height), y2))

            prepared.append(
                {
                    "bbox": [x1, y1, max(0.0, x2 - x1), max(0.0, y2 - y1)],
                    "confidence": float(confidence),
                    "class_id": int(class_id),
                }
            )

        boxes = [item["bbox"] for item in prepared]
        scores = [item["confidence"] for item in prepared]
        if not boxes:
            return []

        indices = cv2.dnn.NMSBoxes(
            boxes,
            scores,
            score_threshold=self.confidence_threshold,
            nms_threshold=self.iou_threshold,
        )
        if not indices:
            return []

        keep: list[dict[str, Any]] = []
        for index in np.asarray(indices).reshape(-1):
            detection = prepared[int(index)]
            keep.append(detection)
        return keep

    def _annotate_frame(self, frame: np.ndarray, detections: list[dict[str, Any]]) -> np.ndarray:
        for detection in detections:
            x, y, width, height = detection["bbox"]
            class_id = detection["class_id"]
            confidence = detection["confidence"]
            label = COCO_CLASSES[class_id] if class_id < len(COCO_CLASSES) else f"class_{class_id}"
            x1 = int(round(x))
            y1 = int(round(y))
            x2 = int(round(x + width))
            y2 = int(round(y + height))

            color = (0, 255, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame,
                f"{label} {confidence:.2f}",
                (x1, max(y1 - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                color,
                2,
                cv2.LINE_AA,
            )
        return frame

    def run(self) -> None:
        """Run the webcam loop until Q is pressed."""
        camera = cv2.VideoCapture(self.camera_index)
        if not camera.isOpened():
            camera.release()
            raise RuntimeError(f"Could not open webcam at index {self.camera_index}.")

        previous_frame_time = time.perf_counter()
        try:
            while True:
                success, frame = camera.read()
                if not success:
                    print("Could not read a frame from the webcam.")
                    break

                input_tensor, scale, pad_x, pad_y = self._preprocess_frame(frame)
                outputs = self.session.run(None, {self.input_name: input_tensor})
                detections = self._decode_yolo_outputs(
                    outputs[0],
                    frame.shape[1],
                    frame.shape[0],
                    scale,
                    pad_x,
                    pad_y,
                )
                annotated = self._annotate_frame(frame.copy(), detections)

                current_time = time.perf_counter()
                elapsed = current_time - previous_frame_time
                fps = 1.0 / elapsed if elapsed > 0 else 0.0
                previous_frame_time = current_time
                cv2.putText(
                    annotated,
                    f"FPS: {fps:.1f}",
                    (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 0),
                    2,
                    cv2.LINE_AA,
                )

                cv2.imshow(WINDOW_NAME, annotated)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            camera.release()
            cv2.destroyAllWindows()


def main() -> None:
    """Start webcam detection using the ONNX model in ai/models/yolo11n.onnx."""
    YOLO11ONNXDetector().run()


if __name__ == "__main__":
    main()
