import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import runpod_guard


class TestRunPodGuard(unittest.TestCase):
    def test_cost_estimation_and_ledger_summary(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            r1 = runpod_guard.append_ledger("p1", "NVIDIA L4", "track_05", 1800, ledger_path=lp)
            r2 = runpod_guard.append_ledger("p2", "NVIDIA A40", "ep01_4k", 3600 * 3.5, status="watchdog_killed", ledger_path=lp)
            self.assertAlmostEqual(r1["est_cost_usd"], 0.22, places=2)
            self.assertAlmostEqual(r2["est_cost_usd"], 2.415, places=2)
            recs = runpod_guard.load_ledger(lp, days=30)
            s = runpod_guard.summarize_spend(recs, daily_warn_usd=2.0, single_warn_usd=2.0)
            self.assertEqual(s["runs"], 2)
            self.assertEqual(s["watchdog_killed"], 1)
            self.assertTrue(any("High-cost" in a for a in s["alerts"]))
            self.assertTrue(any("24h spend" in a for a in s["alerts"]))

    def test_sweep_dry_run_never_deletes_runaway_pod(self):
        sess = MagicMock()
        pods = [
            {"id": "ok_1", "name": "fresh", "desiredStatus": "RUNNING", "uptimeInSeconds": 600, "gpuTypeId": "NVIDIA L4"},
            {"id": "bad_1", "name": "frozen", "desiredStatus": "RUNNING", "uptimeInSeconds": 5400, "gpuTypeId": "NVIDIA L4"},
        ]
        sess.request.return_value = MagicMock(status_code=200, json=lambda: pods, text="[]", headers={})
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            rep = runpod_guard.sweep_pods("rpa_test", max_mins=45, enforce=False, session=sess, ledger_path=lp)
            self.assertEqual(rep["checked"], 2)
            self.assertEqual([p["id"] for p in rep["over_limit"]], ["bad_1"])
            self.assertEqual(rep["terminated"], [])
            self.assertEqual(sess.request.call_count, 1)

    def test_sweep_enforce_kills_only_runaway_and_logs_ledger(self):
        sess = MagicMock()
        pods = [
            {"id": "ok_1", "name": "fresh", "desiredStatus": "RUNNING", "uptimeInSeconds": 600, "gpuTypeId": "NVIDIA L4"},
            {"id": "bad_1", "name": "frozen", "desiredStatus": "RUNNING", "uptimeInSeconds": 5400, "gpuTypeId": "NVIDIA L4"},
        ]
        sess.request.side_effect = [
            MagicMock(status_code=200, json=lambda: pods, text="[]", headers={}),
            MagicMock(status_code=200, json=lambda: {}, text="ok", headers={}),
        ]
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            rep = runpod_guard.sweep_pods("rpa_test", max_mins=45, enforce=True, session=sess, ledger_path=lp)
            self.assertEqual(rep["terminated"], ["bad_1"])
            recs = runpod_guard.load_ledger(lp, days=30)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["status"], "watchdog_killed")
            self.assertEqual(recs[0]["pod_id"], "bad_1")

    def test_sweep_fails_fast_on_401_without_retries(self):
        sess = MagicMock()
        sess.request.return_value = MagicMock(status_code=401, text="Unauthorized", headers={})
        with patch("net_session.time.sleep") as m_sleep:
            with self.assertRaises(RuntimeError):
                runpod_guard.sweep_pods("rpa_bad", session=sess)
        self.assertEqual(sess.request.call_count, 1)
        m_sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
