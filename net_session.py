#!/usr/bin/env python3
"""Shared resilient HTTP session & SRE retry helpers for Authen Dom distribution scripts."""
from email.utils import parsedate_to_datetime
import os
import random
import socket
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import ConnectTimeoutError, ProtocolError, ReadTimeoutError
from urllib3.util.retry import Retry

LOCAL_PROXY_HOST = "127.0.0.1"
LOCAL_PROXY_PORT = 2080
LOCAL_PROXY_URL = f"http://{LOCAL_PROXY_HOST}:{LOCAL_PROXY_PORT}"
DEFAULT_TIMEOUT = (10, 30)  # (connect_sec, read_sec)
MAX_BACKOFF_SEC = 30.0
MAX_RETRY_AFTER_SEC = 60.0
DEFAULT_STATUS_FORCELIST = (429, 500, 502, 503, 504)
RETRIABLE_STATUSES = (408,) + DEFAULT_STATUS_FORCELIST
PERMANENT_STATUSES = (400, 401, 403, 404, 405, 410, 422)
TRANSIENT_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.SSLError,
    requests.exceptions.ChunkedEncodingError,
    ConnectionResetError,
    BrokenPipeError,
    TimeoutError,
    ProtocolError,
    ReadTimeoutError,
    ConnectTimeoutError,
)


def classify_http_status(status_code):
    """Classify HTTP status as 'ok', 'retriable', or 'permanent' (fail-fast)."""
    if status_code is None:
        return "retriable"
    if 200 <= status_code < 400:
        return "ok"
    if status_code in RETRIABLE_STATUSES or status_code >= 500:
        return "retriable"
    return "permanent"


class RetryBudget:
    """Per-client sliding retry budget (Google SRE) to stop retry storms."""

    def __init__(self, max_ratio=0.2, min_burst=10, window_sec=60.0):
        self.max_ratio, self.min_burst, self.window_sec = max_ratio, min_burst, window_sec
        self._reqs, self._retries = [], []

    def _prune(self, now):
        cut = now - self.window_sec
        self._reqs = [t for t in self._reqs if t >= cut]
        self._retries = [t for t in self._retries if t >= cut]

    def record_request(self):
        now = time.monotonic()
        self._prune(now)
        self._reqs.append(now)

    def allow_retry(self):
        now = time.monotonic()
        self._prune(now)
        allowed = max(self.min_burst, int(len(self._reqs) * self.max_ratio))
        if len(self._retries) >= allowed:
            return False
        self._retries.append(now)
        return True


class StudioSession(requests.Session):
    """requests.Session subclass that enforces a hard default timeout on every call."""

    def __init__(self, default_timeout=DEFAULT_TIMEOUT):
        super().__init__()
        self.default_timeout = default_timeout

    def request(self, method, url, **kwargs):
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = self.default_timeout
        return super().request(method, url, **kwargs)


def probe_local_proxy(host=LOCAL_PROXY_HOST, port=LOCAL_PROXY_PORT, timeout=0.3):
    """Fast TCP probe to detect whether local SingBox HTTP proxy is listening."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _build_retry(retries, backoff, allowed_methods):
    kw = dict(
        total=retries, connect=retries, read=retries, status=retries,
        backoff_factor=backoff, status_forcelist=list(DEFAULT_STATUS_FORCELIST),
        allowed_methods=allowed_methods, respect_retry_after_header=True,
        raise_on_status=False,
    )
    try:
        return Retry(backoff_jitter=0.5, backoff_max=MAX_BACKOFF_SEC, **kw)
    except TypeError:
        return Retry(**kw)


def make_studio_session(
    use_proxy=True, retries=4, backoff=1.5, retry_post=False,
    quiet=False, default_timeout=DEFAULT_TIMEOUT,
):
    """Build a StudioSession with jittered urllib3 Retry, hard timeout & local proxy."""
    session = StudioSession(default_timeout=default_timeout)
    methods = ["GET", "HEAD", "OPTIONS"] + (["POST"] if retry_post else [])
    adapter = HTTPAdapter(max_retries=_build_retry(retries, backoff, methods))
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    if use_proxy and not (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")):
        if probe_local_proxy():
            session.proxies.update({"http": LOCAL_PROXY_URL, "https": LOCAL_PROXY_URL})
            if not quiet:
                print(f"[NET] Using local proxy {LOCAL_PROXY_URL}")
    return session


def _parse_retry_after(value, cap=MAX_RETRY_AFTER_SEC):
    if value is None:
        return None
    try:
        return max(0.0, min(float(value), cap))
    except ValueError:
        pass
    try:
        return max(0.0, min(parsedate_to_datetime(str(value)).timestamp() - time.time(), cap))
    except Exception:
        return None


def _retry_delay(attempt, backoff, response=None, max_delay=MAX_BACKOFF_SEC, jitter=True):
    """Capped exponential backoff with equal jitter, honoring Retry-After headers."""
    if response is not None:
        hdrs = getattr(response, "headers", None)
        ra = _parse_retry_after(hdrs.get("Retry-After") if hdrs else None)
        if ra is not None:
            return ra
    raw = min(max_delay, max(0.0, backoff) * (2 ** attempt))
    return raw if (not jitter or raw <= 0.0) else raw * 0.5 + random.uniform(0.0, raw * 0.5)


def _suspend_adapter_retries(sess):
    """Prevent multi-layer retry amplification when request_with_retry owns retries."""
    saved, seen = [], set()
    if isinstance(sess, requests.Session):
        for adapter in getattr(sess, "adapters", {}).values():
            if id(adapter) not in seen and hasattr(adapter, "max_retries"):
                seen.add(id(adapter))
                saved.append((adapter, adapter.max_retries))
                adapter.max_retries = Retry(total=0, raise_on_status=False)
    return saved


def _clamp_timeout(timeout, rem):
    if isinstance(timeout, tuple):
        return (min(timeout[0], rem), min(timeout[1], rem))
    return min(float(timeout), rem)


def _get_stream_pos(data):
    if hasattr(data, "tell") and hasattr(data, "seek"):
        try:
            return data.tell()
        except Exception:
            return None
    return None


def request_with_retry(
    session, method, url, retries=4, backoff=1.5,
    retry_statuses=RETRIABLE_STATUSES, deadline=None, budget=None, jitter=True, **kwargs,
):
    """Single-layer SRE retry with jitter, deadlines, Retry-After & fail-fast 4xx."""
    sess = session or make_studio_session(retries=0, backoff=backoff, quiet=True)
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    verb = method.upper()
    end_ts = (time.monotonic() + float(deadline)) if deadline is not None else None
    if budget is not None:
        budget.record_request()

    data = kwargs.get("data")
    pos = _get_stream_pos(data)
    saved = _suspend_adapter_retries(sess)
    last_exc = None
    try:
        for attempt in range(retries + 1):
            if attempt > 0 and pos is not None:
                try:
                    data.seek(pos)
                except Exception:
                    pass
            kw = dict(kwargs)
            if end_ts is not None:
                rem = end_ts - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f"Deadline ({deadline}s) exceeded for {verb} {url}")
                kw["timeout"] = _clamp_timeout(kw.get("timeout", DEFAULT_TIMEOUT), rem)
            try:
                resp = sess.request(verb, url, **kw)
                if resp.status_code not in retry_statuses or attempt >= retries:
                    return resp
                if budget is not None and not budget.allow_retry():
                    return resp
                delay = _retry_delay(attempt, backoff, response=resp, jitter=jitter)
            except TRANSIENT_EXCEPTIONS as exc:
                last_exc = exc
                if attempt >= retries or (budget is not None and not budget.allow_retry()):
                    raise
                delay = _retry_delay(attempt, backoff, jitter=jitter)
            if end_ts is not None:
                rem = end_ts - time.monotonic()
                if rem <= 0:
                    if last_exc is not None:
                        raise last_exc
                    return resp
                delay = min(delay, rem)
            time.sleep(delay)
    finally:
        for adapter, prev in saved:
            adapter.max_retries = prev
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"request_with_retry exhausted without response for {verb} {url}")
