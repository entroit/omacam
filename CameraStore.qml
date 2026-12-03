import QtQuick
import Quickshell
import Quickshell.Io

// Camera list persisted to ~/.config/omacam/cameras.json (mode 600, since it
// holds camera passwords). Every bar instance (one per monitor) owns a store;
// they stay in sync through the file watcher.
Item {
  id: root
  visible: false

  readonly property string configDir: (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/omacam"
  readonly property string path: configDir + "/cameras.json"

  property var cameras: []
  property bool loaded: false
  readonly property var enabledCameras: cameras.filter(function(c) { return c.enabled !== false })

  function find(id) {
    for (var i = 0; i < cameras.length; i++) if (cameras[i].id === id) return cameras[i]
    return null
  }

  function indexOf(id) {
    for (var i = 0; i < cameras.length; i++) if (cameras[i].id === id) return i
    return -1
  }

  // Unique within this store, also for many ids made in the same moment.
  property int _serial: 0
  function newId() {
    var id
    do {
      _serial += 1
      id = "cam-" + Date.now().toString(36) + "-" + Math.floor(Math.random() * 1e6).toString(36) + _serial.toString(36)
    } while (indexOf(id) >= 0)
    return id
  }

  function clean(camera) {
    return {
      id: camera.id || newId(),
      name: String(camera.name || "Camera").trim(),
      brand: String(camera.brand || "hikvision"),
      host: String(camera.host || "").trim(),
      url: String(camera.url || "").trim(),
      user: String(camera.user || ""),
      password: String(camera.password || ""),
      variant: Number(camera.variant) || 0,
      enabled: camera.enabled !== false
    }
  }

  function add(camera) {
    var record = clean(camera)
    cameras = cameras.concat([record])
    save()
    return record.id
  }

  // Several new cameras with one save (an import). Returns their ids.
  function addMany(list) {
    var records = list.map(function(camera) { var r = clean(camera); r.id = newId(); return r })
    if (records.length === 0) return []
    cameras = cameras.concat(records)
    save()
    return records.map(function(r) { return r.id })
  }

  // Only the login of a camera (a share brought a different one).
  function updateLogin(id, user, password) {
    var i = indexOf(id)
    if (i < 0) return
    var next = cameras.slice()
    var record = clean(next[i])
    record.user = String(user || "")
    record.password = String(password || "")
    next[i] = record
    cameras = next
    save()
  }

  function update(id, camera) {
    var i = indexOf(id)
    if (i < 0) return add(camera)
    var next = cameras.slice()
    var merged = clean(camera)
    merged.id = id
    next[i] = merged
    cameras = next
    save()
    return id
  }

  function remove(id) {
    cameras = cameras.filter(function(c) { return c.id !== id })
    save()
  }

  function setEnabled(id, enabled) {
    var i = indexOf(id)
    if (i < 0) return
    var next = cameras.slice()
    var record = clean(next[i])
    record.enabled = enabled
    next[i] = record
    cameras = next
    save()
  }

  function move(fromIndex, toIndex) {
    if (fromIndex === toIndex || fromIndex < 0 || toIndex < 0 || fromIndex >= cameras.length || toIndex >= cameras.length) return
    var next = cameras.slice()
    var item = next.splice(fromIndex, 1)[0]
    next.splice(toIndex, 0, item)
    cameras = next
    save()
  }

  function parse(content) {
    try {
      var data = JSON.parse(String(content || "{}"))
      var list = data instanceof Array ? data : (data.cameras || [])
      root.cameras = list.map(clean)
    } catch (e) {
      console.warn("omacam", "Ignoring unreadable", root.path, e)
    }
    root.loaded = true
  }

  function save() {
    pendingSave = true
    Qt.callLater(flushSave)
  }

  readonly property string helper: decodeURIComponent(Qt.resolvedUrl("camera_store.py").toString().replace(/^file:\/\//, ""))
  property bool pendingSave: false
  property string saveError: ""

  function flushSave() {
    if (!pendingSave || writer.running) return
    pendingSave = false
    writer.running = true
  }

  Process {
    id: writer
    stdinEnabled: true
    command: ["python3", "-I", root.helper, "save", root.configDir]
    onStarted: write(JSON.stringify({ version: 1, cameras: root.cameras }) + "\n")
    onExited: function(exitCode, exitStatus) {
      root.saveError = exitCode === 0 && exitStatus === 0 ? "" : "Camera changes could not be saved to a private file."
      if (root.saveError) console.warn("omacam", root.saveError)
      else if (!root.pendingSave) Qt.callLater(root.refresh)
      Qt.callLater(root.flushSave)
    }
  }

  // Repair permissions on files from older versions and manual edits.
  Process {
    id: lockDown
    command: ["python3", "-I", root.helper, "secure", root.configDir]
    onExited: function(exitCode, exitStatus) {
      if (exitCode !== 0 || exitStatus !== 0) console.warn("omacam", "Could not secure the existing camera file.")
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
      lockDown.running = true
      if (!writer.running && !root.pendingSave && !root.saveError) root.parse(text())
    }
    onLoadFailed: {
      root.missing = true
      if (!writer.running && !root.pendingSave && !root.saveError) root.cameras = []
      root.loaded = true
    }
  }

  // A file that doesn't exist yet can't be watched; look again now and then
  // so a cameras.json created by hand (or by another monitor's bar) shows up.
  property bool missing: false
  function refresh() { file.reload() }
  Timer {
    interval: 5000
    repeat: true
    running: root.missing
    onTriggered: file.reload()
  }
}
