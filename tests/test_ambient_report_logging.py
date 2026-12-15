"""No hardware or network. Logging must never control HTTP delivery."""
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest

from backend.services.pc_agent import ambient_monitor as ambient


class ReportLoggingTests(unittest.TestCase):
    def run_loop(self, shadow, ticks, failed=()):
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
            "mode_signal": "quiet", "top_class": "silence", "confidence": 0.95,
            "all_scores": {}, "raw_yamnet_top5": [], "inference_ms": 1,
        }

        def post(endpoint, json):
            calls.append((endpoint, json))
            if len(calls) in failed:
                raise ambient.httpx.ConnectError("private endpoint")
            return Mock()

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
        self.assertEqual(len(logs), 3)  # Startup and one summary per endpoint.
        self.assertIn("Ambient activity reports delivered: 61", logs)
        self.assertIn("Ambient audio decision reports delivered: 61", logs)

    def test_failures_recover_per_endpoint_without_changing_cadence(self):
        calls, logs = self.run_loop(False, 4, failed=(1, 3, 4))
        self.assertEqual(len(calls), 8)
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

    def test_persistent_failure_summary_counts_only_affected_endpoint(self):
        calls, logs = self.run_loop(False, 62, failed=range(1, 124, 2))
        self.assertEqual(len(calls), 124)
        self.assertEqual(logs.count("Ambient activity report failed"), 1)
        self.assertEqual(logs.count("Ambient activity consecutive failures: 61"), 1)
        self.assertIn("Ambient audio decision reports delivered: 61", logs)
        self.assertFalse(any("recovered" in message for message in logs))
