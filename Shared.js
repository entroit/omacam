.pragma library

// State shared by every camera picture in the shell (one copy per engine,
// whichever bar, popup or window a feed lives in).

// Latest still picture per camera (a JPEG fetched from the camera, as a data
// URL), shown while a new view connects so it doesn't open black. Only kept
// in memory, one per camera, replaced on the next fetch.
var snapshots = ({})

// Cameras whose low-res stream doesn't work; their tiles use the main stream.
var subBroken = ({})

// Where each pinned player was last left: { px, py, w, aspect } per camera id.
var pip = ({})

// Full-stream resolution per camera ("2304×1296"), once seen.
var mainResolution = ({})

// Bar instances share one stack of sound claims, including pinned players.
var soundClaims = []

function claimSound(panel, key) {
  var current = soundClaims[soundClaims.length - 1]
  soundClaims = soundClaims.filter(function(claim) { return claim.panel !== panel || claim.key !== key })
  soundClaims.push({ panel: panel, key: key })
  if (current && current.panel !== panel) current.panel.soundOwner = ""
  panel.soundOwner = key
}

function releaseSound(panel, key) {
  var current = soundClaims[soundClaims.length - 1]
  soundClaims = soundClaims.filter(function(claim) { return claim.panel !== panel || (key && claim.key !== key) })
  if (!current || current.panel !== panel || (key && current.key !== key)) return
  var next = soundClaims[soundClaims.length - 1]
  if (!next || next.panel !== panel) panel.soundOwner = ""
  if (next) next.panel.soundOwner = next.key
}

function snapshotUrl(id) {
  var s = id ? snapshots[id] : null
  return s ? s.url : ""
}

function keepSnapshotData(id, dataUrl) {
  if (id && dataUrl) snapshots[id] = { url: dataUrl, time: Date.now() }
}
