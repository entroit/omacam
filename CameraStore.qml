import QtQuick
import Quickshell
import Quickshell.Io
import "Brands.js" as Brands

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

  function clean(camera, legacyId) {
    var login = camera.brand === "custom" ? Brands.customLogin(camera) : null
    if (login && (login.user === null || login.password === null)) login = null
    return {
      id: String(camera.id || legacyId || newId()),
      name: String(camera.name || "Camera").trim(),
      brand: String(camera.brand || "hikvision"),
      host: String(camera.host || "").trim(),
      url: login ? login.url : String(camera.url || "").trim(),
      user: login ? login.user : String(camera.user || ""),
      password: login ? login.password : String(camera.password || ""),
      variant: Number(camera.variant) || 0,
      enabled: camera.enabled !== false,
      allowInsecureSnapshots: camera.allowInsecureSnapshots === true
    }
  }

  readonly property bool writable: loaded && loadError === ""
  property string loadError: ""
  property var pending: []
  property var batch: []
  readonly property bool saving: pending.length !== 0 || batch.length !== 0
  signal saved(bool ok)

  function add(camera) {
    if (!writable) return ""
    var record = clean(camera)
    cameras = cameras.concat([record])
    enqueue([{ op: "add", id: record.id, record: record }])
    return record.id
  }

  // Several new cameras with one save (an import). Returns their ids.
  function addMany(list) {
    if (!writable) return []
    var records = list.map(function(camera) { var r = clean(camera); r.id = newId(); return r })
    if (records.length === 0) return []
    cameras = cameras.concat(records)
    enqueue(records.map(function(r) { return { op: "add", id: r.id, record: r } }))
    return records.map(function(r) { return r.id })
  }

  // Only the login of a camera (a share brought a different one).
  function updateLogin(id, user, password) {
    var i = indexOf(id)
    if (!writable || i < 0) return false
    var next = cameras.slice()
    var record = clean(next[i])
    record.user = String(user || "")
    record.password = String(password || "")
    next[i] = record
    cameras = next
    enqueue([{ op: "update", id: id, fields: { user: record.user, password: record.password } }])
    return true
  }

  function update(id, camera, original) {
    var i = indexOf(id)
    if (!writable || i < 0) return ""
    var next = cameras.slice()
    var merged = clean(camera)
    merged.id = id
    var before = original ? clean(original) : next[i]
    var fields = {}
    for (var key in merged) {
      if (key !== "id" && merged[key] !== before[key]) fields[key] = merged[key]
    }
    if (Object.keys(fields).length === 0) return id
    next[i] = Object.assign({}, next[i], fields)
    cameras = next
    enqueue([{ op: "update", id: id, fields: fields }])
    return id
  }

  function remove(id) {
    if (!writable) return
    cameras = cameras.filter(function(c) { return c.id !== id })
    enqueue([{ op: "remove", id: id }])
  }

  function setEnabled(id, enabled) {
    var i = indexOf(id)
    if (!writable || i < 0) return
    var next = cameras.slice()
    var record = clean(next[i])
    record.enabled = enabled
    next[i] = record
    cameras = next
    enqueue([{ op: "update", id: id, fields: { enabled: enabled } }])
  }

  function move(fromIndex, toIndex) {
    if (!writable || fromIndex === toIndex || fromIndex < 0 || toIndex < 0 || fromIndex >= cameras.length || toIndex >= cameras.length) return
    var anchor = cameras[toIndex].id
    var next = cameras.slice()
    var item = next.splice(fromIndex, 1)[0]
    next.splice(toIndex, 0, item)
    cameras = next
    enqueue([{ op: "move", id: item.id, anchor: anchor, after: fromIndex < toIndex }])
  }

  function parse(content) {
    try {
      var data = JSON.parse(String(content))
      var list = data instanceof Array ? data : data && (data.version === undefined || data.version === 1) ? data.cameras : null
      if (!Array.isArray(list)) throw new Error("Expected a camera list")
      var ids = Object.create(null)
      root.cameras = list.map(function(record, index) {
        if (!record || typeof record !== "object" || Array.isArray(record)) throw new Error("Invalid camera record")
        if (record.id && typeof record.id !== "string" && !Number.isSafeInteger(record.id))
          throw new Error("Invalid camera ID")
        var camera = clean(record, "legacy-" + index)
        if (ids[camera.id]) throw new Error("Duplicate camera ID")
        ids[camera.id] = true
        return camera
      })
      loadError = ""
    } catch (e) {
      loadError = "Camera file is invalid. Fix or restore it before editing cameras."
    }
    root.loaded = true
  }

  function enqueue(edits) {
    pending = pending.concat(edits)
    Qt.callLater(flushSave)
  }

  readonly property string helper: decodeURIComponent(Qt.resolvedUrl("camera_store.py").toString().replace(/^file:\/\//, ""))
  property string saveError: ""

  function flushSave() {
    if (!pending.length || batch.length || writer.running) return
    batch = pending
    pending = []
    writer.running = true
  }

  Process {
    id: writer
    stdinEnabled: true
    command: ["python3", "-I", root.helper, "edit", root.configDir]
    onStarted: write(JSON.stringify(root.batch) + "\n")
    onExited: function(exitCode, exitStatus) {
      var ok = exitCode === 0 && exitStatus === 0
      if (!ok) root.pending = []
      root.batch = []
      root.saveError = ok ? "" : "Camera changes could not be saved. Check the file and try again."
      if (root.pending.length) Qt.callLater(root.flushSave)
      else {
        Qt.callLater(root.refresh)
        root.saved(ok)
      }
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
      if (!root.saving) root.parse(text())
    }
    onLoadFailed: function(error) {
      root.missing = error === FileViewError.FileNotFound
      if (!root.saving) {
        root.loadError = root.missing ? "" : "Camera file could not be read. Restore access before editing cameras."
        if (root.missing) root.cameras = []
      }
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
