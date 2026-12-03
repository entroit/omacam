from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[1] / "camera_store.py"
RECORD = b'{"version":1,"cameras":[{"user":"fixture","password":"example"}]}\n'
CAMERA = {"id": "first", "user": "fixture", "password": "example"}


def edits(*operations):
    return (json.dumps(operations) + "\n").encode()


def add(record):
    return {"op": "add", "id": record["id"], "record": record}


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
        result = self.run_helper("edit", edits(add(CAMERA)))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.file.read_bytes()), {"version": 1, "cameras": [CAMERA]})

    def test_save_refuses_a_directory_symlink(self):
        other = self.directory.with_name("other")
        other.mkdir()
        self.directory.symlink_to(other, target_is_directory=True)
        self.assertNotEqual(self.run_helper("edit", edits(add(CAMERA))).returncode, 0)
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
        self.assertEqual(self.run_helper("edit", edits(add(CAMERA))).returncode, 0)
        before = self.file.read_bytes()
        self.assertNotEqual(self.run_helper("edit", b'[{"op":').returncode, 0)
        self.assertEqual(self.file.read_bytes(), before)

    def test_concurrent_adds_both_survive(self):
        requests = [edits(add(CAMERA)), edits(add({"id": "second"}))]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda request: self.run_helper("edit", request), requests))
        self.assertEqual([result.returncode for result in results], [0, 0])
        self.assertCountEqual([c["id"] for c in json.loads(self.file.read_bytes())["cameras"]], ["first", "second"])

    def test_invalid_store_is_preserved(self):
        self.directory.mkdir(mode=0o700)
        for damaged in (b'{"cameras":[', b'{"unrecognized":[]}'):
            with self.subTest(damaged=damaged):
                self.file.write_bytes(damaged)
                self.assertNotEqual(self.run_helper("edit", edits(add(CAMERA))).returncode, 0)
                self.assertEqual(self.file.read_bytes(), damaged)

    def test_login_update_replaces_legacy_inline_login(self):
        self.directory.mkdir(mode=0o700)
        legacy = {"id": 12.0, "brand": "custom", "url": "rtsp://old:dummy@camera.example/live"}
        self.file.write_text(json.dumps([legacy]))
        update = {"op": "update", "id": "12", "fields": {"user": "new", "password": "dummy"}}
        self.assertEqual(self.run_helper("edit", edits(update)).returncode, 0)
        self.assertEqual(json.loads(self.file.read_bytes())["cameras"], [{
            "id": "12", "brand": "custom", "url": "rtsp://camera.example/live", "user": "new", "password": "dummy"
        }])

    def test_settings_replace_preserves_previous_file(self):
        self.directory.mkdir(mode=0o700)
        config = self.directory / "config.json"
        original = b'{"connection":{"alwaysConnected":false}}\n'
        config.write_bytes(original)
        replacement = {"connection": {"alwaysConnected": True}}
        result = self.run_helper("settings", edits({"op": "replace", "value": replacement}))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(config.read_bytes()), replacement)
        self.assertEqual(config.with_suffix(".json.bak").read_bytes(), original)
