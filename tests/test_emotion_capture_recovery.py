"""Focused lifecycle and semantic-health regressions for desktop face capture."""
from __future__ import annotations

import builtins
import logging
import sys
from types import SimpleNamespace

import numpy as np
import pytest


class _Frame:
    def __init__(self, mean: float):
        self._mean = mean

    def mean(self):
        return self._mean


class _Cap:
    def __init__(self, *, reads: list[tuple[bool, object | None]] | None = None):
        self._reads = reads or [(True, object())]
        self.release_calls = 0

    def read(self):
        if len(self._reads) > 1:
            return self._reads.pop(0)
        return self._reads[0]

    def release(self):
        self.release_calls += 1


class _Landmarker:
    def __init__(self, results):
        self._results = list(results)
        self.close_calls = 0

    def detect(self, _image):
        result = self._results.pop(0) if len(self._results) > 1 else self._results[0]
        if isinstance(result, Exception):
            raise result
        return result

    def close(self):
        self.close_calls += 1


class _FaceDetector:
    def __init__(self, detections):
        self._detections = detections
        self.close_calls = 0

    def detect(self, _image):
        return SimpleNamespace(detections=self._detections)

    def close(self):
        self.close_calls += 1


def _empty_result():
    return SimpleNamespace(face_blendshapes=[], face_landmarks=[])


def _usable_result():
    return SimpleNamespace(
        face_blendshapes=[
            [
                SimpleNamespace(category_name="_neutral", score=0.1),
                SimpleNamespace(category_name="mouthSmileLeft", score=0.7),
            ]
        ],
        face_landmarks=[[
            SimpleNamespace(x=0.40),
            SimpleNamespace(x=0.60),
        ]],
    )


def _neutral_face_result():
    return SimpleNamespace(
        face_blendshapes=[
            [
                SimpleNamespace(category_name="_neutral", score=0.2),
                SimpleNamespace(category_name="mouthSmileLeft", score=0.258),
            ]
        ],
        face_landmarks=[[
            SimpleNamespace(x=0.40),
            SimpleNamespace(x=0.60),
        ]],
    )


def _configure_tick_fakes(monkeypatch, agent):
    class Image:
        def __init__(self, **_kwargs):
            pass

    mp = SimpleNamespace(
        Image=Image,
        ImageFormat=SimpleNamespace(SRGB="srgb"),
    )
    cv2 = SimpleNamespace(
        COLOR_BGR2RGB=1,
        COLOR_BGR2GRAY=2,
        cvtColor=lambda frame, _code: frame,
    )
    monkeypatch.setitem(sys.modules, "mediapipe", mp)
    monkeypatch.setitem(sys.modules, "cv2", cv2)
    monkeypatch.setattr(agent._client, "get", lambda *args, **kwargs: pytest.fail(
        "Capture tick must not poll retired desktop snapshot jobs"
    ))
    monkeypatch.setattr(agent, "_post_blendshapes", lambda *_args, **_kwargs: None)


def _agent(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = ec.EmotionCapture("http://test:8000")
    _configure_tick_fakes(monkeypatch, agent)
    # Existing recovery tests exercise FaceLandmarker lifecycle in isolation.
    # Tests that need temporal burst/full-range fallback override explicitly.
    monkeypatch.setattr(ec, "FACE_MISS_BURST_RETRIES", 0)
    monkeypatch.setattr(ec, "_init_face_detector", lambda: None)
    monkeypatch.setattr(ec, "_init_person_segmenter", lambda: None)
    agent.set_enabled(emotion=True)
    return agent


@pytest.fixture
def native_stage_clock(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(ec, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(ec, "_native_stage_last_begin", {})
    return clock


@pytest.mark.parametrize("fails", [False, True])
def test_face_landmarker_import_and_creation_timing(
    monkeypatch, tmp_path, caplog, native_stage_clock, fails,
):
    from backend.services.pc_agent import emotion_capture as ec

    clock = native_stage_clock
    landmarker = object()
    model_path = tmp_path / ec.FACE_LANDMARKER_MODEL_FILENAME
    model_path.touch()
    monkeypatch.setattr(ec, "MODEL_DIR", tmp_path)

    def create(options):
        assert caplog.messages[-1] == "FaceLandmarker create begin"
        assert options.base_options.model_asset_path == str(model_path)
        assert options.num_faces == 1
        assert options.output_face_blendshapes is True
        assert options.output_facial_transformation_matrixes is False
        clock.now += 81.0
        if fails:
            raise RuntimeError(f"synthetic diagnostic containing {model_path}")
        return landmarker

    mp = SimpleNamespace(tasks=SimpleNamespace(
        BaseOptions=SimpleNamespace,
        vision=SimpleNamespace(
            FaceLandmarkerOptions=SimpleNamespace,
            FaceLandmarker=SimpleNamespace(create_from_options=create),
        ),
    ))
    real_import = builtins.__import__

    def import_module(name, *args, **kwargs):
        if name == "mediapipe":
            assert caplog.messages[-1] == "FaceLandmarker import begin"
            clock.now += 2.0
            return mp
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_module)
    assert ec._init_face_landmarker() is (None if fails else landmarker)

    expected_end = "failed" if fails else "completed"
    assert caplog.messages[:4] == [
        "FaceLandmarker import begin",
        "FaceLandmarker import completed elapsed=2.000s",
        "FaceLandmarker create begin",
        f"FaceLandmarker create {expected_end} elapsed=81.000s",
    ]
    assert str(model_path) not in caplog.text


def test_face_landmarker_missing_import_returns_none_and_limits_repeat_info(
    monkeypatch, caplog, native_stage_clock,
):
    from backend.services.pc_agent import emotion_capture as ec

    real_import = builtins.__import__

    def import_module(name, *args, **kwargs):
        if name == "mediapipe":
            raise ImportError("synthetic missing mediapipe")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_module)
    assert ec._init_face_landmarker() is None
    native_stage_clock.now += 2.0
    assert ec._init_face_landmarker() is None
    assert [record.getMessage() for record in caplog.records if record.levelno == logging.INFO] == [
        "FaceLandmarker import begin", "FaceLandmarker import failed elapsed=0.000s",
    ]


@pytest.mark.parametrize("fails", [False, True])
def test_face_landmarker_close_timing_preserves_invalidation_order(
    caplog, native_stage_clock, fails,
):
    from backend.services.pc_agent import emotion_capture as ec

    agent = object.__new__(ec.EmotionCapture)
    agent._face_semantic_dead_streak = 3
    clock = native_stage_clock

    def close():
        assert agent._landmarker is None
        assert agent._face_semantic_dead_streak == 0
        assert caplog.messages[-1] == "FaceLandmarker close begin"
        clock.now += 40.0
        if fails:
            raise RuntimeError("synthetic diagnostic containing private text")

    agent._landmarker = SimpleNamespace(close=close)
    assert agent._dispose_face_landmarker(reason="capture_inactive") is True
    assert agent._dispose_face_landmarker(reason="capture_inactive") is False

    expected_end = "failed" if fails else "completed"
    assert [msg for msg in caplog.messages if msg.startswith("FaceLandmarker close")] == [
        "FaceLandmarker close begin",
        f"FaceLandmarker close {expected_end} elapsed=40.000s",
    ]
    assert "private text" not in caplog.text


def test_segmenter_presence_requires_dwell_and_debounces_single_dip():
    from backend.services.pc_agent import emotion_capture as ec

    agent = ec.EmotionCapture("http://test:8000")
    try:
        assert agent._update_segmenter_candidate(True) is None
        assert agent._update_segmenter_candidate(True) is None
        assert agent._update_segmenter_candidate(True) is True
        # One weak frame cannot demote established human presence.
        assert agent._update_segmenter_candidate(False) is True
        assert agent._update_segmenter_candidate(True) is True
        # Five consecutive negatives are required to demote it.
        assert agent._update_segmenter_candidate(False) is True
        assert agent._update_segmenter_candidate(False) is True
        assert agent._update_segmenter_candidate(False) is True
        assert agent._update_segmenter_candidate(False) is True
        assert agent._update_segmenter_candidate(False) is False
    finally:
        agent.close()


def test_segmenter_shape_gate_accepts_person_and_rejects_chair_geometry():
    from backend.services.pc_agent import emotion_capture as ec

    class Mask:
        def __init__(self, array):
            self._array = array

        def numpy_view(self):
            return self._array

    def result_for(array):
        return SimpleNamespace(confidence_masks=[Mask(array)])

    agent = ec.EmotionCapture("http://test:8000")
    try:
        person = np.zeros((8, 8), dtype=np.float32)
        person[2:, 1:7] = 1.0
        agent._person_segmenter = SimpleNamespace(
            segment=lambda _image: result_for(person)
        )
        assert agent._detect_segmented_person(object())[0] is None
        assert agent._detect_segmented_person(object())[0] is None
        assert agent._detect_segmented_person(object())[0] is True

        chair = np.zeros((8, 8), dtype=np.float32)
        chair[5:, :4] = 1.0
        agent._person_segmenter = SimpleNamespace(
            segment=lambda _image: result_for(chair)
        )
        for _ in range(4):
            assert agent._detect_segmented_person(object())[0] is True
        assert agent._detect_segmented_person(object())[0] is False
    finally:
        agent.close()


def test_segmenter_fallback_posts_presence_without_inventing_desk(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: _Landmarker([_empty_result()]))
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **_kwargs: (None, None))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (True, 0.35))
    posts = []

    def post(url, *, json):
        posts.append((url, json))
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(agent._client, "post", post)
    agent._cap = _Cap()
    try:
        agent.tick()
        assert len(posts) == 1
        url, payload = posts[0]
        assert url == "http://test:8000/api/camera/observation"
        assert payload["face_present"] is True
        assert payload["face_confidence"] == 0.0
        assert payload["detection_source"] == "segmenter"
        assert set(payload) == {
            "source", "captured_at", "face_present", "face_confidence", "detection_source",
            "pose_visible_landmarks",
        }
    finally:
        agent.close()


@pytest.mark.parametrize("failure", ["init", "exception", "missing", "small", "nonfinite"])
@pytest.mark.parametrize("committed", [None, True, False])
def test_unusable_segmentation_abstains_and_breaks_dwell(monkeypatch, failure, committed):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    agent._cap = _Cap()
    posts = []
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: _Landmarker([_empty_result()]))
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **_kwargs: (None, None))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_post_observation", lambda **kwargs: posts.append(kwargs))

    def segment(_image):
        if failure == "exception":
            raise RuntimeError("lost frame")
        if failure == "missing":
            return SimpleNamespace(confidence_masks=[])
        mask = np.ones((1, 1)) if failure == "small" else np.full((8, 8), np.nan)
        return SimpleNamespace(confidence_masks=[SimpleNamespace(numpy_view=lambda: mask)])

    if failure != "init":
        agent._person_segmenter = SimpleNamespace(segment=segment)
    agent._segmenter_committed = committed
    agent._segmenter_candidate = not committed
    agent._segmenter_candidate_streak = 2
    try:
        agent.tick()
        assert posts == []
        assert agent._update_segmenter_candidate(True) is None
        assert agent._update_segmenter_candidate(True) is None
        assert agent._update_segmenter_candidate(True) is True
    finally:
        agent.close()


def test_unknown_segmentation_does_not_refresh_bed_from_zone_history(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    agent._cap = _Cap()
    agent._face_detector = _FaceDetector([])
    agent._zone_committed = "bed"
    agent._segmenter_committed = True
    posts = []
    bed = [SimpleNamespace(x=0.1, visibility=0.95) for _ in range(33)]
    bed[ec.POSE_RIGHT_SHOULDER].x = 0.17
    poses = iter([None, None, bed, None, None, None])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: _Landmarker([_empty_result()] * 6))
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **_kwargs: (None, None))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: next(poses))
    monkeypatch.setattr(agent, "_post_observation", lambda **kwargs: posts.append(kwargs))
    try:
        agent.tick()
        agent.tick()
        assert agent._zone_committed == "bed"
        assert posts == []
        agent.tick()
        assert len(posts) == 1
        assert posts[0]["zone"] == "bed" and posts[0]["detection_source"] == "pose"
        assert posts[0]["pose_visible_landmarks"] == len(bed)
        for _ in range(3):
            agent.tick()
        assert agent._zone_committed is None
        assert len(posts) == 1
    finally:
        agent.close()


def test_segmenter_startup_ambiguity_abstains_instead_of_posting_absence(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: _Landmarker([_empty_result()]))
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **_kwargs: (None, None))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (None, 0.31))
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kwargs: posts.append(kwargs))
    agent._cap = _Cap()
    try:
        agent.tick()
        assert posts == []
    finally:
        agent.close()


def test_sleeping_boundary_discards_landmarker_before_next_active_tick(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    created = []

    def init():
        landmarker = _Landmarker([_empty_result()])
        created.append(landmarker)
        return landmarker

    monkeypatch.setattr(ec, "_init_face_landmarker", init)
    first_cap = _Cap()
    second_cap = _Cap()
    agent._cap = first_cap
    try:
        agent.tick()
        agent.set_mode_sleeping(True)
        agent.tick()

        assert created[0].close_calls == 1
        assert agent._landmarker is None
        assert first_cap.release_calls == 1

        agent.set_mode_sleeping(False)
        agent._cap = second_cap
        agent.tick()
        assert len(created) == 2
        assert created[1] is agent._landmarker
    finally:
        agent.close()


def test_capture_reacquisition_discards_old_landmarker(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    created = []

    def init():
        landmarker = _Landmarker([_empty_result()])
        created.append(landmarker)
        return landmarker

    monkeypatch.setattr(ec, "_init_face_landmarker", init)
    failed_cap = _Cap(reads=[(False, None)])
    recovered_cap = _Cap()
    agent._cap = failed_cap
    try:
        agent.tick()
        assert created[0].close_calls == 1
        assert failed_cap.release_calls == 1

        agent._cap = recovered_cap
        agent.tick()
        assert len(created) == 2
        assert agent._landmarker is created[1]
    finally:
        agent.close()


@pytest.mark.parametrize("burst", [False, True])
@pytest.mark.parametrize("raised", [False, True])
def test_failed_read_breaks_bed_dwell_and_restarts_capture(monkeypatch, burst, raised):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_RETRIES", 1 if burst else 0)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_DELAY_S", 0)
    # Two tentative poses, then a failed camera read. The replacement must
    # earn Bed again, even if the first post-recovery pose looks identical.
    bed = [SimpleNamespace(x=0.1, visibility=0.95) for _ in range(33)]
    bed[ec.POSE_RIGHT_SHOULDER].x = 0.17
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: bed)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (None, None))
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **kwargs: (None, None))
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kw: posts.append(kw))
    models = []

    def init():
        model = _Landmarker([_empty_result()])
        models.append(model)
        return model

    monkeypatch.setattr(ec, "_init_face_landmarker", init)
    cap = agent._cap = _Cap()
    try:
        agent.tick()
        agent.tick()
        assert agent._zone_candidate_streak == 2
        posts.clear()
        reads = [True] if burst else []

        def failed_read():
            if reads:
                return reads.pop(), object()
            if raised:
                raise RuntimeError("driver disconnected")
            return False, None

        monkeypatch.setattr(cap, "read", failed_read)
        agent.tick()
        assert cap.release_calls == models[0].close_calls == 1
        assert agent._cap is agent._landmarker is None
        assert posts == []
        agent._cap = _Cap()
        for _ in range(3):
            agent.tick()
        assert [p["zone"] for p in posts] == [None, None, "bed"]
        assert agent._landmarker is models[1]
    finally:
        agent.close()


@pytest.mark.parametrize("failure", ["open", "read", "burst"])
@pytest.mark.parametrize("resume", ["timer", "wake", "enable"])
def test_persistent_capture_faults_back_off_before_model_init(monkeypatch, failure, resume):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    now = 0.0
    clock = SimpleNamespace(monotonic=lambda: now, sleep=lambda _: None)
    monkeypatch.setattr(ec, "time", clock)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_RETRIES", 1)
    opens, models, posts = [], [], []
    broken = True

    class Camera(_Cap):
        def read(self):
            if not broken:
                return True, object()
            if failure == "burst":
                return super().read()
            raise RuntimeError("unavailable")

    def ensure_cap():
        if agent._cap is None:
            opens.append(now)
            if broken and failure == "open":
                return False
            agent._cap = Camera(reads=[(True, object()), (False, None)])
        return True

    def init():
        models.append(now)
        return _Landmarker([_empty_result() if failure == "burst" and broken else _usable_result()])

    monkeypatch.setattr(agent, "_ensure_cap", ensure_cap)
    monkeypatch.setattr(ec, "_init_face_landmarker", init)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _: (None, None))
    monkeypatch.setattr(agent, "_post_observation", lambda **kw: posts.append(kw))
    try:
        for now in range(0, 60, 2):
            agent.tick()
        assert opens == [0, 2, 6, 14, 30]
        assert models == ([0] if failure == "open" else opens)
        assert posts == []

        broken = False
        if resume == "timer":
            now = 60
        elif resume == "wake":
            agent.set_mode_sleeping(True)
            agent.tick()
            agent.set_mode_sleeping(False)
        else:
            agent.set_enabled(emotion=False, presence=False)
            agent.tick()
            agent.set_enabled(presence=True)
        assert len(opens) == 5
        agent.tick()
        assert len(posts) == 1 and posts[0]["face_present"] is True

        # After a full successful read, one new failure gets a prompt retry.
        broken = True
        if failure == "open":
            agent._release_cap()
        elif failure == "burst":
            agent._landmarker = _Landmarker([_empty_result()])
        now += 2
        agent.tick()
        broken = False
        now += 2
        agent.tick()
        assert len(posts) == 2 and posts[-1]["face_present"] is True
    finally:
        agent.close()


def test_primary_detect_errors_recycle_only_model_with_cooldown(monkeypatch, native_stage_clock):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    cap = agent._cap = _Cap()
    error = RuntimeError("inference unavailable")
    # A success breaks the first streak. Two persistent failures then
    # exercise both sides of the cooldown before a good model takes over.
    first = _Landmarker([error] * 4 + [_usable_result(), error])
    second = _Landmarker([error])
    good = _Landmarker([_usable_result()])
    models = iter([first, second, good])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: next(models))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (None, None))
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kw: posts.append(kw))
    try:
        for _ in range(9):
            agent.tick()
        assert first.close_calls == 0
        assert len(posts) == 1 and posts[0]["face_present"] is True
        agent.tick()
        assert first.close_calls == 1
        for _ in range(6):
            agent.tick()
        assert second.close_calls == 0
        assert len(posts) == 1
        native_stage_clock.now += ec.FACE_SEMANTIC_RECOVERY_COOLDOWN_S
        agent.tick()
        assert second.close_calls == 1
        agent.tick()
        assert agent._landmarker is good
        assert len(posts) == 2 and posts[-1]["face_present"] is True
        assert cap.release_calls == 0
    finally:
        agent.close()


def test_zero_face_streak_recycles_only_landmarker_and_respects_cooldown(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    monkeypatch.setattr(ec, "FACE_SEMANTIC_DEAD_STREAK_LIMIT", 3)
    monkeypatch.setattr(ec, "FACE_SEMANTIC_RECOVERY_COOLDOWN_S", 60.0)
    monkeypatch.setattr(ec.time, "monotonic", lambda: 100.0)
    agent = _agent(monkeypatch)
    created = []

    def init():
        landmarker = _Landmarker([_empty_result()])
        created.append(landmarker)
        return landmarker

    monkeypatch.setattr(ec, "_init_face_landmarker", init)
    cap = _Cap()
    agent._cap = cap
    try:
        for _ in range(3):
            agent.tick()
        assert created[0].close_calls == 1
        assert cap.release_calls == 0

        # The next active tick creates one replacement. Its continued misses
        # reach the threshold but the same monotonic time holds the cooldown.
        for _ in range(3):
            agent.tick()
        assert len(created) == 2
        assert created[1].close_calls == 0
        assert cap.release_calls == 0
    finally:
        agent.close()


def test_detect_exceptions_do_not_advance_semantic_dead_streak(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    monkeypatch.setattr(ec, "FACE_SEMANTIC_DEAD_STREAK_LIMIT", 3)
    agent = _agent(monkeypatch)
    landmarker = _Landmarker([RuntimeError("detect failed")])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    agent._cap = _Cap()
    try:
        for _ in range(4):
            agent.tick()
        assert landmarker.close_calls == 0
        assert agent._face_semantic_dead_streak == 0
    finally:
        agent.close()


def test_usable_face_resets_semantic_dead_streak(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    monkeypatch.setattr(ec, "FACE_SEMANTIC_DEAD_STREAK_LIMIT", 3)
    agent = _agent(monkeypatch)
    landmarker = _Landmarker(
        [_empty_result(), _empty_result(), _usable_result(), _empty_result()]
    )
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    agent._cap = _Cap()
    try:
        for _ in range(4):
            agent.tick()
        assert landmarker.close_calls == 0
        assert agent._face_semantic_dead_streak == 1
    finally:
        agent.close()


def test_neutral_face_landmarks_are_present_without_expression_threshold(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    landmarker = _Landmarker([_neutral_face_result()])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    observations = []
    monkeypatch.setattr(
        agent, "_post_observation", lambda **kwargs: observations.append(kwargs)
    )
    agent._cap = _Cap()
    try:
        agent.tick()
        assert len(observations) == 1
        assert observations[0]["face_present"] is True
        assert observations[0]["face_confidence"] == 1.0
        assert agent._face_semantic_dead_streak == 0
        assert landmarker.close_calls == 0
    finally:
        agent.close()


@pytest.mark.parametrize("retry", [False, True])
def test_observation_time_tracks_selected_read_before_inference(monkeypatch, retry):
    from datetime import datetime, timedelta, timezone

    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = SimpleNamespace(now=lambda tz: clock.at, at=start)
    monkeypatch.setattr(ec, "datetime", clock)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_RETRIES", 1)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_DELAY_S", 0)

    class SlowModel(_Landmarker):
        def detect(self, image):
            clock.at += timedelta(seconds=10)
            return super().detect(image)

    model = SlowModel([_empty_result(), _usable_result()] if retry else [_usable_result()])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: model)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kw: posts.append(kw))
    agent._cap = _Cap()
    try:
        agent.tick()
        assert len(posts) == 1
        assert posts[0]["captured_at"] == start + timedelta(seconds=10 if retry else 0)
    finally:
        agent.close()


def test_short_burst_recovers_intermittent_full_frame_face(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    monkeypatch.setattr(ec.time, "sleep", lambda _seconds: None)
    agent = _agent(monkeypatch)
    monkeypatch.setattr(ec, "FACE_MISS_BURST_RETRIES", 2)
    agent.set_enabled(presence=True)
    landmarker = _Landmarker([_empty_result(), _usable_result()])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    observations = []
    monkeypatch.setattr(
        agent, "_post_observation", lambda **kwargs: observations.append(kwargs)
    )
    agent._cap = _Cap(
        reads=[
            (True, np.zeros((480, 640, 3), dtype=np.uint8)),
            (True, np.ones((480, 640, 3), dtype=np.uint8)),
        ]
    )
    try:
        agent.tick()
        assert len(observations) == 1
        assert observations[0]["face_present"] is True
        assert observations[0]["face_confidence"] == 1.0
        assert observations[0]["detection_source"] == "face"
        assert observations[0]["zone"] == "desk"
        assert agent._face_semantic_dead_streak == 0
    finally:
        agent.close()


def test_full_range_fallback_recovers_profile_face_and_blendshapes(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    landmarker = _Landmarker([_empty_result(), _usable_result()])
    detection = SimpleNamespace(
        categories=[SimpleNamespace(score=0.66)],
        bounding_box=SimpleNamespace(
            origin_x=254, origin_y=198, width=254, height=254,
        ),
    )
    detector = _FaceDetector([detection])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    monkeypatch.setattr(ec, "_init_face_detector", lambda: detector)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    observations = []
    blendshape_posts = []
    monkeypatch.setattr(
        agent, "_post_observation", lambda **kwargs: observations.append(kwargs)
    )
    monkeypatch.setattr(
        agent,
        "_post_blendshapes",
        lambda shapes, confidence, **kwargs: blendshape_posts.append(
            (shapes, confidence)
        ),
    )
    agent._cap = _Cap(
        reads=[(True, np.zeros((480, 640, 3), dtype=np.uint8))]
    )
    try:
        agent.tick()
        assert len(observations) == 1
        assert observations[0]["face_present"] is True
        assert observations[0]["face_confidence"] == 0.66
        assert observations[0]["detection_source"] == "face"
        assert observations[0]["zone"] == "desk"
        assert len(blendshape_posts) == 1
        assert agent._face_semantic_dead_streak == 0
        assert landmarker.close_calls == 0
    finally:
        agent.close()


def test_haar_roi_fallback_requires_mediapipe_validation_and_preserves_desk_width(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    landmarker = _Landmarker([_empty_result()])
    detector = _FaceDetector([])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    monkeypatch.setattr(ec, "_init_face_detector", lambda: detector)
    monkeypatch.setattr(
        agent,
        "_landmark_haar_face_crop",
        lambda **_kwargs: (_usable_result(), ec.DESKTOP_DESK_MIN_FACE_WIDTH + 0.03),
    )
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    observations = []
    blendshape_posts = []
    monkeypatch.setattr(
        agent, "_post_observation", lambda **kwargs: observations.append(kwargs)
    )
    monkeypatch.setattr(
        agent,
        "_post_blendshapes",
        lambda shapes, confidence, **kwargs: blendshape_posts.append(
            (shapes, confidence)
        ),
    )
    agent._cap = _Cap(
        reads=[(True, np.zeros((480, 640, 3), dtype=np.uint8))]
    )
    try:
        agent.tick()
        assert len(observations) == 1
        assert observations[0]["face_present"] is True
        assert observations[0]["face_confidence"] == 1.0
        assert observations[0]["detection_source"] == "face"
        assert observations[0]["zone"] == "desk"
        assert len(blendshape_posts) == 1
        assert agent._face_semantic_dead_streak == 0
    finally:
        agent.close()


def test_lux_reopen_gate_blocks_dark_actual_frame_then_allows_second_bright(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    landmarker = _Landmarker([_empty_result()])
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: landmarker)
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (False, 0.0))
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kwargs: posts.append(kwargs))
    agent._cap = _Cap(reads=[
        (True, _Frame(2.0)),
        (True, _Frame(12.0)),
        (True, _Frame(13.0)),
    ])
    agent._lux_reopen_reference_mean = 24.5
    try:
        agent.tick()
        assert posts == []
        assert agent._lux_reopen_reference_mean == 24.5

        agent.tick()
        assert posts == []
        assert agent._lux_reopen_ready_streak == 1

        agent.tick()
        assert len(posts) == 1
        assert posts[0]["face_present"] is False
        assert posts[0]["zone"] is None
        assert agent._lux_reopen_reference_mean is None
    finally:
        agent.close()


def test_replacement_must_prove_brightness_on_its_own_handle(monkeypatch):
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(presence=True)
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: _Landmarker([_usable_result()]))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda _image: None)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda _image: (None, None))
    posts = []
    monkeypatch.setattr(agent, "_post_observation", lambda **kw: posts.append(kw))
    agent._lux_reopen_reference_mean = 24.5
    agent._cap = _Cap(reads=[(True, _Frame(12.0)), (False, None)])
    try:
        agent.tick()
        agent.tick()
        assert agent._cap is None
        agent._cap = _Cap(reads=[(True, _Frame(13.0))])
        agent.tick()
        assert posts == []
        assert agent._lux_reopen_reference_mean == 24.5
        agent.tick()
        assert len(posts) == 1 and posts[0]["face_present"] is True
    finally:
        agent.close()


def test_capture_inactive_clears_lux_reopen_recovery(monkeypatch):
    agent = _agent(monkeypatch)
    agent._cap = _Cap()
    agent._lux_reopen_reference_mean = 42.0
    agent._lux_reopen_started_at = 100.0
    agent._lux_reopen_ready_streak = 1
    agent._lux_reopen_recycle_count = 1
    agent._lux_reopen_exhausted = True
    try:
        agent.set_enabled(emotion=False, presence=False)
        agent.tick()
        assert agent._cap is None
        assert agent._lux_reopen_reference_mean is None
        assert agent._lux_reopen_started_at is None
        assert agent._lux_reopen_ready_streak == 0
        assert agent._lux_reopen_recycle_count == 0
        assert agent._lux_reopen_exhausted is False
    finally:
        agent.close()


def _location_ticks(monkeypatch, frames):
    """One synthetic face mesh and pose per tick, plus the actual observation encoder."""
    from backend.services.pc_agent import emotion_capture as ec

    agent = _agent(monkeypatch)
    agent.set_enabled(emotion=False, presence=True)
    agent._cap = _Cap()
    posts = []
    current = SimpleNamespace()

    def post(_url, *, json):
        posts.append(json)
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(agent._client, "post", post)
    monkeypatch.setattr(agent, "_landmark_haar_face_crop", lambda **kw: (None, None))
    monkeypatch.setattr(agent, "_detect_pose_landmarks", lambda image: current.pose)
    monkeypatch.setattr(agent, "_detect_segmented_person", lambda image: (current.segment, None))
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: SimpleNamespace(
        detect=lambda image: current.face, close=lambda: None,
    ))
    try:
        for name in frames:
            current.face = _empty_result() if name in ("pose", "segment", "absent") else _usable_result()
            if name in ("far_bed", "far"):
                current.face.face_landmarks[0][1].x = .47
            current.segment = name == "segment"
            current.pose = None
            if name in ("close", "far_bed", "pose"):
                points = [SimpleNamespace(x=.2, y=.5, visibility=1.0) for _ in range(33)]
                points[11].x, points[12].x = (.32, .68) if name == "close" else (.13, .27)
                points[0].y = .34
                points[23].y = points[24].y = .88
                current.pose = points
            agent.tick()
        assert len(posts) == len(frames)
        return posts
    finally:
        agent.close()


def test_distant_face_cannot_refresh_desk_through_zone_flicker(monkeypatch):
    posts = _location_ticks(monkeypatch, ["close"] * 3 + ["far_bed", "far"] * 6
                            + ["far_bed"] * 3 + ["far", "close_only"] + ["close"] * 3)
    assert posts[2]["zone"] == "desk" and posts[2]["posture"] == "upright"
    for row in posts[3:17] + [posts[18]]:
        assert row["face_present"] is True and row["detection_source"] == "face"
        assert "zone" not in row and "posture" not in row and "posture_confidence" not in row
    assert posts[17]["zone"] == "bed" and posts[17]["detection_source"] == "pose"
    assert "posture" not in posts[17]
    assert posts[19]["zone"] == "desk"
    assert [row.get("posture") for row in posts[19:]] == [None, None, None, "upright"]


def test_pending_bed_without_face_neither_refreshes_desk_nor_proves_absence(monkeypatch):
    posts = _location_ticks(monkeypatch, ["close", "pose", "pose", "pose", "segment", "absent"])
    assert posts[0]["zone"] == "desk"
    for row in posts[1:3]:
        assert row["face_present"] is None and "zone" not in row and "posture" not in row
    assert posts[3]["zone"] == "bed" and posts[3]["detection_source"] == "pose"
    assert posts[3]["face_present"] is False
    assert posts[4]["detection_source"] == "segmenter" and "zone" not in posts[4]
    assert posts[5]["face_present"] is False and "zone" not in posts[5]
