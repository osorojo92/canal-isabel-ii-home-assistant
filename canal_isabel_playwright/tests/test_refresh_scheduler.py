import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from refresh_scheduler import consume_request, plan_wait, wait_for_next


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "solicitar_actualizacion"

    def test_retry_only_once(self):
        self.assertEqual(plan_wait(43200, 20, False), (300, "retry"))
        self.assertEqual(plan_wait(43200, 60, False), (300, "retry"))
        self.assertEqual(plan_wait(43200, 20, True), (43200, "scheduled"))

    def test_no_retry_for_auth_or_invalid_data(self):
        for code in (0, 30, 31, 40, 62, 70, 76, 80, 82, 83, 99):
            with self.subTest(code=code):
                self.assertEqual(plan_wait(43200, code, False), (43200, "scheduled"))

    def test_manual_request_consumed_once(self):
        self.path.touch()
        now = self.path.stat().st_mtime + 1
        self.assertTrue(consume_request(self.path, now))
        self.assertFalse(consume_request(self.path, now))

    def test_old_request_discarded(self):
        self.path.touch()
        self.assertFalse(consume_request(self.path, self.path.stat().st_mtime + 901))
        self.assertFalse(self.path.exists())

    def test_nonempty_request_rejected(self):
        self.path.write_text("not a command")
        self.assertFalse(consume_request(self.path, self.path.stat().st_mtime + 1))
        self.assertFalse(self.path.exists())

    def test_symlink_not_followed(self):
        other = self.path.parent / "other"
        other.write_text("keep")
        self.path.symlink_to(other)
        self.assertFalse(consume_request(self.path, time.time()))
        self.assertEqual(other.read_text(), "keep")
        self.assertTrue(self.path.is_symlink())

    def test_manual_after_cooldown(self):
        self.path.touch()
        now = self.path.stat().st_mtime + 1
        with patch("refresh_scheduler.time.monotonic", side_effect=[0, 0, 299, 300]), \
             patch("refresh_scheduler.time.time", return_value=now), \
             patch("refresh_scheduler.time.sleep") as sleep:
            self.assertEqual(wait_for_next(43200, 0, False, self.path), "manual")
        self.assertEqual(sleep.call_count, 2)

    def test_auth_blocks_manual(self):
        self.path.touch()
        now = self.path.stat().st_mtime + 1
        with patch("refresh_scheduler.time.monotonic", side_effect=[0, 0, 300, 43200]), \
             patch("refresh_scheduler.time.time", return_value=now), \
             patch("refresh_scheduler.time.sleep"):
            self.assertEqual(wait_for_next(43200, 30, False, self.path), "scheduled")
        self.assertFalse(self.path.exists())

    def test_retry_satisfies_pending_request(self):
        self.path.touch()
        now = self.path.stat().st_mtime + 1
        with patch("refresh_scheduler.time.monotonic", side_effect=[0, 0, 300]), \
             patch("refresh_scheduler.time.time", return_value=now), \
             patch("refresh_scheduler.time.sleep"):
            self.assertEqual(wait_for_next(43200, 20, False, self.path), "retry")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
