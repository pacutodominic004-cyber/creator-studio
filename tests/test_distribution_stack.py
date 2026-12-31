#!/usr/bin/env python3
"""Offline unit tests for Authen Dom distribution stack (zero live network calls)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ig_reel_helper
import net_session
import post_carousel
import release_manager
import studio_social_hub
import tiktok_poster


class DummyResponse:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text if text else (json.dumps(json_data) if json_data is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class TestNetSession(unittest.TestCase):
    def test_proxy_probe_attaches_local_proxy_when_open(self):
        env_clean = {k: v for k, v in os.environ.items() if k not in ("HTTPS_PROXY", "https_proxy")}
        fake_sock = mock.MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        fake_sock.__exit__.return_value = False
        with mock.patch.dict(os.environ, env_clean, clear=True):
            with mock.patch("net_session.socket.create_connection", return_value=fake_sock) as probe:
                sess = net_session.make_studio_session(use_proxy=True, quiet=True)
        probe.assert_called_once_with(("127.0.0.1", 2080), timeout=0.3)
        self.assertEqual(sess.proxies.get("https"), "http://127.0.0.1:2080")
        self.assertEqual(sess.proxies.get("http"), "http://127.0.0.1:2080")

    def test_proxy_probe_skips_when_env_proxy_set(self):
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://10.0.0.2:8080"}):
            with mock.patch("net_session.socket.create_connection") as probe:
                sess = net_session.make_studio_session(use_proxy=True, quiet=True)
        probe.assert_not_called()
        self.assertNotIn("https", sess.proxies)

    def test_proxy_probe_handles_closed_port(self):
        env_clean = {k: v for k, v in os.environ.items() if k not in ("HTTPS_PROXY", "https_proxy")}
        with mock.patch.dict(os.environ, env_clean, clear=True):
            with mock.patch("net_session.socket.create_connection", side_effect=OSError("refused")):
                sess = net_session.make_studio_session(use_proxy=True, quiet=True)
        self.assertEqual(sess.proxies, {})

    def test_request_with_retry_recovers_from_connection_reset(self):
        mock_sess = mock.MagicMock()
        ok_resp = DummyResponse(200, {"ok": True})
        mock_sess.request.side_effect = [
            ConnectionResetError(104, "Connection reset by peer"),
            requests.exceptions.ConnectionError("reset"),
            ok_resp,
        ]
        with mock.patch("net_session.time.sleep") as mock_sleep:
            resp = net_session.request_with_retry(
                mock_sess,
                "POST",
                "https://open.tiktokapis.com/v2/post/publish/status/fetch/",
                retries=4,
                backoff=0.5,
                json={"publish_id": "pub_123"},
            )
        self.assertIs(resp, ok_resp)
        self.assertEqual(mock_sess.request.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)
        delays = [c.args[0] for c in mock_sleep.call_args_list]
        self.assertTrue(0.25 <= delays[0] <= 0.5, delays)
        self.assertTrue(0.5 <= delays[1] <= 1.0, delays)

    def test_request_with_retry_recovers_from_503_and_timeout(self):
        mock_sess = mock.MagicMock()
        mock_sess.request.side_effect = [
            DummyResponse(503, {"error": "unavailable"}),
            requests.exceptions.Timeout("read timed out"),
            DummyResponse(200, {"status": "FINISHED"}),
        ]
        with mock.patch("net_session.time.sleep"):
            resp = net_session.request_with_retry(
                mock_sess,
                "GET",
                "https://graph.facebook.com/v27.0/12345",
                retries=3,
                backoff=0.1,
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(mock_sess.request.call_count, 3)

    def test_ig_reel_helper_make_meta_session_wraps_studio_session(self):
        with mock.patch("ig_reel_helper.make_studio_session", return_value="SENTINEL") as fn:
            res = ig_reel_helper.make_meta_session(quiet=True)
        self.assertEqual(res, "SENTINEL")
        fn.assert_called_once()


class TestRefactoredClientsOffline(unittest.TestCase):
    def test_studio_social_hub_test_connections_uses_net_session(self):
        cfg = {
            "telegram": {"bot_token": "fake_bot", "chat_id": "@authendom"},
            "facebook": {"page_id": "123456", "page_access_token": "fake_tok"},
        }
        mock_sess = mock.MagicMock()
        mock_sess.request.side_effect = [
            DummyResponse(200, {"ok": True, "result": {"username": "authendom_bot"}}),
            ConnectionResetError(104, "reset"),
            DummyResponse(200, {"id": "123456", "name": "Authen Dom"}),
        ]
        buf = io.StringIO()
        with mock.patch("net_session.time.sleep"):
            with contextlib.redirect_stdout(buf):
                studio_social_hub.test_connections(cfg, session=mock_sess)
        out = buf.getvalue()
        self.assertIn("[TELEGRAM] OK", out)
        self.assertIn("[FACEBOOK] OK", out)

    def test_tiktok_poster_refresh_and_upload_retries_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tt_path = tmp_path / "tiktok_tokens.json"
            hub_path = tmp_path / "social_tokens.json"
            hub_path.write_text(json.dumps({"telegram": {"chat_id": "@authendom"}}), encoding="utf-8")
            vid_path = tmp_path / "sample.mp4"
            vid_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 1024)

            tt = {
                "client_key": "ck",
                "client_secret": "cs",
                "access_token": "old_tok",
                "refresh_token": "ref_tok",
                "expires_at": 0,
            }
            mock_sess = mock.MagicMock()
            mock_sess.request.side_effect = [
                # 1. OAuth refresh succeeds after one reset
                ConnectionResetError(104, "reset"),
                DummyResponse(200, {"access_token": "new_tok", "expires_in": 86400, "refresh_token": "new_ref"}),
                # 2. Inbox init
                DummyResponse(200, {"error": {"code": "ok"}, "data": {"publish_id": "v_inbox_999", "upload_url": "https://upload.example/put"}}),
                # 3. Chunk PUT recovers from ConnectionResetError
                ConnectionResetError(104, "reset during PUT"),
                DummyResponse(201, {}),
                # 4. status/fetch recovers from ConnectionResetError
                ConnectionResetError(104, "reset during status/fetch"),
                DummyResponse(200, {"data": {"status": "SEND_TO_USER_INBOX"}}),
            ]
            buf = io.StringIO()
            with mock.patch.object(tiktok_poster, "CFG_DIR", tmp_path), \
                 mock.patch.object(tiktok_poster, "TT_PATH", tt_path), \
                 mock.patch.object(tiktok_poster, "HUB_PATH", hub_path), \
                 mock.patch("net_session.time.sleep"), \
                 mock.patch("tiktok_poster.time.sleep"):
                with contextlib.redirect_stdout(buf):
                    pub_id = tiktok_poster.upload_video(tt, str(vid_path), session=mock_sess)

            self.assertEqual(pub_id, "v_inbox_999")
            self.assertIn("publish_id=v_inbox_999", buf.getvalue())
            saved_tt = json.loads(tt_path.read_text(encoding="utf-8"))
            saved_hub = json.loads(hub_path.read_text(encoding="utf-8"))
            self.assertEqual(saved_tt["access_token"], "new_tok")
            self.assertEqual(saved_hub["tiktok"]["access_token"], "new_tok")


class TestReleaseQueueAndManager(unittest.TestCase):
    def test_queue_contains_13_ordered_items_and_captions(self):
        queue = release_manager.load_queue()
        items = queue["items"]
        self.assertEqual(len(items), 13)
        expected_ids = [
            "track_10",
            "twilight_carousel",
            "track_05",
            "track_07",
            "track_01",
            "track_09",
            "track_03",
            "track_04",
            "track_06",
            "track_02",
            "track_08",
            "track_11",
            "track_12",
        ]
        self.assertEqual([it["id"] for it in items], expected_ids)
        required_keys = (
            "meta_caption",
            "hub_caption",
            "tiktok_caption",
            "yt_title",
            "yt_description",
            "hashtags",
            "yt_lookup_slug",
        )
        for it in items:
            for k in required_keys:
                self.assertIn(k, it, f"Missing {k} on {it['id']}")
                self.assertTrue(it[k], f"Empty {k} on {it['id']}")

    def test_youtube_url_resolution_from_temp_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            yt_file = Path(tmp) / "yt_links.json"
            yt_file.write_text(
                json.dumps({
                    "playlist_id": "PL_TEST",
                    "videos": {
                        "10_Meet_Me_After_Nine": "MrGrY8SxODM",
                        "05_Still_Thinking_Bout_Last_Night": "mwmDbn2KxRk",
                    },
                }),
                encoding="utf-8",
            )
            # Match by yt_lookup_slug
            url1 = release_manager.resolve_youtube_url(
                {"id": "track_10", "track_num": 10, "yt_lookup_slug": "10_Meet_Me_After_Nine"},
                yt_links_path=yt_file,
            )
            self.assertEqual(url1, "https://youtu.be/MrGrY8SxODM")

            # Match by track_num when slug differs
            url2 = release_manager.resolve_youtube_url(
                {"id": "track_05", "track_num": 5, "yt_lookup_slug": "nonexistent_slug"},
                yt_links_path=yt_file,
            )
            self.assertEqual(url2, "https://youtu.be/mwmDbn2KxRk")

            # Fallback when missing
            url3 = release_manager.resolve_youtube_url(
                {"id": "track_99", "track_num": 99, "yt_lookup_slug": "99_Unknown"},
                yt_links_path=yt_file,
            )
            self.assertEqual(url3, "https://youtube.com/@authendom")

            # Fallback when file does not exist
            url4 = release_manager.resolve_youtube_url(
                {"id": "track_10", "track_num": 10, "yt_lookup_slug": "10_Meet_Me_After_Nine"},
                yt_links_path=Path(tmp) / "missing.json",
            )
            self.assertEqual(url4, "https://youtube.com/@authendom")

    def test_status_and_next_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            media_dir = tmp_path / "media"
            media_dir.mkdir()
            (media_dir / "10_Meet_Me_After_Nine_MIDNIGHT_RACING_CAR_30fps_9x16.mp4").write_bytes(b"mp4")
            state_file = tmp_path / "release_state.json"
            yt_file = tmp_path / "yt_links.json"
            yt_file.write_text(json.dumps({"videos": {"10_Meet_Me_After_Nine": "ABC123XYZ"}}), encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = release_manager.main([
                    "--status",
                    "--media-dir", str(media_dir),
                    "--state-file", str(state_file),
                    "--yt-links", str(yt_file),
                ])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("track_10", out)
            self.assertIn("twilight_carousel", out)
            self.assertIn("Midnight Racing Car", out)
            self.assertIn("OK", out)
            self.assertIn("PENDING", out)
            self.assertFalse(state_file.exists())

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = release_manager.main([
                    "--next",
                    "--dry-run",
                    "--media-dir", str(media_dir),
                    "--state-file", str(state_file),
                    "--yt-links", str(yt_file),
                ])
            self.assertEqual(rc2, 0)
            out2 = buf2.getvalue()
            self.assertIn("fb_poster.py", out2)
            self.assertIn("--ig-reel", out2)
            self.assertIn("studio_social_hub.py", out2)
            self.assertIn("tiktok_poster.py", out2)
            self.assertIn("https://youtu.be/ABC123XYZ", out2)
            self.assertIn("MANUAL COPY-PASTE BOX", out2)
            self.assertFalse(state_file.exists())

    def test_partial_platform_retry_skips_already_done_platforms(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            media_dir = tmp_path / "media"
            media_dir.mkdir()
            (media_dir / "10_Meet_Me_After_Nine_MIDNIGHT_RACING_CAR_30fps_9x16.mp4").write_bytes(b"mp4")
            state_file = tmp_path / "release_state.json"
            yt_file = tmp_path / "yt_links.json"
            yt_file.write_text(json.dumps({"videos": {"10_Meet_Me_After_Nine": "VID10"}}), encoding="utf-8")

            # Pre-mark fb and tg as DONE via --mark-done
            with contextlib.redirect_stdout(io.StringIO()):
                release_manager.main([
                    "--mark-done", "track_10",
                    "--platforms", "fb,tg",
                    "--state-file", str(state_file),
                ])

            executed_cmds = []

            def fake_run(cmd):
                executed_cmds.append(cmd)
                joined = " ".join(cmd)
                if "fb_poster.py" in joined:
                    return 0, "[OK] Instagram Reel published | IG Media ID: ig_777\n", ""
                if "studio_social_hub.py" in joined:
                    return 0, "[BLUESKY ] LIVE -> https://bsky.app/profile/authendom/post/abc\n", ""
                if "tiktok_poster.py" in joined:
                    return 0, "[TIKTOK] OK -> SEND_TO_USER_INBOX | publish_id=tt_888\n", ""
                return 0, "", ""

            buf = io.StringIO()
            with mock.patch.object(release_manager, "run_subprocess", side_effect=fake_run):
                with contextlib.redirect_stdout(buf):
                    rc = release_manager.main([
                        "--id", "track_10",
                        "--media-dir", str(media_dir),
                        "--state-file", str(state_file),
                        "--yt-links", str(yt_file),
                    ])

            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("[SKIP] track_10 -> fb already DONE", out)
            self.assertIn("[SKIP] track_10 -> tg already DONE", out)
            # Verify fb_poster called with --ig-only (NOT --ig-reel), hub called with bsky only, tiktok called
            self.assertEqual(len(executed_cmds), 3)
            self.assertIn("--ig-only", executed_cmds[0])
            self.assertNotIn("--ig-reel", executed_cmds[0])
            self.assertEqual(executed_cmds[1][executed_cmds[1].index("--platforms") + 1], "bsky")
            self.assertIn("tiktok_poster.py", executed_cmds[2][1])

            # Verify state persisted with IDs
            state = json.loads(state_file.read_text(encoding="utf-8"))
            plats = state["items"]["track_10"]["platforms"]
            for p in ("fb", "ig", "tg", "bsky", "tt"):
                self.assertEqual(plats[p]["status"], "DONE")
            self.assertEqual(plats["ig"]["post_id"], "ig_777")
            self.assertEqual(plats["tt"]["post_id"], "tt_888")

            # Verify --next now advances to twilight_carousel
            next_item = release_manager.pick_next_item(release_manager.load_queue()["items"], state)
            self.assertEqual(next_item["id"], "twilight_carousel")


class TestPostCarousel(unittest.TestCase):
    def _create_temp_slides(self, directory):
        colors = [(20, 24, 48), (64, 38, 72), (18, 18, 28), (90, 58, 32)]
        paths = []
        for name, rgb in zip(post_carousel.DEFAULT_SLIDE_NAMES, colors):
            p = directory / name
            img = Image.new("RGB", (1024, 1280), color=rgb)
            img.save(p, format="JPEG", quality=90)
            paths.append(p)
        return paths

    def test_carousel_dry_run_with_1024x1280_jpeg_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            slide_dir = Path(tmp) / "twilight"
            slide_dir.mkdir()
            self._create_temp_slides(slide_dir)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = post_carousel.main([
                    "--dir", str(slide_dir),
                    "--platforms", "fb,tg,bsky,ig",
                    "--url", "https://youtu.be/6XuCxmZEFJQ",
                    "--dry-run",
                ])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("CAROUSEL DRY RUN", out)
            self.assertIn("1024x1280", out)
            for name in post_carousel.DEFAULT_SLIDE_NAMES:
                self.assertIn(name, out)
            self.assertIn("sendMediaGroup", out)
            self.assertIn("app.bsky.embed.images", out)
            self.assertIn("attached_media", out)
            self.assertIn("non-fatal", out)

    def test_carousel_ig_notice_is_non_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            slide_dir = Path(tmp) / "twilight"
            slide_dir.mkdir()
            slides = self._create_temp_slides(slide_dir)
            infos = post_carousel.validate_slides(slides)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                res = post_carousel.publish_ig_carousel(infos, "Caption", public_base_url=None)
            self.assertIsNone(res)
            self.assertIn("[INSTAGRAM] NOTICE:", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
