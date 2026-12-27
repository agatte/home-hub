"""Synthetic camera sweeps and bedroom-lux sampling, with no device access."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.services.pc_agent.emotion_capture import (
    LUX_ACCEPT_HI,
    LUX_ACCEPT_LO,
    search_exposure,
)


def _room(k: float):
    """Synthetic camera: brighter exposure (less negative) → higher mean.

    ``mean(e) = k * 2**((e+6)/2)`` — at e=-6 the mean is ``k``. Higher ``k``
    models a brighter room. Each ±2 exposure step ~halves/doubles the mean,
    matching the driver behavior the search assumes.
    """
    return lambda e: k * 2 ** ((e + 6) / 2.0)


class TestSearchExposure:
    def test_in_band_at_start_accepts_immediately(self):
        calls = []
        e, m = search_exposure(lambda x: calls.append(x) or _room(83.0)(x))
        assert e == -6.0  # start, no adjustment
        assert LUX_ACCEPT_LO <= m <= LUX_ACCEPT_HI
        assert len(calls) == 1  # accepted on the first measure

    def test_dark_room_raises_exposure(self):
        e, m = search_exposure(_room(20.0))
        assert e > -6.0  # stepped toward brighter exposure
        assert LUX_ACCEPT_LO <= m <= LUX_ACCEPT_HI

    def test_bright_room_lowers_exposure(self):
        e, m = search_exposure(_room(400.0))
        assert e < -6.0  # stepped toward darker exposure
        assert LUX_ACCEPT_LO <= m <= LUX_ACCEPT_HI

    def test_read_failure_aborts_immediately(self):
        calls = []

        def m(e):
            calls.append(e)
            return -1.0

        exposure, measured = search_exposure(m)
        assert measured < 0
        assert len(calls) == 1  # no further sweeping after a read failure

    def test_too_dark_clamps_to_max_exposure(self):
        # Even at the brightest exposure the room never reaches the band.
        e, m = search_exposure(_room(5.0))
        assert e == 0.0  # clamped at exp_max
        assert m < LUX_ACCEPT_LO  # out of band → caller warns + recalibrates

    def test_too_bright_clamps_to_min_exposure(self):
        e, m = search_exposure(_room(5000.0))
        assert e == -12.0  # clamped at exp_min
        assert m > LUX_ACCEPT_HI

    def test_respects_max_iter(self):
        calls = []

        def m(e):
            calls.append(e)
            return 10.0  # always too dark → never accepts

        search_exposure(m, max_iter=3)
        assert len(calls) == 3


class TestShouldSampleLux:
    """Part A cadence gate: calibrated + interval elapsed → sample."""

    def _agent(self):
        from backend.services.pc_agent.emotion_capture import EmotionCapture
        return EmotionCapture("http://test:8000")

    def test_uncalibrated_never_samples(self):
        a = self._agent()
        try:
            a._lux_exposure = None
            assert a._should_sample_lux(1000.0) is False
        finally:
            a.close()

    def test_first_sample_fires_when_calibrated(self):
        a = self._agent()
        try:
            a._lux_exposure = -5.0
            a._last_lux_sample_at = None
            assert a._should_sample_lux(1000.0) is True
        finally:
            a.close()

    def test_waits_for_interval_then_fires(self):
        from backend.services.pc_agent.emotion_capture import LUX_SAMPLE_INTERVAL_S
        a = self._agent()
        try:
            a._lux_exposure = -5.0
            a._last_lux_sample_at = 1000.0
            # Just before the interval → no sample.
            assert a._should_sample_lux(
                1000.0 + LUX_SAMPLE_INTERVAL_S - 0.5
            ) is False
            # At/after the interval → sample.
            assert a._should_sample_lux(1000.0 + LUX_SAMPLE_INTERVAL_S) is True
        finally:
            a.close()


class TestLuxAutoExposureRecovery:
    def test_sample_keeps_handle_when_auto_recovers(self, monkeypatch):
        from backend.services.pc_agent import emotion_capture as ec

        class Cap:
            def __init__(self):
                self.released = False
                self.set_calls = []

            def isOpened(self):
                return True

            def set(self, prop, value):
                self.set_calls.append((prop, value))
                return True

            def read(self):
                return True, object()

            def release(self):
                self.released = True

        class Gray:
            @staticmethod
            def mean():
                return 42.0

        class CV2:
            CAP_PROP_AUTO_EXPOSURE = 1
            CAP_PROP_EXPOSURE = 2
            COLOR_BGR2GRAY = 3

            @staticmethod
            def cvtColor(frame, code):
                return Gray()

        monkeypatch.setattr(ec.time, "sleep", lambda _: None)
        agent = ec.EmotionCapture("http://test:8000")
        cap = Cap()
        posted = []
        agent._cap = cap
        agent._lux_exposure = -6.0
        monkeypatch.setattr(agent, "_post_lux", posted.append)
        try:
            agent._sample_lux(CV2)
            assert posted == [42.0]
            assert cap.released is False
            assert agent._cap is cap
        finally:
            agent.close()


class TestLuxRecoveryDecision:
    def test_black_collapse_reopens(self):
        from backend.services.pc_agent.emotion_capture import _lux_auto_recovery_needs_reopen
        assert _lux_auto_recovery_needs_reopen(90.0, 0.1, True) is True

    def test_normal_recovery_keeps_handle(self):
        from backend.services.pc_agent.emotion_capture import _lux_auto_recovery_needs_reopen
        assert _lux_auto_recovery_needs_reopen(90.0, 35.0, True) is False

    def test_failed_restore_reopens(self):
        from backend.services.pc_agent.emotion_capture import _lux_auto_recovery_needs_reopen
        assert _lux_auto_recovery_needs_reopen(90.0, 35.0, False) is True

    def test_very_dark_reference_does_not_churn(self):
        from backend.services.pc_agent.emotion_capture import _lux_auto_recovery_needs_reopen
        assert _lux_auto_recovery_needs_reopen(4.0, 0.2, True) is False


class TestPostReopenExposureTrust:
    class Gray:
        def __init__(self, value):
            self.value = value

        def mean(self):
            return self.value

    class CV2:
        CAP_PROP_AUTO_EXPOSURE = 1
        CAP_PROP_EXPOSURE = 2
        COLOR_BGR2GRAY = 3

        @staticmethod
        def cvtColor(frame, code):
            return frame

    class Cap:
        def __init__(self, means):
            self.means = list(means)
            self.released = False

        def isOpened(self):
            return True

        def read(self):
            value = self.means.pop(0)
            return True, TestPostReopenExposureTrust.Gray(value)

        def release(self):
            self.released = True

    def _agent(self):
        from backend.services.pc_agent.emotion_capture import EmotionCapture
        return EmotionCapture("http://test:8000")

    @pytest.mark.parametrize("reply", ["ok", "error", "wrong_pair", "malformed", "lost"])
    def test_desktop_sweep_requires_confirmation_of_last_measured_pair(self, monkeypatch, reply):
        from backend.services.pc_agent import emotion_capture as ec

        agent = self._agent()
        cap = agent._cap = self.Cap([v for v in [200, 40] * 3 for _ in range(4)])
        cap.set = Mock(return_value=True)
        agent._lux_exposure = -4
        monkeypatch.setattr(ec.time, "sleep", lambda _: None)

        def get(url):
            if url == agent._lux_calibrate_pending_endpoint:
                return ec.httpx.Response(200, json={"pending": True})
            if url == agent._lux_calibration_endpoint:
                return ec.httpx.Response(200, json={"exposure": -4})
            return Mock(json=lambda: {}, status_code=200)

        monkeypatch.setattr(agent._client, "get", get)

        def post(url, json):
            # Settings poll finishes while the server still shows our request.
            agent.poll_settings()
            if reply == "lost":
                raise ec.httpx.ReadTimeout("lost acknowledgement")
            config = dict(json)
            if reply == "wrong_pair":
                config["exposure"] = -6
            return ec.httpx.Response(
                500 if reply == "error" else 200,
                json=[] if reply == "malformed" else {"status": "ok", "config": config},
            )

        send = Mock(side_effect=post)
        monkeypatch.setattr(agent._client, "post", send)
        try:
            agent._run_lux_calibration(self.CV2)
            sent = send.call_args.kwargs["json"]
            assert sent["exposure"] == cap.set.call_args_list[-2].args[1] == -8
            assert sent["baseline_lux"] == 40
            assert cap.set.call_args.args == (self.CV2.CAP_PROP_AUTO_EXPOSURE, ec.EXPOSURE_AUTO)
            assert agent._lux_exposure == (-8 if reply == "ok" else None)
            assert not agent._take_calibrate_pending()
            # If a fresh poll still requests a sweep, the retry is legitimate.
            agent.poll_settings()
            assert agent._take_calibrate_pending()
        finally:
            agent.close()

    @pytest.mark.parametrize("failure", ["manual", "exposure", "restore", "dark"])
    def test_refused_setting_or_zero_baseline_never_posts(self, monkeypatch, failure):
        from backend.services.pc_agent import emotion_capture as ec

        agent = self._agent()
        cap = agent._cap = self.Cap([0.01 if failure == "dark" else 100] * 24)
        cap.set = Mock(side_effect=lambda prop, value: (prop, value) != {
            "manual": (self.CV2.CAP_PROP_AUTO_EXPOSURE, ec.EXPOSURE_MANUAL),
            "exposure": (self.CV2.CAP_PROP_EXPOSURE, -6),
            "restore": (self.CV2.CAP_PROP_AUTO_EXPOSURE, ec.EXPOSURE_AUTO),
        }.get(failure))
        monkeypatch.setattr(ec.time, "sleep", lambda _: None)
        post = Mock()
        monkeypatch.setattr(agent._client, "post", post)
        try:
            agent._run_lux_calibration(self.CV2)
            assert cap.set.call_args.args == (self.CV2.CAP_PROP_AUTO_EXPOSURE, ec.EXPOSURE_AUTO)
            assert cap.released is (failure == "restore")
            if failure in {"manual", "exposure"}:
                agent._lux_exposure = -6
                agent._sample_lux(self.CV2)
            post.assert_not_called()
        finally:
            agent.close()

    def test_slow_poll_cannot_override_new_calibration(self, monkeypatch):
        from backend.services.pc_agent import emotion_capture as ec

        agent = self._agent()
        cap = agent._cap = self.Cap([100] * 4)
        cap.set = Mock(return_value=True)
        monkeypatch.setattr(ec.time, "sleep", lambda _: None)
        monkeypatch.setattr(agent, "_post_lux_calibration", Mock(return_value=True))

        def get(url):
            if url == agent._lux_calibration_endpoint:
                agent._run_lux_calibration(self.CV2)
                return ec.httpx.Response(200, json={"exposure": -4})
            return Mock(json=lambda: {}, status_code=200)

        monkeypatch.setattr(agent._client, "get", get)
        try:
            agent.poll_settings()
            assert agent._lux_exposure == -6
        finally:
            agent.close()

    def test_dark_actual_frames_abstain_until_two_bright_frames(self):
        agent = self._agent()
        agent._lux_reopen_reference_mean = 24.5
        try:
            assert agent._reopened_frame_ready(self.CV2, self.Gray(2.0), 100.0) is False
            assert agent._lux_reopen_ready_streak == 0
            assert agent._reopened_frame_ready(self.CV2, self.Gray(12.0), 102.0) is False
            assert agent._lux_reopen_ready_streak == 1
            assert agent._reopened_frame_ready(self.CV2, self.Gray(13.0), 104.0) is True
            assert agent._lux_reopen_reference_mean is None
            assert agent._lux_reopen_started_at is None
            assert agent._last_lux_sample_at == 104.0
        finally:
            agent.close()

    def test_timeout_recycles_once_then_abstains_on_open_handle(self):
        agent = self._agent()
        first = self.Cap([])
        agent._cap = first
        agent._lux_reopen_reference_mean = 50.0
        agent._lux_reopen_started_at = 100.0
        try:
            assert agent._reopened_frame_ready(self.CV2, self.Gray(2.0), 106.0) is False
            assert first.released is True
            assert agent._cap is None
            assert agent._lux_reopen_recycle_count == 1
            assert agent._lux_reopen_reference_mean == 50.0

            second = self.Cap([])
            agent._cap = second
            assert agent._reopened_frame_ready(self.CV2, self.Gray(2.0), 107.0) is False
            assert agent._reopened_frame_ready(self.CV2, self.Gray(2.0), 113.0) is False
            assert second.released is False
            assert agent._cap is second
            assert agent._lux_reopen_exhausted is True
            assert agent._reopened_frame_ready(self.CV2, self.Gray(2.0), 120.0) is False
            assert second.released is False
        finally:
            agent.close()

    def test_normal_handle_has_no_recovery_gate(self):
        agent = self._agent()
        try:
            assert agent._reopened_frame_ready(self.CV2, self.Gray(0.0), 100.0) is True
            assert agent._lux_reopen_reference_mean is None
        finally:
            agent.close()

    def test_failed_lux_restore_carries_clean_recovery_transaction(self, monkeypatch):
        from backend.services.pc_agent import emotion_capture as ec

        cap = self.Cap([42.0] * 8)
        cap.set = lambda prop, value: True
        monkeypatch.setattr(ec.time, "sleep", lambda _: None)
        monkeypatch.setattr(ec, "_lux_auto_recovery_needs_reopen", lambda *args: True)
        agent = self._agent()
        agent._cap = cap
        agent._lux_exposure = -6.0
        monkeypatch.setattr(agent, "_post_lux", lambda value: None)
        try:
            agent._sample_lux(self.CV2)
            assert cap.released is True
            assert agent._cap is None
            assert agent._lux_reopen_reference_mean == 42.0
            assert agent._lux_reopen_started_at is None
            assert agent._lux_reopen_ready_streak == 0
            assert agent._lux_reopen_recycle_count == 0
            assert agent._lux_reopen_exhausted is False
        finally:
            agent.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_clear", [True, False])
async def test_desktop_calibration_commits_config_and_request_together(monkeypatch, ml_db, fail_clear):
    from sqlalchemy.ext.asyncio import AsyncSession

    from backend.api.routes.camera import DesktopLuxCalibration, post_desktop_lux_calibration
    from backend.models import AppSetting
    from backend.services.lux_channel import LuxChannel

    monkeypatch.setattr("backend.database.async_session", ml_db)
    config = "desktop_lux_calibration_config"
    pending = "desktop_lux_calibrate_requested"
    channel = LuxChannel("bedroom", baseline_lux=80)
    old_sample = datetime.now(timezone.utc) - timedelta(seconds=5)
    channel.update(120, captured_at=old_sample)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(bedroom_lux=channel)))
    payload = DesktopLuxCalibration(exposure=-8, baseline_lux=40)
    async with ml_db.begin() as session:
        session.add(AppSetting(key=config, value={"exposure": -6, "baseline_lux": 80}))
        session.add(AppSetting(key=pending, value={"requested": True}))

    if fail_clear:
        merge = AsyncSession.merge

        async def reject_clear(session, setting):
            if setting.key == pending:
                await session.flush()
                raise RuntimeError("clear failed")
            return await merge(session, setting)

        monkeypatch.setattr(AsyncSession, "merge", reject_clear)
        with pytest.raises(RuntimeError, match="clear failed"):
            await post_desktop_lux_calibration(payload, request)
    else:
        result = await post_desktop_lux_calibration(payload, request)
        assert result["status"] == "ok"

    async with ml_db() as session:
        saved = (await session.get(AppSetting, config)).value
        assert (await session.get(AppSetting, pending)).value == {"requested": fail_clear}
    assert saved["exposure"] == (-6 if fail_clear else -8)
    assert saved["baseline_lux"] == channel.baseline_lux == (80 if fail_clear else 40)
    if fail_clear:
        assert channel.ema_lux == 120 and channel.last_lux_update == old_sample
        return

    # A delayed reading from the old exposure must not reseed the new EMA.
    assert channel.ema_lux is None and channel.last_lux_update is None
    channel.update(100, captured_at=old_sample + timedelta(seconds=1))
    assert channel.snapshot("bedroom") is None
    channel.update(60)
    assert channel.ema_lux == 60
    channel.update(20)
    assert channel.ema_lux == pytest.approx(48)
