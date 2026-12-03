from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[1] / "camera_store.py"
RECORD = b'{"version":1,"cameras":[{"user":"fixture","password":"example"}]}\n'


class CameraStore(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name) / "omacam"
        self.file = self.directory / "cameras.json"

    def run_helper(self, action, content=b"", umask=0):
        return subprocess.run(
            [sys.executable, "-I", HELPER, action, self.directory],
            input=content, capture_output=True, umask=umask, timeout=5,
        )

    def test_save_uses_private_modes_with_a_permissive_umask(self):
        result = self.run_helper("save", RECORD)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(self.file.read_bytes(), RECORD)

    def test_save_refuses_a_directory_symlink(self):
        other = self.directory.with_name("other")
        other.mkdir()
        self.directory.symlink_to(other, target_is_directory=True)
        self.assertNotEqual(self.run_helper("save", RECORD).returncode, 0)
        self.assertFalse((other / self.file.name).exists())

    def test_secure_repairs_permissions_on_a_legacy_file(self):
        self.directory.mkdir()
        self.file.write_bytes(RECORD)
        self.directory.chmod(0o755)
        self.file.chmod(0o644)
        self.assertEqual(self.run_helper("secure").returncode, 0)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(self.file.read_bytes(), RECORD)

    def test_incomplete_save_keeps_the_previous_file(self):
        self.assertEqual(self.run_helper("save", RECORD).returncode, 0)
        self.assertNotEqual(self.run_helper("save", b'{"version":').returncode, 0)
        self.assertEqual(self.file.read_bytes(), RECORD)
