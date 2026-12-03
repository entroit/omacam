import QtQuick
import Quickshell
import Quickshell.Io
import "Config.js" as Config

// ~/.config/omacam/config.json: keys, timings, layout and click actions (see
// Config.js for every option). Created with all defaults on first run, and
// read again whenever it changes, so edits apply at once. A file that isn't
// valid JSON is left alone and the last good settings stay in use.
Item {
  id: root
  visible: false

  readonly property string path: (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/omacam/config.json"

  // Settings from before config.json existed, written into it when it's created.
  property var seed: ({})

  // What the file holds, and the full settings (defaults with the file on top).
  property var raw: ({})
  readonly property var values: Config.merge(Config.DEFAULTS, raw)
  property string error: ""
  property bool missing: false

  readonly property var connection: values.connection
  readonly property var sound: values.sound
  readonly property var bar: values.bar
  readonly property var dropdown: values.dropdown
  readonly property var fullscreen: values.fullscreen
  readonly property var wall: values.wall
  readonly property var pinned: values.pinned
  readonly property var keys: values.keys

  function seconds(v, fallback) { var n = Number(v); return isFinite(n) && n >= 0 ? n : fallback }

  readonly property string directory: path.replace(/\/[^\/]*$/, "")
  readonly property string helper: decodeURIComponent(Qt.resolvedUrl("camera_store.py").toString().replace(/^file:\/\//, ""))
  property var pending: []
  property var batch: []
  property string saveError: ""
  signal replaced(bool ok)

  function set(key, value) {
    if (error !== "") return
    enqueue({ op: "set", key: key, value: value })
  }

  function replaceWithBackup(obj) {
    if (error !== "") { replaced(false); return }
    enqueue({ op: "replace", value: Config.sanitize(obj, values) })
  }

  function enqueue(operation) {
    pending = pending.concat([operation])
    Qt.callLater(flush)
  }

  function flush() {
    if (!pending.length || batch.length || writer.running) return
    batch = pending
    pending = []
    writer.running = true
  }

  Process {
    id: writer
    stdinEnabled: true
    command: ["python3", "-I", root.helper, "settings", root.directory]
    onStarted: write(JSON.stringify(root.batch) + "\n")
    onExited: function(code, status) {
      var ok = code === 0 && status === 0
      var count = root.batch.filter(function(change) { return change.op === "replace" }).length
      root.batch = []
      root.saveError = ok ? "" : "Settings could not be saved."
      file.reload()
      for (var i = 0; i < count; i++) root.replaced(ok)
      Qt.callLater(root.flush)
    }
  }

  FileView {
    id: file
    path: root.path
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      root.missing = false
      try {
        var data = JSON.parse(String(text() || "{}"))
        if (!Config.isObject(data)) throw new Error("expected { … } at the top")
        root.raw = data
        root.error = ""
      } catch (e) {
        root.error = String(e.message || e)
        console.warn("omacam", root.path + ":", root.error, "(keeping the last good settings)")
      }
    }
    onLoadFailed: function(failure) {
      if (failure !== FileViewError.FileNotFound) {
        root.error = "Unable to read config.json"
        return
      }
      if (root.missing) return
      root.missing = true
      root.error = ""
      root.raw = Config.merge(Config.DEFAULTS, root.seed)
      root.enqueue({ op: "create", value: root.raw })
    }
  }
}
