import QtQuick
import Quickshell.Io

// Wait for an audio packet. A camera can declare a track with its mic off.
Item {
  id: root
  visible: false

  property var next: null
  property var current: null
  property bool busy: false
  signal finished(string stream, var hasSound)

  function inspect(stream, source) {
    next = { stream: stream, source: source }
    Qt.callLater(start)
  }

  function start() {
    if (!next || busy) return
    current = next
    next = null
    var network = /^rtsp:\/\//i.test(current.source) ? ["-rtsp_transport", "tcp", "-timeout", "5000000"] : ["-rw_timeout", "5000000"]
    proc.command = ["bash", "-c",
      'IFS= read -r url; exec timeout -k 2 7 stdbuf -oL ffprobe "$@" -/i /dev/stdin < <(printf %s "$url")',
      "omacam-probe", "-v", "error"
    ].concat(network, [
      "-probesize", "65536", "-analyzeduration", "1500000",
      "-show_entries", "packet=codec_type",
      "-read_intervals", "%+3", "-of", "csv=p=0"
    ])
    busy = true
    proc.running = true
  }

  function cancel() {
    next = null
    current = null
    if (busy) proc.running = false
  }

  Process {
    id: proc
    stdinEnabled: true
    onStarted: if (root.current) write(root.current.source + "\n")
    stdout: SplitParser {
      onRead: function(line) {
        if (!root.current || !/^audio(?:,|$)/.test(line.trim())) return
        var stream = root.current.stream
        root.current = null
        proc.running = false
        root.finished(stream, true)
      }
    }
    onExited: function(exitCode, exitStatus) {
      var request = root.current
      root.current = null
      root.busy = false
      if (request) root.finished(request.stream, exitCode === 0 && exitStatus === 0 ? false : null)
      Qt.callLater(root.start)
    }
  }
}
