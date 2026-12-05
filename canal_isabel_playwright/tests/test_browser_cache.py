import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from browser_cache import CACHE_DIRS, DISK_CACHE_ARG, clean_closed_profile, close_and_clean


class BrowserCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.profile = self.root / "browser_profile"
        self.profile.mkdir()
        self.log = logging.getLogger("test_browser_cache")

    def make(self, relative):
        path = self.profile / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test", encoding="utf-8")
        return path

    def test_only_known_caches_removed(self):
        for relative in CACHE_DIRS:
            self.make(relative + "/entry")
        preserved = [self.make(name) for name in (
            "Default/Network/Cookies", "Default/Preferences",
            "Default/Local Storage/data", "Default/Session Storage/data",
            "Default/IndexedDB/data", "Default/Service Worker/CacheStorage/data",
            "Default/Storage/data", "Local State", "Default/UnknownCache/data",
        )]
        session = self.root / "canal_session.json"
        session.write_text("session")
        self.assertEqual(clean_closed_profile(self.profile, self.log), len(CACHE_DIRS))
        self.assertTrue(all(path.read_text() == "test" for path in preserved))
        self.assertEqual(session.read_text(), "session")
        self.assertEqual(clean_closed_profile(self.profile, self.log), 0)

    def test_locked_profile_not_touched(self):
        entry = self.make("Default/Cache/entry")
        (self.profile / "SingletonLock").symlink_to("nonexistent")
        self.assertEqual(clean_closed_profile(self.profile, self.log), 0)
        self.assertTrue(entry.exists())

    def test_symlink_not_followed(self):
        external = self.root / "external"
        external.mkdir()
        entry = external / "keep"
        entry.write_text("keep")
        (self.profile / "Default").mkdir()
        (self.profile / "Default/Cache").symlink_to(external, target_is_directory=True)
        self.assertEqual(clean_closed_profile(self.profile, self.log), 0)
        self.assertEqual(entry.read_text(), "keep")

    def test_symlink_parent_not_followed(self):
        external = self.root / "external"
        external.mkdir()
        (external / "Cache").mkdir()
        entry = external / "Cache/keep"
        entry.write_text("keep")
        (self.profile / "Default").symlink_to(external, target_is_directory=True)
        self.assertEqual(clean_closed_profile(self.profile, self.log), 0)
        self.assertTrue(entry.exists())

    def test_failed_close_does_not_clean(self):
        entry = self.make("Default/Cache/entry")
        context = Mock()
        context.close.side_effect = RuntimeError("close failed")
        self.assertFalse(close_and_clean(context, self.profile, self.log))
        self.assertTrue(entry.exists())

    def test_successful_close_cleans(self):
        entry = self.make("Default/Cache/entry")
        context = Mock()
        context.close.side_effect = lambda: self.assertTrue(entry.exists())
        self.assertTrue(close_and_clean(context, self.profile, self.log))
        context.close.assert_called_once()
        self.assertFalse(entry.exists())

    def test_cache_size(self):
        self.assertEqual(DISK_CACHE_ARG, "--disk-cache-size=20971520")


if __name__ == "__main__":
    unittest.main()
