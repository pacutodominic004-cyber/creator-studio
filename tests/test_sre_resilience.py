import unittest
from unittest.mock import MagicMock, patch
import requests
import net_session


class TestNetSessionSRE(unittest.TestCase):
    def test_permanent_4xx_fails_fast_without_retries(self):
        for code in (400, 401, 403, 404, 422):
            sess = MagicMock()
            sess.request.return_value = MagicMock(status_code=code, headers={})
            with patch("net_session.time.sleep") as m_sleep:
                out = net_session.request_with_retry(sess, "POST", "https://api.test/x", retries=4)
            self.assertEqual(out.status_code, code)
            self.assertEqual(sess.request.call_count, 1)
            m_sleep.assert_not_called()
            self.assertEqual(net_session.classify_http_status(code), "permanent")

    def test_429_honors_retry_after_header_and_recovers(self):
        sess = MagicMock()
        sess.request.side_effect = [
            MagicMock(status_code=429, headers={"Retry-After": "3"}),
            MagicMock(status_code=200, headers={}),
        ]
        with patch("net_session.time.sleep") as m_sleep:
            out = net_session.request_with_retry(sess, "GET", "https://api.test/x", retries=3)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(sess.request.call_count, 2)
        m_sleep.assert_called_once_with(3.0)

    def test_exponential_backoff_jitter_bounded_and_capped(self):
        for attempt in range(6):
            cap = min(net_session.MAX_BACKOFF_SEC, 1.5 * (2 ** attempt))
            for _ in range(10):
                d = net_session._retry_delay(attempt, 1.5, jitter=True)
                self.assertGreaterEqual(d, cap * 0.5)
                self.assertLessEqual(d, cap)

    def test_retry_budget_stops_retry_storm(self):
        budget = net_session.RetryBudget(max_ratio=0.1, min_burst=2, window_sec=60.0)
        sess = MagicMock()
        sess.request.return_value = MagicMock(status_code=503, headers={})
        with patch("net_session.time.sleep"):
            out = net_session.request_with_retry(sess, "GET", "https://api.test/x", retries=5, budget=budget)
        self.assertEqual(out.status_code, 503)
        self.assertEqual(sess.request.call_count, 3)

    def test_single_layer_retries_suspends_and_restores_urllib3_retry(self):
        with patch("net_session.probe_local_proxy", return_value=False):
            sess = net_session.make_studio_session(retries=4, quiet=True)
        seen = []

        def fake_req(method, url, **kw):
            seen.append(sess.adapters["https://"].max_retries.total)
            return MagicMock(status_code=200, headers={})

        sess.request = fake_req
        net_session.request_with_retry(sess, "GET", "https://api.test/x", retries=3)
        self.assertEqual(seen, [0])
        self.assertEqual(sess.adapters["https://"].max_retries.total, 4)

    def test_studio_session_enforces_default_timeout(self):
        with patch("net_session.probe_local_proxy", return_value=False):
            sess = net_session.make_studio_session(quiet=True)
        with patch.object(requests.Session, "request", return_value=MagicMock(status_code=200)) as m_req:
            sess.get("https://api.test/health")
        self.assertEqual(m_req.call_args.kwargs["timeout"], net_session.DEFAULT_TIMEOUT)

    def test_deadline_stops_overshoot(self):
        sess = MagicMock()
        sess.request.side_effect = requests.exceptions.ConnectTimeout("slow")
        now = [100.0]

        def fake_sleep(sec):
            now[0] += sec + 1.0

        with patch("net_session.time.monotonic", side_effect=lambda: now[0]), \
             patch("net_session.time.sleep", side_effect=fake_sleep):
            with self.assertRaises((requests.exceptions.ConnectTimeout, TimeoutError)):
                net_session.request_with_retry(sess, "GET", "https://api.test/x", retries=5, backoff=2.0, deadline=1.5)
        self.assertLessEqual(sess.request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
