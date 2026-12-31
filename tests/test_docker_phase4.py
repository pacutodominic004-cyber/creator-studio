import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestDockerPhase4(unittest.TestCase):
    def test_dockerfile_gpu_has_sre_basics(self):
        df = (ROOT / "docker" / "Dockerfile.gpu").read_text(encoding="utf-8")
        self.assertIn("FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04", df)
        self.assertIn("PYTHONUNBUFFERED=1", df)
        self.assertIn("--no-cache-dir", df)
        self.assertIn("rclone", df)
        self.assertIn("ffmpeg", df)

    def test_build_workflow_is_sha_pinned(self):
        wf = (ROOT / ".github" / "workflows" / "build_gpu_image.yml").read_text(encoding="utf-8")
        uses_lines = [l.strip() for l in wf.splitlines() if l.strip().startswith("uses:")]
        self.assertGreaterEqual(len(uses_lines), 4)
        for line in uses_lines:
            self.assertRegex(line, r"@[0-9a-f]{40}\b", f"Unpinned action: {line}")


if __name__ == "__main__":
    unittest.main()
