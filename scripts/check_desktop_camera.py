"""Run with pytest in a fresh Windows runtime before switching environments."""

from importlib.metadata import distributions
from unittest.mock import Mock


def test_camera_wheel_and_synthetic_capture(monkeypatch):
    providers = [
        (dist.name.lower(), dist.version)
        for dist in distributions()
        if dist.name.lower().replace("_", "-").startswith("opencv-")
    ]
    assert providers == [("opencv-contrib-python", "4.13.0.92")]

    import cv2
    import mediapipe as mp
    import numpy as np

    from backend.services.pc_agent.emotion_capture import EXPOSURE_AUTO, EmotionCapture

    assert cv2.__version__ == "4.13.0"
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    cap = Mock()
    cap.read.return_value = (True, frame)
    factory = Mock(return_value=cap)
    monkeypatch.setattr(cv2, "VideoCapture", factory)
    agent = EmotionCapture("http://localhost")
    assert agent._ensure_cap()
    factory.assert_called_once_with(0, cv2.CAP_DSHOW)
    cap.set.assert_any_call(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_AUTO)
    ok, captured = agent._cap.read()
    assert ok
    assert agent._landmark_haar_face_crop(frame=captured, cv2=cv2) == (None, None)
    assert all(not cascade.empty() for cascade in agent._haar_face_cascades)
    scaled = cv2.resize(cv2.flip(captured, 1), (160, 120))
    ok, buf = cv2.imencode(".jpg", scaled)
    assert ok and cv2.imdecode(buf, cv2.IMREAD_COLOR).shape == scaled.shape
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    assert image.width == 320
    assert mp.tasks.vision.FaceLandmarker
