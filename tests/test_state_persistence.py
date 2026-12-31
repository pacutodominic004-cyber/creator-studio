import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import release_manager


class TestAtomicStatePersistence(unittest.TestCase):
    def test_atomic_save_creates_valid_json_and_backup(self):
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "release_state.json"
            release_manager.save_state({"items": {"track_01": {"platforms": {"fb": {"status": "DONE"}}}}}, sp)
            release_manager.save_state({"items": {"track_01": {"platforms": {"fb": {"status": "DONE"}, "ig": {"status": "DONE"}}}}}, sp)
            loaded = release_manager.load_state(sp)
            self.assertEqual(loaded["items"]["track_01"]["platforms"]["ig"]["status"], "DONE")
            bak = Path(td) / "release_state.json.bak"
            self.assertTrue(bak.is_file())
            self.assertNotIn("ig", release_manager._read_state_file(bak)["items"]["track_01"]["platforms"])

    def test_mid_write_crash_preserves_existing_state_and_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "release_state.json"
            release_manager.save_state({"items": {"track_10": {"platforms": {"tg": {"status": "DONE"}}}}}, sp)
            with patch("release_manager.os.fsync", side_effect=OSError("Simulated power loss")):
                with self.assertRaises(OSError):
                    release_manager.save_state({"items": {"track_10": {"platforms": {}}}}, sp)
            loaded = release_manager.load_state(sp)
            self.assertEqual(loaded["items"]["track_10"]["platforms"]["tg"]["status"], "DONE")
            leftovers = [p.name for p in Path(td).iterdir() if ".tmp." in p.name]
            self.assertEqual(leftovers, [])

    def test_corrupt_primary_recovers_from_bak(self):
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "release_state.json"
            release_manager.save_state({"items": {"track_05": {"platforms": {"bsky": {"status": "DONE"}}}}}, sp)
            release_manager.save_state({"items": {"track_05": {"platforms": {"bsky": {"status": "DONE"}}}}}, sp)
            sp.write_text("{corrupt truncated json", encoding="utf-8")
            recovered = release_manager.load_state(sp)
            self.assertEqual(recovered["items"]["track_05"]["platforms"]["bsky"]["status"], "DONE")

    def test_record_platform_failure_classifies_permanent_vs_retriable(self):
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "release_state.json"
            st = release_manager.load_state(sp)
            release_manager.record_platform_failure(st, "track_04", "fb", "Token expired", status_code=401, state_path=sp)
            release_manager.record_platform_failure(st, "track_04", "tiktok", "Rate limit", status_code=429, state_path=sp)
            self.assertEqual(release_manager.get_platform_status(st, "track_04", "fb"), "FAILED_PERMANENT")
            self.assertEqual(release_manager.get_platform_status(st, "track_04", "tiktok"), "FAILED_RETRIABLE")


if __name__ == "__main__":
    unittest.main()
