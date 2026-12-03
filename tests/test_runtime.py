"""Headless Quickshell checks for behavior the helper tests cannot observe."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest


QS = shutil.which("qs")
ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(QS, "requires Quickshell")
class QuickshellRuntime(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.config = self.scratch / "config"
        self.config.mkdir()

    def run_shell(self, qml):
        shell = self.scratch / "shell.qml"
        shell.write_text(
            'import QtQuick\nimport QtMultimedia\nimport Quickshell\n'
            f'import "{ROOT.as_uri()}" as Cam\n' + qml
        )
        test = subprocess.run(
            [QS, "--no-color", "-p", shell],
            env={**os.environ, "XDG_CONFIG_HOME": str(self.config), "QT_QPA_PLATFORM": "offscreen"},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15,
        )
        self.assertEqual(test.returncode, 0, test.stdout)
        return test.stdout

    def test_two_camera_stores_preserve_both_adds(self):
        output = self.run_shell("""
ShellRoot {
  Cam.CameraStore { id: left }
  Cam.CameraStore { id: right }
  Timer {
    running: true
    repeat: true
    interval: 50
    onTriggered: {
      if (!left.loaded || !right.loaded) return
      stop()
      left.add({name: "Left"})
      right.add({name: "Right"})
      result.start()
    }
  }
  Timer {
    id: result
    repeat: true
    interval: 100
    onTriggered: {
      if (left.saving || right.saving) return
      console.log("camera saves finished")
      Qt.quit()
    }
  }
}
""")
        self.assertIn("camera saves finished", output)
        saved = json.loads((self.config / "omacam/cameras.json").read_bytes())
        self.assertCountEqual([c["name"] for c in saved["cameras"]], ["Left", "Right"])

    @unittest.skipIf(os.getuid() == 0, "test requires effective directory permissions")
    def test_settings_reports_disk_failure(self):
        folder = self.config / "omacam"
        folder.mkdir()
        file = folder / "config.json"
        original = b'{"connection":{"alwaysConnected":false}}\n'
        file.write_bytes(original)
        (folder / ".settings.lock").touch(mode=0o600)
        folder.chmod(0o500)
        try:
            output = self.run_shell("""
ShellRoot {
  Cam.Settings {
    id: settings
    onReplaced: function(ok) {
      console.log("settings persisted:", ok)
      Qt.quit()
    }
  }
  Timer { interval: 250; running: true; onTriggered: settings.replaceWithBackup({connection:{alwaysConnected:true}}) }
}
""")
        finally:
            folder.chmod(0o700)
        self.assertIn("settings persisted: false", output)
        self.assertEqual(file.read_bytes(), original)

    def test_connection_probe_uses_the_relay_authentication_policy(self):
        requests = []

        class Camera(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.headers.get("Authorization"))
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="fixture"')
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Camera) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                url = f"http://fixture:dummy@127.0.0.1:{server.server_port}/video"
                output = self.run_shell("""
ShellRoot {
  Cam.RtspRelay { id: relay }
  Cam.Probe {
    id: probe
    relay: relay
    onFinished: function(result) { console.log("probe result:", result.kind); Qt.quit() }
  }
  Timer { interval: 100; running: true; onTriggered: probe.probe(CAMERA_URL) }
}
""".replace("CAMERA_URL", json.dumps(url)))
            finally:
                server.shutdown()
                worker.join()
        self.assertIn("probe result: auth", output)
        self.assertEqual(requests, [None])

    def test_reattached_camera_leaves_connecting_after_failure(self):
        with socket.socket() as offline:
            offline.bind(("127.0.0.1", 0))
            url = f"rtsp://127.0.0.1:{offline.getsockname()[1]}/camera"
            output = self.run_shell("""
ShellRoot {
  Cam.StreamPool { id: pool; lingerMs: 20000 }
  Item {
    id: view
    property bool showing: true
    property var record: ({id: "fixture", brand: "custom", url: CAMERA_URL})
    property var stream: null
    function videoFor(role) { return sink }
    function goPersonal() {}
    VideoOutput { id: sink }
    Timer {
      running: true
      interval: 100
      onTriggered: {
        view.stream = pool.attach("fixture|main", view, "primary", view.record)
        view.stream.status = "live"
        pool.detach("fixture|main", view, "primary")
        view.stream.dropped()
        reopen.start()
      }
    }
    Timer {
      id: reopen
      interval: 1400
      onTriggered: pool.attach("fixture|main", view, "primary", view.record)
    }
    Timer {
      running: true
      repeat: true
      interval: 100
      onTriggered: {
        if (!view.stream || !view.stream.held || view.stream.status !== "offline") return
        console.log("reattached camera is retrying")
        Qt.quit()
      }
    }
  }
}
""".replace("CAMERA_URL", json.dumps(url)))
        self.assertIn("reattached camera is retrying", output)
