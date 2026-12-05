import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from canal_paths import DIRECTORY_NAME, FILENAMES, migrate_shared_files


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / DIRECTORY_NAME

    def test_new_install(self):
        self.assertEqual(migrate_shared_files(self.root), 0)
        self.assertTrue(self.target.is_dir())

    def test_all_files_preserved_and_no_duplicates(self):
        for name in FILENAMES:
            (self.root / name).write_bytes(name.encode())
        self.assertEqual(migrate_shared_files(self.root), len(FILENAMES))
        for name in FILENAMES:
            self.assertFalse((self.root / name).exists())
            self.assertEqual((self.target / name).read_bytes(), name.encode())
        self.assertEqual(migrate_shared_files(self.root), 0)

    def test_conflict_does_not_move_any_file(self):
        self.target.mkdir()
        (self.root / FILENAMES[0]).write_text("first")
        (self.root / FILENAMES[-1]).write_text("old")
        (self.target / FILENAMES[-1]).write_text("new")
        with self.assertRaises(RuntimeError):
            migrate_shared_files(self.root)
        self.assertTrue((self.root / FILENAMES[0]).exists())
        self.assertEqual((self.root / FILENAMES[-1]).read_text(), "old")
        self.assertEqual((self.target / FILENAMES[-1]).read_text(), "new")

    def test_resume_identical_copy(self):
        self.target.mkdir()
        name = FILENAMES[0]
        (self.root / name).write_text("same")
        (self.target / name).write_text("same")
        self.assertEqual(migrate_shared_files(self.root), 1)
        self.assertFalse((self.root / name).exists())
        self.assertEqual((self.target / name).read_text(), "same")

    def test_link_failure_keeps_original(self):
        name = FILENAMES[0]
        (self.root / name).write_text("old")
        with patch("canal_paths.os.link", side_effect=OSError("failed")):
            with self.assertRaises(OSError):
                migrate_shared_files(self.root)
        self.assertEqual((self.root / name).read_text(), "old")

    def test_symlink_rejected(self):
        name = FILENAMES[0]
        (self.root / name).symlink_to(self.root / "missing")
        with self.assertRaises(RuntimeError):
            migrate_shared_files(self.root)

    def test_destination_symlink_rejected(self):
        self.target.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(RuntimeError):
            migrate_shared_files(self.root)

    def test_unrelated_files_untouched(self):
        (self.root / "other.json").write_text("other")
        migrate_shared_files(self.root)
        self.assertEqual((self.root / "other.json").read_text(), "other")


if __name__ == "__main__":
    unittest.main()
