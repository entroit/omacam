import QtQuick
import QtMultimedia
import "Brands.js" as Brands

// Audio follows the view that owns sound. Use the low-resolution stream when
// it carries sound and switch to the full stream when it doesn't.
Item {
  id: root
  visible: false

  required property var pool
  property var camera: null
  property bool muted: false
  property real parkSeconds: 20

  readonly property string cameraId: camera ? camera.id : ""
  readonly property var sources: streamsFor(camera)
  readonly property string url: {
    var usable = sources.filter(function(stream) { return availability(stream) !== false })
    return usable.find(function(stream) { return stream !== failedUrl }) || usable[0] || ""
  }
  readonly property bool wanted: url !== "" && !parked
  readonly property bool playing: activeUrl !== "" && player.hasAudio && player.playbackState === MediaPlayer.PlayingState

  property var checked: ({})
  property string activeUrl: ""
  property string failedUrl: ""
  property bool useDefaultProbe: false
  property bool parked: false
  readonly property bool fastProbe: !useDefaultProbe && /^rtsps?:\/\//i.test(url)

  function streamsFor(record) {
    if (!record || record.enabled === false) return []
    var main = Brands.streamUrl(record, "main")
    var sub = Brands.streamUrl(record, pool.qualityFor(record.id, "sub", pool.revision))
    return sub && sub !== main ? [sub, main] : main ? [main] : []
  }

  function availability(stream) {
    var result = checked[stream]
    return result ? result.hasSound : typeof pool.audioTracks[stream] === "number" ? false : undefined
  }

  function soundOf(record) {
    var results = streamsFor(record).map(availability)
    if (results.indexOf(true) !== -1) return "yes"
    return results.indexOf(undefined) === -1 ? "no" : "unknown"
  }

  function canMute(id) {
    return cameraId === id && (playing || parked)   // parked: unmuting reconnects
  }

  function refreshSoundCheck() {
    var now = Date.now()
    pool.expireAudioTracks(sources, now)
    var results = null
    for (var stream of sources) {
      if (checked[stream] && checked[stream].expires <= now) {
        if (!results) results = Object.assign({}, checked)
        delete results[stream]
      }
    }
    if (results) checked = results
    if (activeUrl && availability(activeUrl) === undefined && !check.busy && !check.next)
      check.inspect(activeUrl, pool.relay.address("sound", activeUrl))
  }

  function stop() {
    retry.stop()
    check.cancel()
    activeUrl = ""
    player.stop()
    player.source = ""
    pool.relay.forget("sound")
  }

  function switchStream() {
    stop()
    Qt.callLater(start)
  }

  function start() {
    if (!wanted || activeUrl !== "") return
    var source = pool.relay.address("sound", url)
    if (!source) return
    activeUrl = url
    player.source = source
    player.play()
    if (availability(url) === undefined) check.inspect(url, source)
  }

  function recover() {
    if (!wanted || activeUrl === "") return
    if (fastProbe) {
      useDefaultProbe = true
      switchStream()
    } else if (sources.some(function(stream) { return stream !== activeUrl && availability(stream) !== false }) && failedUrl === "") {
      failedUrl = activeUrl
    } else {
      retry.restart()
    }
  }

  function recoverCurrentStream() {
    var stream = activeUrl
    if (stream !== "") Qt.callLater(function() { if (root.activeUrl === stream) root.recover() })
  }

  onMutedChanged: {
    if (muted) parkTimer.restart()
    else { parkTimer.stop(); parked = false }
  }
  onCameraIdChanged: {
    failedUrl = ""
    parked = false
    if (muted) parkTimer.restart()
    switchStream()
  }
  onUrlChanged: {
    useDefaultProbe = false
    switchStream()
  }
  onWantedChanged: switchStream()
  Component.onCompleted: Qt.callLater(start)

  Timer { id: parkTimer; interval: Math.max(1, root.parkSeconds) * 1000; onTriggered: root.parked = true }
  Timer { id: retry; interval: 5000; onTriggered: root.switchStream() }
  Timer { interval: 5000; repeat: true; running: root.sources.length !== 0; onTriggered: root.refreshSoundCheck() }

  MediaPlayer {
    id: player
    audioOutput: AudioOutput { muted: root.muted || root.activeUrl === "" }
    playbackOptions.playbackIntent: PlaybackOptions.PlaybackIntent.LowLatencyStreaming
    playbackOptions.probeSize: root.fastProbe ? 8192 : -1
    onMediaStatusChanged: {
      if (mediaStatus === MediaPlayer.LoadedMedia && !hasAudio && root.fastProbe)
        root.recoverCurrentStream()
      else if (root.activeUrl !== "" && mediaStatus === MediaPlayer.EndOfMedia)
        retry.restart()
    }
    onErrorOccurred: root.recoverCurrentStream()
  }

  Connections {
    target: root.pool.relay
    function onPortChanged() { root.switchStream() }
  }

  SoundCheck {
    id: check
    onFinished: function(stream, hasSound) {
      if (hasSound === null) return
      var results = Object.assign({}, root.checked)
      results[stream] = { hasSound: hasSound, expires: hasSound ? Infinity : Date.now() + 30000 }
      root.checked = results
    }
  }
}
