import QtQuick
import "Brands.js" as Brands
import "Shared.js" as Shared

// Every camera connection, shared by all views. A view asks for a camera's
// low-res or full stream and gets the one already running if there is one,
// so opening the enlarged view, fullscreen or the wall continues the
// dropdown's streams instead of reconnecting.
Item {
  id: root
  visible: false

  // How long a stream nobody shows stays connected, for going back and forth.
  property int lingerMs: 30000
  // Wait between attempts for a camera that failed.
  property int retrySeconds: 15
  // A live stream with no new picture for this long counts as lost.
  property int stallMs: 10000
  // Smallest delay; off buffers a little for unsteady networks.
  property bool lowLatency: true
  // Bumped when a camera's low-res stream turns out not to work, so views
  // re-ask for the full one.
  property int revision: 0
  // Stream key -> true while it shows pictures.
  property var liveKeys: ({})
  property var audioTracks: ({})

  // Plays camera streams without their login in the address (see RtspRelay).
  readonly property alias relay: relayItem
  RtspRelay { id: relayItem }

  property var streams: ({})
  property int serial: 0

  function qualityFor(cameraId, quality) {
    return quality === "sub" && Shared.subBroken[cameraId] ? "main" : quality
  }

  // "<encoded camera id>|<sub|main>", plus "|<tag>" for a view's own connection.
  function keyFor(cameraId, quality, tag) {
    if (!cameraId) return ""
    return Brands.enc(cameraId) + "|" + qualityFor(cameraId, quality) + (tag ? "|" + tag : "")
  }

  function isKeyOf(key, cameraId) { return key.split("|")[0] === Brands.enc(cameraId) }

  function nextTag() { serial += 1; return "own" + serial }

  Component { id: streamComponent; CameraStream {} }

  function attach(key, display, role, camera) {
    var s = streams[key]
    if (!s) {
      s = streamComponent.createObject(root, { pool: root, key: key, quality: key.split("|")[1], camera: camera })
      streams[key] = s
    } else if (camera && s.camera !== camera) {
      s.camera = camera
    }
    s.add(display, role)
    return s
  }

  function detach(key, display, role) {
    var s = streams[key]
    if (s) s.remove(display, role)
  }

  function dispose(stream) {
    if (streams[stream.key] === stream) delete streams[stream.key]
    stream.destroy()
  }

  function revokeMissing(cameras) {
    var enabled = Object.create(null)
    for (var camera of cameras) if (camera.enabled !== false) enabled[camera.id] = true
    for (var key in streams) {
      var stream = streams[key]
      if (stream.cameraId && !enabled[stream.cameraId]) stream.stop()
    }
  }

  function setLive(key, live) {
    if ((liveKeys[key] === true) === live) return
    var k = {}
    for (var x in liveKeys) k[x] = liveKeys[x]
    if (live) k[key] = true
    else delete k[key]
    liveKeys = k
  }

  function setAudioTrack(url, hasAudio) {
    if (hasAudio && audioTracks[url] === true) return
    var tracks = Object.assign({}, audioTracks)
    tracks[url] = hasAudio ? true : Date.now() + 30000
    audioTracks = tracks
  }

  function expireAudioTracks(sources, now) {
    var tracks = null
    for (var stream of sources) {
      var expires = audioTracks[stream]
      if (typeof expires !== "number" || expires > now) continue
      if (!tracks) tracks = Object.assign({}, audioTracks)
      delete tracks[stream]
    }
    if (tracks) audioTracks = tracks
  }

  function markSubBroken(cameraId) {
    Shared.subBroken[cameraId] = true
    revision += 1
  }
}
