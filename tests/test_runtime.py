"""Headless Quickshell checks for behavior the helper tests cannot observe."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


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

    def stub_commons(self):
        """The few theme values CameraFeed takes from the Omarchy shell."""
        commons = self.scratch / "Commons"
        commons.mkdir()
        (commons / "Color.qml").write_text(
            'pragma Singleton\nimport QtQuick\nQtObject {\n'
            '  property color foreground: "white"\n  property color background: "black"\n  property color urgent: "red"\n}\n')
        (commons / "Style.qml").write_text(
            'pragma Singleton\nimport QtQuick\nQtObject { property QtObject font: QtObject { property string family: "monospace" } }\n')

    def test_switching_cameras_keeps_each_stream_on_its_own_camera(self):
        self.stub_commons()
        output = self.run_shell("""
import qs.Commons
ShellRoot {
  Cam.StreamPool { id: pool }
  Item {
    id: records
    property var a: ({id: "A", brand: "custom", url: "rtsp://127.0.0.1:1/a"})
    property var b: ({id: "B", brand: "custom", url: "rtsp://127.0.0.1:1/b"})
    property var odd: ({id: "B|x", brand: "custom", url: "rtsp://127.0.0.1:1/x"})
    property var hidden: ({id: "C", brand: "custom", url: "rtsp://127.0.0.1:1/c", enabled: false})
    Cam.CameraFeed { pool: pool; camera: records.a; quality: "sub"; shown: false }
    Cam.CameraFeed { pool: pool; camera: records.b; quality: "sub"; shown: false }
    Cam.CameraFeed { pool: pool; camera: records.odd; quality: "sub"; shown: false }
    Cam.CameraFeed { id: enlarged; pool: pool; camera: records.a; quality: "main" }
  }
  function check(step) {
    for (var key in pool.streams) {
      var camera = pool.streams[key].camera
      console.log(step, decodeURIComponent(key.split("|")[0]) === (camera ? camera.id : "") ? "matched" : "CROSSED", key)
    }
    console.log(step, "enlarged shows", enlarged.primary ? enlarged.primary.key : "nothing")
  }
  Timer {
    running: true
    interval: 200
    onTriggered: {
      for (var key of ["A|main", "A|sub", "B|sub"]) pool.streams[key].status = "live"
      enlarged.primaryFresh = true
      console.log("full stream live:", enlarged.primaryLive)
      enlarged.camera = records.b
      check("switch")
      console.log("meanwhile shows", enlarged.fallback ? enlarged.fallback.key : "nothing")
      enlarged.camera = records.hidden
      check("hidden")
      enlarged.camera = records.a
      check("back")
      // An ID that contains the separator and starts like another one.
      enlarged.camera = records.odd
      pool.streams["B%7Cx|main"].status = "live"
      pool.streams["B%7Cx|sub"].status = "live"
      enlarged.primaryFresh = true
      console.log("odd stream live:", enlarged.primaryLive)
      enlarged.camera = records.b
      check("odd")
      Qt.quit()
    }
  }
}
""")
        self.assertIn("full stream live: true", output)
        self.assertIn("switch matched A|sub", output)
        self.assertIn("switch enlarged shows B|main", output)
        self.assertIn("meanwhile shows B|sub", output)
        self.assertIn("hidden enlarged shows nothing", output)
        self.assertIn("back enlarged shows A|main", output)
        self.assertIn("odd stream live: true", output)
        self.assertIn("odd matched B%7Cx|sub", output)
        self.assertNotIn("CROSSED", output)

    def test_edited_camera_drops_the_picture_of_its_old_address(self):
        output = self.run_shell("""
import "ROOT/Shared.js" as Shared
ShellRoot {
  Timer {
    running: true
    interval: 100
    onTriggered: {
      var old = {id: "A", brand: "reolink", host: "192.0.2.1", url: "", variant: 0}
      Shared.keepSnapshotData("A", Shared.snapshotSource(old), "data:old")
      console.log("renamed:", Shared.snapshotUrl(Object.assign({}, old, {name: "New"})))
      console.log("moved: [" + Shared.snapshotUrl(Object.assign({}, old, {host: "192.0.2.2"})) + "]")
      Qt.quit()
    }
  }
}
""".replace("ROOT", ROOT.as_uri()))
        self.assertIn("renamed: data:old", output)
        self.assertIn("moved: []", output)

    def test_snapshot_answers_reach_the_camera_that_was_asked(self):
        # Stands in for the download helper: answers with each job's address, last first.
        helper = self.scratch / "bin/python3"
        helper.parent.mkdir()
        helper.write_text(f"#!{sys.executable}\nimport json\n"
                          "for job in reversed(json.loads(input())): print(job['id'], 'data:' + job['url'].split('/')[2])\n")
        helper.chmod(0o700)
        with mock.patch.dict(os.environ, PATH=f"{helper.parent}:{os.environ['PATH']}"):
            output = self.run_shell("""
import "ROOT/Shared.js" as Shared
ShellRoot {
  id: root
  property var cams: [1, 2].map(function(n) { return {id: "cam " + n, brand: "hikvision", host: "192.0.2." + n, url: "", variant: 0} })
  Cam.SnapshotFetcher { id: fetcher }
  Timer { running: true; interval: 100; onTriggered: fetcher.fetch(root.cams) }
  Timer {
    running: true; repeat: true; interval: 150
    onTriggered: {
      var got = root.cams.map(function(c) { return Shared.snapshotUrl(c) })
      if (got.indexOf("") >= 0) return
      console.log("pictures:", got.join(" "))
      Qt.quit()
    }
  }
}
""".replace("ROOT", ROOT.as_uri()))
        self.assertIn("pictures: data:192.0.2.1 data:192.0.2.2", output)

    def test_probe_ignores_digits_in_addresses(self):
        output = self.run_shell("""
ShellRoot {
  Cam.RtspRelay { id: relay }
  Cam.Probe { id: probe; relay: relay }
  Timer {
    running: true
    interval: 100
    onTriggered: {
      var at = "[rtsp @ 0x7f4010401504] method DESCRIBE failed: "
      var url = "\\nrtsp://127.0.0.1:40123/504401/s401: "
      console.log("missing:", probe.classify(1, "", at + "404 Not Found" + url + "Server returned 404 Not Found").kind)
      console.log("login:", probe.classify(1, "", at + "401 Unauthorized" + url + "Server returned 401 Unauthorized").kind)
      console.log("away:", probe.classify(1, "", at + "504 Camera Unavailable" + url + "Server returned 5XX").kind)
      Qt.quit()
    }
  }
}
""")
        self.assertIn("missing: path", output)
        self.assertIn("login: auth", output)
        self.assertIn("away: offline", output)

    def test_parked_sound_can_be_unmuted(self):
        output = self.run_shell("""
ShellRoot {
  Cam.StreamPool { id: pool }
  Cam.SoundPlayer { id: sound; pool: pool; muted: true; camera: ({id: "A", brand: "custom", url: "rtsp://127.0.0.1:1/a"}) }
  Timer {
    running: true
    interval: 100
    onTriggered: {
      sound.parked = true
      console.log("parked:", sound.soundOf(sound.camera), sound.canMute("A"), sound.canMute("B"))
      sound.muted = false
      console.log("unmuted, parked:", sound.parked)
      Qt.quit()
    }
  }
}
""")
        self.assertIn("parked: unknown true false", output)
        self.assertIn("unmuted, parked: false", output)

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
