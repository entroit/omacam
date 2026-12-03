import QtQuick

// The control becomes available once the camera sends audio.
ActionButton {
  id: root

  property string sound: "unknown"
  property bool canMute: false
  property bool on: false            // currently audible
  property bool showLabel: true
  property string key: ""            // keyboard hint, e.g. "m"

  enabled: sound === "yes" || (sound === "unknown" && canMute)
  icon: !enabled ? "\u{F0581}" : on ? "\u{F057E}" : "\u{F075F}"   // volume_off · volume_high · volume_mute
  text: !showLabel ? "" : sound === "no" ? "No sound" : !enabled ? "Checking sound…" : on ? "Sound" : "Muted"
  hint: enabled && showLabel ? key : ""
  selected: on && enabled
}
