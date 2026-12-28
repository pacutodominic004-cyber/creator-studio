#!/usr/bin/env python3
"""Shared resilient HTTP session & retry helpers for Authen Dom distribution scripts."""
import os
import socket
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import ConnectTimeoutError, ProtocolError, ReadTimeoutError
from urllib3.util.retry import Retry

LOCAL_PROXY_HOST = "127.0.0.1"
LOCAL_PROXY_PORT = 2080
LOCAL_PROXY_URL = f"http://{LOCAL_PROXY_HOST}:{LOCAL_PROXY_PORT}"
DEFAULT_STATUS_FORCELIST = (429, 500, 502, 503, 504)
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


def probe_local_proxy(host=LOCAL_PROXY_HOST, port=LOCAL_PROXY_PORT, timeout=0.3):
    """Fast TCP probe to detect whether local SingBox HTTP proxy is listening."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def make_studio_session(
    use_proxy=True,
    retries=4,
    backoff=1.5,
    retry_post=False,
    quiet=False,
):
    """Build a requests.Session with urllib3 Retry + auto-detected local SingBox proxy."""
    session = requests.Session()
    allowed_methods = ["GET", "HEAD", "OPTIONS"]
    if retry_post:
        allowed_methods.append("POST")

    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        status=retries,
        backoff_factor=backoff,
        status_forcelist=list(DEFAULT_STATUS_FORCELIST),
        allowed_methods=allowed_methods,
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    if use_proxy and not (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")):
        if probe_local_proxy():
            session.proxies.update({"http": LOCAL_PROXY_URL, "https": LOCAL_PROXY_URL})
            if not quiet:
                print(f"[NET] Using local proxy {LOCAL_PROXY_URL}")

    return session


def _retry_delay(attempt, backoff, response=None):
    if response is not None:
        retry_after = response.headers.get("Retry-After") if getattr(response, "headers", None) else None
        if retry_after is not None:
            try:
                return max(0.0, min(float(retry_after), 60.0))
            except ValueError:
                pass
    return backoff * (2 ** attempt)


def request_with_retry(
    session,
    method,
    url,
    retries=4,
    backoff=1.5,
    retry_statuses=DEFAULT_STATUS_FORCELIST,
    **kwargs,
):
    """Execute an HTTP request with explicit retry/backoff on transient transport and 429/5xx errors.

    Safe for GET/HEAD/PUT chunks and idempotent POST status checks (e.g. TikTok status/fetch,
    Meta status polling, OAuth token refresh).
    """
    sess = session or make_studio_session(retries=retries, backoff=backoff, quiet=True)
    kwargs.setdefault("timeout", 30)
    verb = method.upper()

    data = kwargs.get("data")
    data_start_pos = None
    if hasattr(data, "tell") and hasattr(data, "seek"):
        try:
            data_start_pos = data.tell()
        except Exception:
            data_start_pos = None

    last_exc = None
    for attempt in range(retries + 1):
        if attempt > 0 and data_start_pos is not None:
            try:
                data.seek(data_start_pos)
            except Exception:
                pass
        try:
            resp = sess.request(verb, url, **kwargs)
            if resp.status_code in retry_statuses and attempt < retries:
                delay = _retry_delay(attempt, backoff, response=resp)
                time.sleep(delay)
                continue
            return resp
        except TRANSIENT_EXCEPTIONS as exc:
            last_exc = exc
            if attempt >= retries:
                raise
            delay = _retry_delay(attempt, backoff)
            time.sleep(delay)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"request_with_retry exhausted without response for {verb} {url}")
