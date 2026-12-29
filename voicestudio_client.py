#!/usr/bin/env python3
"""VoiceStudio local/remote OpenAI-compatible TTS & ASR client and CLI.

Reads ~/.config/studio/voicestudio.json (overridable via VOICESTUDIO_URL and
VOICESTUDIO_API_KEY). Bypasses proxies for loopback hosts (127.0.0.1/localhost)
while respecting HTTPS_PROXY/HTTP_PROXY for remote hosts.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "studio" / "voicestudio.json"
DEFAULT_BASE_URL = "http://127.0.0.1:3900"
DEFAULT_TTS_MODEL = "tts-1"
DEFAULT_ASR_MODEL = "whisper-1"
OFFLINE_EXPORTS_DIR = Path.home() / "storage" / "downloads" / "VoiceStudio"


class VoiceStudioError(RuntimeError):
    """Base error for VoiceStudio client operations."""


class VoiceStudioConnectionError(VoiceStudioError):
    """Raised when the VoiceStudio server is offline or unreachable."""

    def __init__(self, base_url: str, reason: str = "") -> None:
        self.base_url = base_url
        self.reason = reason
        super().__init__(format_offline_guidance(base_url, reason))


class VoiceStudioAPIError(VoiceStudioError):
    """Raised when the VoiceStudio server returns an HTTP error status."""

    def __init__(self, base_url: str, status_code: int, detail: str = "") -> None:
        self.base_url = base_url
        self.status_code = status_code
        self.detail = detail
        msg = f"VoiceStudio API error HTTP {status_code} from {base_url}"
        if detail:
            msg += f": {detail}"
        super().__init__(msg)


@dataclass
class VoiceStudioConfig:
    base_url: str = DEFAULT_BASE_URL
    api_key: str = field(default="", repr=False)
    default_voice: str = ""
    default_model: str = DEFAULT_TTS_MODEL
    asr_model: str = DEFAULT_ASR_MODEL
    timeout: float = 120.0
    config_path: Path = DEFAULT_CONFIG_PATH


def format_offline_guidance(base_url: str, reason: str = "") -> str:
    """Return user-friendly guidance when VoiceStudio cannot be reached."""
    lines = [
        f"VoiceStudio server is unreachable at {base_url}.",
    ]
    if reason:
        lines.append(f"  Detail: {reason}")
    lines.extend([
        "  Troubleshooting:",
        f"  1. Start VoiceStudio (or open the VoiceStudio Android app and enable its local API server on {base_url}).",
        f"  2. Verify base_url in {DEFAULT_CONFIG_PATH} or override with VOICESTUDIO_URL.",
        f"  3. For offline APK exports, save WAVs to {OFFLINE_EXPORTS_DIR}/ and pass --voiceover-wav <path.wav>.",
    ])
    return "\n".join(lines)


def is_loopback_url(url: str) -> bool:
    """Return True if URL targets a loopback host that must bypass any proxy."""
    try:
        host = (urlparse(url).hostname or "").strip().lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.startswith("127.")


def load_config(
    config_path: str | Path | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
) -> VoiceStudioConfig:
    """Load VoiceStudio settings from JSON config + environment overrides."""
    cfg_path = Path(
        os.path.expanduser(
            str(config_path or os.environ.get("VOICESTUDIO_CONFIG") or DEFAULT_CONFIG_PATH)
        )
    )
    raw: dict[str, Any] = {}
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, json.JSONDecodeError) as exc:
            raise VoiceStudioError(f"Failed to parse VoiceStudio config {cfg_path}: {exc}") from exc

    resolved_url = str(
        base_url
        or os.environ.get("VOICESTUDIO_URL")
        or raw.get("base_url")
        or raw.get("url")
        or DEFAULT_BASE_URL
    ).strip().rstrip("/")
    if not resolved_url:
        resolved_url = DEFAULT_BASE_URL

    resolved_key = str(
        api_key
        if api_key is not None
        else (
            os.environ.get("VOICESTUDIO_API_KEY")
            or raw.get("api_key")
            or raw.get("token")
            or raw.get("key")
            or ""
        )
    ).strip()

    default_voice = str(
        os.environ.get("VOICESTUDIO_VOICE")
        or raw.get("default_voice")
        or raw.get("voice")
        or ""
    ).strip()

    default_model = str(
        os.environ.get("VOICESTUDIO_MODEL")
        or raw.get("default_model")
        or raw.get("tts_model")
        or raw.get("model")
        or DEFAULT_TTS_MODEL
    ).strip() or DEFAULT_TTS_MODEL

    asr_model = str(
        os.environ.get("VOICESTUDIO_ASR_MODEL")
        or raw.get("asr_model")
        or raw.get("transcription_model")
        or raw.get("stt_model")
        or DEFAULT_ASR_MODEL
    ).strip() or DEFAULT_ASR_MODEL

    try:
        timeout = float(raw.get("timeout") or 120.0)
    except (TypeError, ValueError):
        timeout = 120.0

    return VoiceStudioConfig(
        base_url=resolved_url,
        api_key=resolved_key,
        default_voice=default_voice,
        default_model=default_model,
        asr_model=asr_model,
        timeout=max(5.0, timeout),
        config_path=cfg_path,
    )


def make_session(base_url: str, api_key: str = "") -> requests.Session:
    """Create a requests.Session bypassing proxies for loopback URLs only."""
    session = requests.Session()
    if is_loopback_url(base_url):
        session.trust_env = False
        session.proxies = {"http": None, "https": None}
    else:
        session.trust_env = True
    if api_key:
        session.headers["Authorization"] = f"Bearer {api_key}"
    return session


def _sanitize_error_detail(resp: requests.Response, api_key: str = "") -> str:
    detail = ""
    try:
        body = resp.json()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("detail") or err)
            else:
                detail = str(err or body.get("detail") or body.get("message") or body)
        else:
            detail = str(body)
    except ValueError:
        detail = (resp.text or "").strip()
    detail = re.sub(r"\s+", " ", detail).strip()[:400]
    if api_key and api_key in detail:
        detail = detail.replace(api_key, "[REDACTED]")
    return detail


def probe_audio_duration(audio_path: Path) -> float:
    """Return audio duration in seconds via stdlib wave or ffprobe."""
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if frames > 0 and rate > 0:
                    return frames / float(rate)
        except (wave.Error, OSError):
            pass
    if shutil.which("ffprobe"):
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(audio_path),
            ],
            text=True,
        ).strip()
        dur = float(out)
        if dur > 0:
            return dur
    raise VoiceStudioError(f"Could not determine duration for audio file: {audio_path}")


def _distribute_words(text: str, start_sec: float, end_sec: float) -> list[dict[str, Any]]:
    tokens = [t.strip() for t in re.split(r"\s+", (text or "").strip()) if t.strip()]
    if not tokens:
        return []
    start_sec = max(0.0, float(start_sec))
    span = max(0.04 * len(tokens), float(end_sec) - start_sec)
    weights = [max(1, len(re.sub(r"[^A-Za-z0-9]", "", tok))) for tok in tokens]
    total_w = float(sum(weights))
    out: list[dict[str, Any]] = []
    cur = start_sec
    for tok, w in zip(tokens, weights):
        dur = max(0.04, span * (w / total_w))
        en = min(start_sec + span, cur + dur)
        if en < cur + 0.04:
            en = cur + 0.04
        out.append({"word": tok, "start": round(cur, 3), "end": round(en, 3)})
        cur = en
    return out


def _normalize_word_entries(raw_words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    prev_end = 0.0
    for item in raw_words:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or item.get("text") or "").strip()
        if not word:
            continue
        try:
            st = max(0.0, float(item.get("start", prev_end)))
        except (TypeError, ValueError):
            st = prev_end
        try:
            en = float(item.get("end", st + 0.04))
        except (TypeError, ValueError):
            en = st + 0.04
        if st < prev_end and (prev_end - st) < 0.02:
            st = prev_end
        if en < st + 0.04:
            en = st + 0.04
        normalized.append({"word": word, "start": round(st, 3), "end": round(en, 3)})
        prev_end = en
    return normalized


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def estimate_words_json(
    wav_path: str | Path,
    text: str,
    out_words_json: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Build fallback words.json entries proportionally across audio duration."""
    wav_p = Path(os.path.expanduser(str(wav_path))).resolve()
    dur = probe_audio_duration(wav_p)
    words = _distribute_words(text, 0.0, dur)
    if not words:
        raise VoiceStudioError("Cannot estimate words.json from empty text.")
    if out_words_json is not None:
        out_p = Path(os.path.expanduser(str(out_words_json))).resolve()
        _atomic_write_bytes(out_p, (json.dumps(words, indent=2) + "\n").encode("utf-8"))
    return words


def _extract_words_from_transcription(
    payload: Any,
    wav_path: Path,
    fallback_text: str | None = None,
) -> list[dict[str, Any]]:
    """Convert OpenAI/Whisper verbose_json response into ~/studio/fb words.json schema."""
    if isinstance(payload, list):
        words = _normalize_word_entries(payload)
        if words:
            return words

    if isinstance(payload, dict):
        # 1. Direct top-level word timestamps (OpenAI verbose_json word granularity)
        if isinstance(payload.get("words"), list) and payload["words"]:
            words = _normalize_word_entries(payload["words"])
            if words:
                return words

        # 2. Word timestamps nested inside segments
        segs = payload.get("segments")
        if isinstance(segs, list) and segs:
            nested: list[dict[str, Any]] = []
            for seg in segs:
                if isinstance(seg, dict) and isinstance(seg.get("words"), list):
                    nested.extend(seg["words"])
            words = _normalize_word_entries(nested)
            if words:
                return words

            # 3. Fallback: distribute each segment's text across [seg.start, seg.end]
            seg_est: list[dict[str, Any]] = []
            for seg in segs:
                if not isinstance(seg, dict):
                    continue
                seg_txt = str(seg.get("text") or "").strip()
                if not seg_txt:
                    continue
                st = float(seg.get("start") or 0.0)
                en = float(seg.get("end") or (st + 0.5))
                seg_est.extend(_distribute_words(seg_txt, st, en))
            words = _normalize_word_entries(seg_est)
            if words:
                return words

        # 4. Fallback: full transcript text distributed across audio duration
        txt = str(payload.get("text") or fallback_text or "").strip()
        if txt:
            dur = probe_audio_duration(wav_path)
            words = _distribute_words(txt, 0.0, dur)
            if words:
                return words

    if fallback_text and fallback_text.strip():
        dur = probe_audio_duration(wav_path)
        words = _distribute_words(fallback_text, 0.0, dur)
        if words:
            return words

    raise VoiceStudioError(f"Transcription returned no usable words for {wav_path}")


class VoiceStudioClient:
    """HTTP client for a local or remote VoiceStudio speech API server."""

    def __init__(self, config: VoiceStudioConfig | None = None) -> None:
        self.config = config or load_config()
        self.session = make_session(self.config.base_url, self.config.api_key)

    @property
    def base_url(self) -> str:
        return self.config.base_url

    def _url(self, path: str) -> str:
        return f"{self.config.base_url}/{path.lstrip('/')}"

    def _request(self, method: str, path: str, timeout: float | None = None, **kwargs: Any) -> requests.Response:
        url = self._url(path)
        req_timeout = timeout if timeout is not None else self.config.timeout
        try:
            return self.session.request(method, url, timeout=req_timeout, **kwargs)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            reason = str(exc)
            if self.config.api_key and self.config.api_key in reason:
                reason = reason.replace(self.config.api_key, "[REDACTED]")
            raise VoiceStudioConnectionError(self.config.base_url, reason) from exc
        except requests.exceptions.RequestException as exc:
            reason = str(exc)
            if self.config.api_key and self.config.api_key in reason:
                reason = reason.replace(self.config.api_key, "[REDACTED]")
            raise VoiceStudioError(f"VoiceStudio request failed ({self.config.base_url}): {reason}") from exc

    def health_check(self, check_well_known: bool = True, timeout: float = 5.0) -> dict[str, Any]:
        """Query GET /health and optionally GET /.well-known/voicestudio-speech."""
        resp = self._request("GET", "/health", timeout=timeout)
        if not (200 <= resp.status_code < 300):
            raise VoiceStudioAPIError(
                self.config.base_url,
                resp.status_code,
                _sanitize_error_detail(resp, self.config.api_key),
            )
        try:
            health_body: Any = resp.json()
        except ValueError:
            health_body = {"raw": resp.text.strip()}

        well_known: Any = None
        if check_well_known:
            try:
                wk_resp = self._request("GET", "/.well-known/voicestudio-speech", timeout=timeout)
                if 200 <= wk_resp.status_code < 300:
                    try:
                        well_known = wk_resp.json()
                    except ValueError:
                        well_known = {"raw": wk_resp.text.strip()}
            except VoiceStudioError:
                well_known = None

        return {
            "ok": True,
            "base_url": self.config.base_url,
            "status_code": resp.status_code,
            "health": health_body,
            "well_known": well_known,
        }

    def list_voices(self, timeout: float = 15.0) -> list[dict[str, Any]]:
        """Query GET /v1/audio/voices and return normalized voice records."""
        resp = self._request("GET", "/v1/audio/voices", timeout=timeout)
        if not (200 <= resp.status_code < 300):
            raise VoiceStudioAPIError(
                self.config.base_url,
                resp.status_code,
                _sanitize_error_detail(resp, self.config.api_key),
            )
        try:
            payload = resp.json()
        except ValueError as exc:
            raise VoiceStudioError(f"Invalid JSON from /v1/audio/voices at {self.config.base_url}") from exc

        if isinstance(payload, list):
            raw_voices = payload
        elif isinstance(payload, dict):
            raw_voices = (
                payload.get("voices")
                or payload.get("data")
                or payload.get("items")
                or []
            )
        else:
            raw_voices = []

        voices: list[dict[str, Any]] = []
        for item in raw_voices:
            if isinstance(item, str):
                voices.append({
                    "voice_id": item,
                    "name": item,
                    "addressable_by_name": True,
                })
            elif isinstance(item, dict):
                vid = str(item.get("voice_id") or item.get("id") or item.get("name") or "").strip()
                name = str(item.get("name") or item.get("display_name") or vid).strip()
                rec = dict(item)
                rec["voice_id"] = vid
                rec["name"] = name
                if "addressable_by_name" not in rec:
                    rec["addressable_by_name"] = None
                voices.append(rec)
        return voices

    def synthesize_speech(
        self,
        text: str,
        out_wav: str | Path,
        voice: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> Path:
        """POST /v1/audio/speech and write clean binary WAV output."""
        clean_text = str(text or "").strip()
        if not clean_text:
            raise VoiceStudioError("Cannot synthesize empty text.")

        chosen_model = str(model or self.config.default_model or DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL
        chosen_voice = str(voice if voice is not None else self.config.default_voice).strip()
        payload: dict[str, Any] = {
            "model": chosen_model,
            "voice": chosen_voice,
            "input": clean_text,
            "response_format": "wav",
        }
        resp = self._request(
            "POST",
            "/v1/audio/speech",
            timeout=timeout,
            json=payload,
            headers={"Accept": "audio/wav, application/octet-stream, */*"},
        )
        if not (200 <= resp.status_code < 300):
            raise VoiceStudioAPIError(
                self.config.base_url,
                resp.status_code,
                _sanitize_error_detail(resp, self.config.api_key),
            )

        content_type = (resp.headers.get("Content-Type") or "").lower()
        data = resp.content or b""
        if "application/json" in content_type or not data:
            raise VoiceStudioAPIError(
                self.config.base_url,
                resp.status_code,
                _sanitize_error_detail(resp, self.config.api_key) or "Empty audio response",
            )
        if len(data) < 44:
            raise VoiceStudioError(f"VoiceStudio returned truncated audio ({len(data)} bytes).")

        out_path = Path(os.path.expanduser(str(out_wav))).resolve()
        if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            _atomic_write_bytes(out_path, data)
            return out_path

        # If server returned non-WAV audio (e.g. MP3/OGG), transcode to clean PCM WAV when ffmpeg is available
        if shutil.which("ffmpeg"):
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fd, raw_tmp = tempfile.mkstemp(prefix=".vs_raw_", dir=str(out_path.parent))
            wav_tmp = out_path.with_name(f".{out_path.name}.conv.wav")
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                subprocess.run(
                    [
                        "ffmpeg",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        raw_tmp,
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(wav_tmp),
                    ],
                    check=True,
                )
                os.replace(wav_tmp, out_path)
                return out_path
            finally:
                for p in (raw_tmp, str(wav_tmp)):
                    try:
                        if os.path.exists(p):
                            os.unlink(p)
                    except OSError:
                        pass

        _atomic_write_bytes(out_path, data)
        return out_path

    def transcribe_to_words_json(
        self,
        wav_path: str | Path,
        out_words_json: str | Path,
        model: str | None = None,
        fallback_text: str | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """POST /v1/audio/transcriptions and write ~/studio/fb words.json schema."""
        wav_p = Path(os.path.expanduser(str(wav_path))).resolve()
        if not wav_p.is_file() or wav_p.stat().st_size == 0:
            raise FileNotFoundError(f"Audio file not found or empty: {wav_p}")

        primary_model = str(model or self.config.asr_model or DEFAULT_ASR_MODEL).strip() or DEFAULT_ASR_MODEL
        models_to_try = [primary_model]
        if primary_model != DEFAULT_ASR_MODEL:
            models_to_try.append(DEFAULT_ASR_MODEL)

        resp: requests.Response | None = None
        last_api_err: VoiceStudioAPIError | None = None
        for idx, chosen_model in enumerate(models_to_try):
            with wav_p.open("rb") as fh:
                files = {"file": (wav_p.name, fh, "audio/wav")}
                form_data = [
                    ("model", chosen_model),
                    ("response_format", "verbose_json"),
                    ("timestamp_granularities[]", "word"),
                ]
                resp = self._request(
                    "POST",
                    "/v1/audio/transcriptions",
                    timeout=timeout,
                    files=files,
                    data=form_data,
                )
            if 200 <= resp.status_code < 300:
                last_api_err = None
                break
            last_api_err = VoiceStudioAPIError(
                self.config.base_url,
                resp.status_code,
                _sanitize_error_detail(resp, self.config.api_key),
            )
            if idx + 1 < len(models_to_try):
                print(
                    f"[WARN] ASR model '{chosen_model}' failed (HTTP {resp.status_code}); retrying with '{models_to_try[idx + 1]}'...",
                    file=sys.stderr,
                )

        if last_api_err is not None or resp is None:
            raise last_api_err or VoiceStudioError("Transcription failed without a server response.")

        try:
            payload = resp.json()
        except ValueError:
            payload = {"text": resp.text.strip()}

        words = _extract_words_from_transcription(payload, wav_p, fallback_text=fallback_text)
        out_p = Path(os.path.expanduser(str(out_words_json))).resolve()
        _atomic_write_bytes(out_p, (json.dumps(words, indent=2) + "\n").encode("utf-8"))
        return words


def format_voices_table(voices: list[dict[str, Any]]) -> str:
    """Format voices clearly displaying voice_id, name, and addressable_by_name."""
    if not voices:
        return "No voices returned by VoiceStudio."
    rows = []
    for v in voices:
        vid = str(v.get("voice_id") or "")
        name = str(v.get("name") or "")
        abn = v.get("addressable_by_name")
        abn_str = "true" if abn is True else ("false" if abn is False else "-")
        rows.append((vid, name, abn_str))

    w_id = max(len("voice_id"), *(len(r[0]) for r in rows))
    w_name = max(len("name"), *(len(r[1]) for r in rows))
    w_abn = max(len("addressable_by_name"), *(len(r[2]) for r in rows))
    header = f"{'voice_id':<{w_id}}  {'name':<{w_name}}  {'addressable_by_name':<{w_abn}}"
    sep = f"{'-' * w_id}  {'-' * w_name}  {'-' * w_abn}"
    body = [f"{vid:<{w_id}}  {name:<{w_name}}  {abn:<{w_abn}}" for vid, name, abn in rows]
    return "\n".join([header, sep, *body])


# --- Module-level convenience functions ---

def health_check(check_well_known: bool = True, timeout: float = 5.0) -> dict[str, Any]:
    return VoiceStudioClient().health_check(check_well_known=check_well_known, timeout=timeout)


def list_voices(print_table: bool = False, timeout: float = 15.0) -> list[dict[str, Any]]:
    voices = VoiceStudioClient().list_voices(timeout=timeout)
    if print_table:
        print(format_voices_table(voices))
    return voices


def synthesize_speech(
    text: str,
    out_wav: str | Path,
    voice: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> Path:
    return VoiceStudioClient().synthesize_speech(
        text=text,
        out_wav=out_wav,
        voice=voice,
        model=model,
        timeout=timeout,
    )


def transcribe_to_words_json(
    wav_path: str | Path,
    out_words_json: str | Path,
    model: str | None = None,
    fallback_text: str | None = None,
    timeout: float | None = None,
) -> list[dict[str, Any]]:
    return VoiceStudioClient().transcribe_to_words_json(
        wav_path=wav_path,
        out_words_json=out_words_json,
        model=model,
        fallback_text=fallback_text,
        timeout=timeout,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="VoiceStudio OpenAI-compatible speech client (TTS + Whisper word alignment).",
    )
    ap.add_argument("--health", action="store_true", help="Check GET /health (and /.well-known/voicestudio-speech)")
    ap.add_argument("--voices", action="store_true", help="List available voices from GET /v1/audio/voices")
    ap.add_argument("--text", default="", help="Text to synthesize via POST /v1/audio/speech")
    ap.add_argument("--voice", default=None, help="Voice name or voice_id (overrides default_voice in config)")
    ap.add_argument("--model", default=None, help="TTS or ASR model/alias override")
    ap.add_argument("--out", default="", help="Output WAV path for --text synthesis")
    ap.add_argument("--words-out", default="", help="Output words.json path (for --transcribe or after --text)")
    ap.add_argument("--transcribe", default="", metavar="WAV", help="Transcribe an existing WAV file into words.json")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_arg_parser()
    args = ap.parse_args(argv)

    if not any((args.health, args.voices, args.text, args.transcribe)):
        ap.print_help()
        return 0

    try:
        client = VoiceStudioClient()

        if args.health:
            res = client.health_check(check_well_known=True)
            print(f"OK: VoiceStudio healthy at {res['base_url']} (HTTP {res['status_code']})")
            if res.get("health") is not None:
                print(f"  health: {json.dumps(res['health'], ensure_ascii=False)}")
            if res.get("well_known") is not None:
                print(f"  well-known: {json.dumps(res['well_known'], ensure_ascii=False)}")

        if args.voices:
            voices = client.list_voices()
            print(format_voices_table(voices))

        if args.text:
            if not args.out:
                print("Error: --out <path.wav> is required when using --text.", file=sys.stderr)
                return 2
            out_wav = client.synthesize_speech(
                text=args.text,
                out_wav=args.out,
                voice=args.voice,
                model=args.model,
            )
            size_kb = out_wav.stat().st_size / 1024.0
            print(f"Synthesized WAV: {out_wav} ({size_kb:.1f} KB)")
            if args.words_out:
                words = client.transcribe_to_words_json(
                    wav_path=out_wav,
                    out_words_json=args.words_out,
                    fallback_text=args.text,
                )
                print(f"Wrote word timestamps: {Path(os.path.expanduser(args.words_out)).resolve()} ({len(words)} words)")

        if args.transcribe:
            wav_in = Path(os.path.expanduser(args.transcribe)).resolve()
            words_out = (
                Path(os.path.expanduser(args.words_out)).resolve()
                if args.words_out
                else wav_in.with_name(f"{wav_in.stem}_words.json")
            )
            words = client.transcribe_to_words_json(
                wav_path=wav_in,
                out_words_json=words_out,
                model=args.model,
            )
            print(f"Wrote word timestamps: {words_out} ({len(words)} words)")

        return 0
    except VoiceStudioConnectionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (VoiceStudioError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
