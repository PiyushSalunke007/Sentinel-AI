from pathlib import Path

from ai import run_accident


def test_prerecorded_video_ends_cleanly(monkeypatch) -> None:
    frame = object()

    class FakeCapture:
        def __init__(self) -> None:
            self.read_count = 0
            self.released = False

        def isOpened(self) -> bool:
            return True

        def read(self):
            self.read_count += 1
            return (True, frame) if self.read_count == 1 else (False, None)

        def release(self) -> None:
            self.released = True

    capture = FakeCapture()
    monkeypatch.setattr(run_accident.cv2, "VideoCapture", lambda _source: capture)
    monkeypatch.setattr(run_accident.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(run_accident.cv2, "waitKey", lambda _delay: 0)
    monkeypatch.setattr(run_accident.cv2, "destroyAllWindows", lambda: None)

    detector = run_accident.AccidentDetector.__new__(run_accident.AccidentDetector)
    monkeypatch.setattr(detector, "_process_frame", lambda current_frame: current_frame)
    monkeypatch.setattr(detector, "_draw_status", lambda *_args: None)

    detector.run(str(Path("traffic.mp4")), prerecorded=True)

    assert capture.read_count == 2
    assert capture.released
