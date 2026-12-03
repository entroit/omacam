import QtQuick
import Quickshell.Io
import "Brands.js" as Brands

// Qt logs the address it opens. Give it a loopback URL and send the camera
// address to the relay over stdin, since any part of it can contain a login.
Item {
  id: root
  visible: false

  property int port: 0
  property string token: ""
  readonly property bool ready: port > 0
  // Couldn't start several times in a row (no python3?).
  readonly property bool broken: _fails >= 3

  property var _routes: ({})
  property int _serial: 0
  property int _fails: 0

  function probeKey() {
    _serial += 1
    return "probe-" + _serial
  }

  function forget(key) {
    var route = _routes[key]
    if (!route) return
    delete _routes[key]
    proc.write(JSON.stringify({ id: route.id }) + "\n")
  }

  function address(key, url) {
    var scheme = Brands.playbackScheme(url)
    if (!scheme || !ready) return ""
    var route = _routes[key]
    if (!route || route.url !== url) {
      _serial += 1
      var id = "s" + _serial
      proc.write(JSON.stringify({ id: id, url: url }) + "\n")
      if (route) proc.write(JSON.stringify({ id: route.id }) + "\n")
      route = { id: id, url: url }
      _routes[key] = route
    }
    return scheme + "://127.0.0.1:" + port + "/" + token + "/" + route.id
  }

  Process {
    id: proc
    running: true
    stdinEnabled: true
    command: ["python3", "-I", decodeURIComponent(Qt.resolvedUrl("relay.py").toString().replace(/^file:\/\//, ""))]
    stdout: SplitParser {
      onRead: function(line) {
        var p = String(line).split(" ")
        if (p[0] === "ready" && p.length === 3) { root._fails = 0; root.token = p[2]; root.port = Number(p[1]) }
      }
    }
    onExited: {
      root.port = 0
      root.token = ""
      root._routes = ({})
      root._fails += 1
      restart.restart()
    }
  }

  Timer {
    id: restart
    interval: Math.min(30000, 1000 * Math.pow(2, root._fails))
    onTriggered: proc.running = true
  }
}
