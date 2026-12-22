import QtQuick
import Quickshell.Io

// Asks ffprobe about a stream: used by "Test connection" and to tell a wrong
// password apart from an unreachable camera when playback fails (Qt only
// reports a generic "could not open" error).
//
// result: { ok, kind: "ok" | "auth" | "path" | "offline" | "error",
//           width, height, fps, codec, message }
Item {
  id: root
  visible: false

  required property var relay
  property var result: null
  property string key: ""
  property string requestedUrl: ""
  property string input: ""
  property bool busy: false
  property bool active: false

  signal finished(var result)

  function probe(url) {
    cancel()
    result = null
    if (!url) {
      finish({ ok: false, kind: "error", message: "No stream address" })
      return
    }
    requestedUrl = url
    Qt.callLater(start)
  }

  function start() {
    if (busy || !requestedUrl) return
    if (!relay.ready && !relay.broken) return
    if (!key) key = relay.probeKey()
    var source = relay.address(key, requestedUrl)
    requestedUrl = ""
    if (!source) {
      finish({ ok: false, kind: "error", message: "Could not open the stream through the relay" })
      return
    }
    input = source + "\n"
    var network = /^rtsp:\/\//i.test(source) ? ["-rtsp_transport", "tcp", "-timeout", "5000000"] : ["-rw_timeout", "5000000"]
    proc.command = [
      "bash", "-c", 'IFS= read -r url; exec timeout -k 2 9 ffprobe "$@" -/i /dev/stdin < <(printf %s "$url")', "omacam-probe",
      "-v", "error"
    ].concat(network, [
      "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height,avg_frame_rate", "-of", "json"
    ])
    busy = true
    active = true
    proc.running = true
  }

  function cancel() {
    requestedUrl = ""
    input = ""
    active = false
    if (key && relay) relay.forget(key)
    if (busy) proc.running = false
  }

  Connections {
    target: root.relay
    function onPortChanged() { Qt.callLater(root.start) }
    function onBrokenChanged() { Qt.callLater(root.start) }
  }
  Component.onDestruction: cancel()

  function classify(exitCode, stdout, stderr) {
    // Addresses in the text have digits of their own (port, token, pointers).
    var err = String(stderr || "").replace(/\b[a-z]+:\/\/\S+/gi, "").replace(/\b0x[0-9a-f]+/gi, "")
    if (exitCode === 0) {
      try {
        var data = JSON.parse(stdout)
        var s = data.streams && data.streams[0]
        if (s) {
          var fps = 0
          var parts = String(s.avg_frame_rate || "0/1").split("/")
          if (Number(parts[1]) > 0) fps = Math.round(Number(parts[0]) / Number(parts[1]))
          return { ok: true, kind: "ok", width: s.width || 0, height: s.height || 0, fps: fps, codec: String(s.codec_name || "").toUpperCase(), message: "" }
        }
      } catch (e) {}
      return { ok: false, kind: "error", message: "Connected, but no video stream found" }
    }
    if (/401|unauthori[sz]ed|authori[sz]ation failed/i.test(err)) return { ok: false, kind: "auth", message: "Wrong username or password" }
    if (/502.*TLS/i.test(err)) return { ok: false, kind: "error", message: "Camera TLS connection failed. Check its certificate." }
    if (exitCode === 124 || /504|timed out|refused|no route|unreachable|network is down|name or service/i.test(err)) return { ok: false, kind: "offline", message: "No response from the camera" }
    if (/404|not found|method describe failed/i.test(err)) return { ok: false, kind: "path", message: "Camera answered, but the stream address is wrong" }
    return { ok: false, kind: "error", message: "The camera didn't send video at this address" }
  }

  function finish(r) {
    result = r
    finished(r)
  }

  Process {
    id: proc
    stdinEnabled: true
    onStarted: { write(root.input); root.input = "" }
    stdout: StdioCollector { id: out; waitForEnd: true }
    stderr: StdioCollector { id: err; waitForEnd: true }
    onExited: function(exitCode) {
      var done = root.active
      root.active = false
      root.busy = false
      if (done) {
        root.relay.forget(root.key)
        root.finish(root.classify(exitCode, out.text, err.text))
      }
      Qt.callLater(root.start)
    }
  }
}
