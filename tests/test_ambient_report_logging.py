"""No hardware or network. Logging must never control HTTP delivery."""
from types import SimpleNamespace

import numpy as np
from unittest.mock import Mock, patch
import unittest

from backend.services.pc_agent import ambient_monitor as ambient


def test_synthetic_monitor_loop_uses_fresh_pcm_once_per_poll_and_releases_it_before_http(monkeypatch):
    clock = [100.0]
    polls, requests, reads, resets = [], [], [], []
    fake_time = SimpleNamespace(monotonic=lambda: clock[0], time=lambda: clock[0])
    monkeypatch.setattr(ambient, "time", fake_time)
    monitor = ambient.AmbientMonitor()
    monitor._classifier_enabled = True
    monitor._init_audio = lambda: False

    def read(count, **kwargs):
        reads.append(count)
        clock[0] += count / 16000
        return np.full(count, len(reads), dtype=np.int16).tobytes()

    def classify(audio):
        polls.append(clock[0])
        assert len(audio) == 15600
        assert audio[0] * 32768 == len(reads) - 15
        assert audio[-1] * 32768 == len(reads)
        return SimpleNamespace(top_class="silence", confidence=.95, all_scores={},
                               raw_yamnet_top5=[], inference_ms=1)

    class Scene:
        def update(self, *_):
            return "quiet"

    def post(endpoint, *, json):
        assert not monitor._audio_buffer and monitor._window_started is None
        requests.append(endpoint)
        if len(requests) == 2:
            clock[0] += 6
            raise ambient.httpx.ReadTimeout("synthetic stall")
        return Mock()

    monitor._stream = SimpleNamespace(get_read_available=lambda: 0, read=read)
    monitor._classifier = SimpleNamespace(classify=classify, reset_history=lambda: resets.append(1))
    monitor._scene_state = Scene()
    monkeypatch.setattr(ambient, "AmbientMonitor", lambda **kwargs: monitor)
    monkeypatch.setattr(ambient.httpx, "Client", lambda **kwargs: SimpleNamespace(post=post, close=lambda: None))
    stop = SimpleNamespace(is_set=lambda: len(polls) == 3,
                           wait=lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    ambient.run_monitor("http://example.invalid", True, False, stop_event=stop)
    assert reads == [1024] * 48
    np.testing.assert_allclose(polls, [101.024, 108.048, 109.072])
    assert len(requests) == 6
    assert len(resets) == 2  # one gap reset, one shutdown reset


class ReportLoggingTests(unittest.TestCase):
    def run_loop(self, shadow, ticks, failed=(), *, override=None, signal="quiet"):
        clock = [1000]
        calls = []
        client = Mock()
        stop = Mock()
        stop.is_set.side_effect = [False] * ticks + [True]
        stop.wait.side_effect = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        monitor = Mock(threshold=800, _last_avg_rms=1.0)
        monitor._init_audio.return_value = False
        monitor.check.return_value = "quiet"
        monitor.classify_scene.return_value = {
            "mode_signal": signal, "top_class": "silence", "confidence": 0.95,
            "all_scores": {}, "raw_yamnet_top5": [], "inference_ms": 1,
        }

        def post(endpoint, json):
            calls.append((endpoint, json))
            if len(calls) in failed:
                raise ambient.httpx.ConnectError("private endpoint")
            response = Mock()
            receipt = {
                "status": "ok", "reported_mode": "idle", "source": "audio_ml",
                "reason": "accepted", "semantic_mode": "idle", "authoritative_mode": "idle",
                "semantic_disposition": "accepted", "accepted_mode": "idle",
                "fusion_submitted": True, "included_in_fusion": True,
                "fusion_eligible_at_submission": True,
            }
            if isinstance(override, Exception):
                response.json.side_effect = override
            elif isinstance(override, dict):
                response.json.return_value = {**receipt, **override}
            else:
                response.json.return_value = receipt if override is None else override
            return response

        client.post.side_effect = post
        fake_time = SimpleNamespace(monotonic=lambda: clock[0], time=lambda: clock[0])
        with (
            patch.object(ambient, "time", fake_time),
            patch.object(ambient, "AmbientMonitor", return_value=monitor),
            patch.object(ambient.httpx, "Client", return_value=client),
            self.assertLogs(ambient.logger, level="DEBUG") as logs,
        ):
            ambient.run_monitor("http://example.invalid", True, shadow, stop_event=stop)
        client.close.assert_called_once()
        monitor.close.assert_called_once()
        return calls, [record.getMessage() for record in logs.records]

    def test_active_success_totals_leave_both_requests_intact(self):
        calls, logs = self.run_loop(False, 61)
        self.assertEqual(len(calls), 122)
        for activity, decision in zip(calls[::2], calls[1::2]):
            self.assertTrue(activity[0].endswith("/automation/activity"))
            self.assertEqual(activity[1]["mode"], "idle")
            self.assertEqual(activity[1]["source"], "audio_ml")
            self.assertTrue(decision[0].endswith("/learning/audio-decision"))
            self.assertTrue(decision[1]["applied"])
            self.assertEqual(decision[1]["factors"]["activity_outcome"], "accepted")
        self.assertEqual(len(logs), 3)  # Startup and one summary per endpoint.
        self.assertIn("Ambient activity reports delivered: 61", logs)
        self.assertIn("Ambient audio decision reports delivered: 61", logs)

    def test_failures_recover_per_endpoint_without_changing_cadence(self):
        calls, logs = self.run_loop(False, 4, failed=(1, 3, 4))
        self.assertEqual(len(calls), 8)
        self.assertEqual([body["applied"] for _, body in calls[1::2]], [False, False, True, True])
        self.assertEqual(calls[1][1]["factors"]["activity_outcome"], "delivery_failed")
        self.assertEqual(logs.count("Ambient activity report failed"), 1)
        self.assertIn("Ambient activity recovered after 2 failures", logs)
        self.assertIn("Ambient audio decision recovered after 1 failures", logs)
        self.assertNotIn("private endpoint", str(logs))

    def test_shadow_keeps_existing_interval_and_never_reports_activity(self):
        calls, logs = self.run_loop(True, 61, failed=(1,))
        self.assertEqual(len(calls), 3)
        for url, payload in calls:
            self.assertTrue(url.endswith("/learning/audio-decision"))
            self.assertFalse(payload["applied"])
        self.assertIn("Ambient audio decision recovered after 1 failures", logs)

    def test_malformed_legacy_or_negative_receipts_do_not_claim_success(self):
        for override, expected in [
            (ValueError("malformed"), "unknown_receipt"), ([], "unknown_receipt"),
            ({"source": "ambient"}, "unknown_receipt"), ({"status": "error"}, "unknown_receipt"),
            ({"reason": "legacy_engine"}, "unknown_receipt"),
            ({"semantic_disposition": "rejected", "reason": "dnd_active"}, "rejected"),
            ({"semantic_disposition": "abstaining"}, "abstaining"),
            ({"reason": "manual_override_held"}, "not_applied"),
            ({"reason": "external_off_suppressed"}, "not_applied"),
            ({"reason": "accepted_owner_superseded"}, "not_applied"),
            ({"authoritative_mode": "watching"}, "not_applied"),
            ({"semantic_mode": "watching"}, "not_applied"),
            ({"accepted_mode": "watching"}, "not_applied"),
        ]:
            with self.subTest(override=override):
                calls, _ = self.run_loop(False, 1, override=override)
                self.assertEqual(len(calls), 2)
                decision = calls[-1][1]
                self.assertFalse(decision["applied"])
                self.assertEqual(decision["factors"]["activity_outcome"], expected)
                if expected == "rejected":
                    self.assertTrue(decision["factors"]["included_in_fusion"])

    def test_no_signal_logs_without_an_activity_request(self):
        calls, _ = self.run_loop(False, 1, signal=None)
        self.assertEqual(len(calls), 1)
        self.assertFalse(calls[0][1]["applied"])
        self.assertEqual(calls[0][1]["factors"]["activity_outcome"], "no_signal")

    def test_persistent_failure_summary_counts_only_affected_endpoint(self):
        calls, logs = self.run_loop(False, 62, failed=range(1, 124, 2))
        self.assertEqual(len(calls), 124)
        self.assertEqual(logs.count("Ambient activity report failed"), 1)
        self.assertEqual(logs.count("Ambient activity consecutive failures: 61"), 1)
        self.assertIn("Ambient audio decision reports delivered: 61", logs)
        self.assertFalse(any("recovered" in message for message in logs))
