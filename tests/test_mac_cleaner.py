import tempfile
import unittest
from pathlib import Path

from mac_cleaner.cleaner import clean_paths
from mac_cleaner.scanner import (
    format_bytes,
    is_protected_path,
    scan_directory_and_large_files,
    scan_service_categories,
)


class MacCleanerTests(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(format_bytes(500), "500 B")
        self.assertEqual(format_bytes(2048), "2.00 KB")
        self.assertEqual(format_bytes(5 * 1024 * 1024), "5.00 MB")

    def test_protected_paths_blocked(self):
        self.assertTrue(is_protected_path(Path("/")))
        self.assertTrue(is_protected_path(Path("/System")))
        self.assertTrue(is_protected_path(Path.home()))
        self.assertTrue(is_protected_path(Path.home() / "Library"))

    def test_scan_directory_and_large_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "movies"
            sub.mkdir()
            big = sub / "big.mov"
            big.write_bytes(b"x" * (2 * 1024 * 1024))  # 2 MB
            small = root / "small.txt"
            small.write_bytes(b"hello")

            res = scan_directory_and_large_files(root, min_file_mb=1.0)
            self.assertEqual(len(res["large_files"]), 1)
            self.assertEqual(res["large_files"][0]["name"], "big.mov")
            self.assertEqual(res["large_files"][0]["file_type"], "video")
            self.assertGreaterEqual(res["total_bytes"], 2 * 1024 * 1024)

    def test_scan_service_categories_and_clean_permanent(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            cache_dir = fake_home / "Library/Caches/TestApp"
            cache_dir.mkdir(parents=True)
            cache_file = cache_dir / "cache.bin"
            cache_file.write_bytes(b"0" * (6 * 1024 * 1024))  # 6 MB

            cats = scan_service_categories(home=fake_home)
            user_caches = next(c for c in cats if c.id == "user_caches")
            self.assertGreaterEqual(user_caches.total_bytes, 6 * 1024 * 1024)
            self.assertEqual(user_caches.items[0].name, "TestApp")

            # Clean permanently inside fake_home
            out = clean_paths([str(cache_dir)], permanent=True, allowed_root=fake_home)
            self.assertGreaterEqual(out["total_freed_bytes"], 6 * 1024 * 1024)
            self.assertFalse(cache_dir.exists())

            # Attempt to clean protected fake_home root should be skipped
            blocked = clean_paths([str(fake_home)], permanent=True, allowed_root=fake_home)
            self.assertEqual(blocked["results"][0]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
