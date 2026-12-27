"""Quick camera + MediaPipe test. Run on the Latitude."""
from pathlib import Path

import cv2
import httpx
import mediapipe as mp

MODEL_DIR = Path("data/models")
MODEL_FILE = MODEL_DIR / "blaze_face_short_range.tflite"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_detector/blaze_face_short_range/float16/latest/"
    "blaze_face_short_range.tflite"
)

cached = MODEL_FILE.exists()
if cached:
    model = MODEL_FILE.read_bytes()
else:
    print("Downloading face detection model...")
    resp = httpx.get(MODEL_URL, follow_redirects=True)
    resp.raise_for_status()
    model = resp.content

# Let MediaPipe validate the response before caching it or opening the camera.
options = mp.tasks.vision.FaceDetectorOptions(
    base_options=mp.tasks.BaseOptions(model_asset_buffer=model),
    min_detection_confidence=0.5,
)
with mp.tasks.vision.FaceDetector.create_from_options(options) as detector:
    if not cached:
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        with MODEL_FILE.open("xb") as output:
            output.write(model)
        print(f"Saved ({len(model)} bytes)")

    cap = cv2.VideoCapture(0)
    try:
        if not cap.isOpened():
            raise SystemExit("Camera not available")
        ret, frame = cap.read()
        if not ret or frame is None:
            raise SystemExit("No camera frame")
    finally:
        cap.release()

    print("Frame:", frame.shape)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    print(f"Ambient lux: {gray.mean():.0f} / 255")
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    results = detector.detect(mp_image)

    if results.detections:
        for det in results.detections:
            score = det.categories[0].score
            print(f"Face detected: {score:.1%} confidence")
    else:
        print("No face detected")

print("Done")
