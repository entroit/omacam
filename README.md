<p align="center">
  <img src="assets/icon.svg" width="72" height="72" alt="OmaCam">
</p>

<h1 align="center">OmaCam</h1>

<p align="center">
  <b>Your IP cameras, one click away in the Omarchy bar.</b><br>
  Live grid, enlarged view, fullscreen, camera wall and pinned floating players.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#features">Features</a> ·
  <a href="#using-it">Using it</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#privacy-and-security">Privacy</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<p align="center">
  <img alt="Omarchy plugin" src="https://img.shields.io/badge/Omarchy-plugin-7aa2f7?style=flat-square">
  <img alt="Quickshell" src="https://img.shields.io/badge/Quickshell-QML-9ece6a?style=flat-square">
  <img alt="RTSP and HTTP" src="https://img.shields.io/badge/streams-RTSP%20%C2%B7%20HTTP-e0af68?style=flat-square">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-a9b1d6?style=flat-square">
</p>

<p align="center">
  <img src="preview.png" alt="The OmaCam dropdown under the bar showing five live cameras, with one camera pinned as a floating player in the corner">
</p>

<p align="center"><sub>Screenshots are mockups with drawn scenes and made-up addresses.</sub></p>

## Features

- **Bar widget.** A camera icon next to the weather, with how many cameras are online.
- **Dropdown grid.** Every camera live; press `1`–`9` to jump straight to one.
- **Enlarged view.** One camera big, the others in a side rail, sound on demand.
- **Fullscreen and camera wall.** A single camera or all of them across the screen.
- **Pinned players.** Keep a camera floating on the desktop; drag it, snap it to an edge, resize it from any corner.
- **No reconnecting.** Each camera is connected once and every view shares that stream, so moving between views is instant.
- **Quick first picture.** A still image appears in well under a second while the live video starts.
- **Share cameras.** Export cameras (with or without logins) to one passphrase-encrypted file and import it on another machine in a few clicks.
- **Most brands built in.** Hikvision, Dahua / Amcrest, Reolink, TP-Link Tapo, D-Link, EZVIZ, Axis, Uniview, Foscam, or any `rtsp://` / `http://` address.
- **Fully configurable.** Every key, click, timing and layout option lives in one JSON file that reloads live.
- **Follows your theme.** Colours come from the active Omarchy theme and switch with it.

<table>
  <tr>
    <td width="50%"><img src="assets/enlarged.png" alt="Enlarged view: one camera large with the other cameras in a rail and buttons for sound, edit, pin and fullscreen"></td>
    <td width="50%"><img src="assets/wall.png" alt="Camera wall: all five cameras side by side across the screen"></td>
  </tr>
  <tr>
    <td align="center"><sub>Enlarged view</sub></td>
    <td align="center"><sub>Camera wall</sub></td>
  </tr>
</table>

## Install

```bash
omarchy plugin add https://github.com/entroit/omacam.git --enable
omarchy bar put entroit.omacam --after omarchy.weather
```

Nothing else to install: OmaCam uses Qt Multimedia's FFmpeg backend
(`qt6-multimedia-ffmpeg`), `ffmpeg`, `curl` and `python`, which all come
with Omarchy.

### Remove

```bash
omarchy plugin remove entroit.omacam
rm -rf ~/.config/omacam        # optional: saved cameras, passwords and settings
```

## Adding a camera

Click the bar icon, then **+** (or **Add your first camera**). Enter a name,
the brand, the IP address, username and password, then press **Test
connection**. The brand fills in the stream address, and the test tries that
brand's known addresses until one answers. For anything not in the list, pick
**Other / Custom URL** and paste the full RTSP, RTSPS, HTTP, or HTTPS stream
address. RTSP streams use TCP. Secure streams need a trusted TLS certificate.

To support another brand, add one line to [`Brands.js`](Brands.js).

<p align="center">
  <img src="assets/manage.png" width="85%" alt="Manage cameras: the camera list with key, brand and live status, and the connection setting">
</p>

## Sharing cameras

Handing someone your cameras (a family member, a second computer) is an
export on one side and an import on the other.

**Export.** In **Manage cameras**, the Share section's **Export…** button (or
`omarchy-shell omacam exportCameras`). Tick the cameras to share and choose whether to include
their logins and, optionally, your settings. OmaCam suggests a random
passphrase; you can type your own (at least 12 characters). **Save file**
writes `~/Downloads/omacam-cameras-<date>.omacam` (in your home folder when
`~/Downloads` doesn't exist; it never overwrites an existing file), **Copy to clipboard** copies the same encrypted text instead.
The **Copy** button next to the passphrase asks the clipboard history to skip
it.

**Send the file and the passphrase through different channels**, for example
the file by chat and the passphrase by phone call. Anyone who has both can
watch the cameras if logins are included.

**Import.** **Import…** in the same section (or `omarchy-shell omacam
importCameras [file]`). Pick the file (OmaCam lists `.omacam` files it finds
in Downloads and your home folder) or paste from the clipboard, enter the
passphrase and look over the preview. Every camera shows the address OmaCam
will connect to (for a custom camera its whole address, without any login):
only import shares from people you trust. Only cameras on a private network
address (192.168.x.x, 10.x.x.x, 172.16-31.x.x, fd…, a `.local` name) start
ticked, and not custom `http://` ones. Public addresses, this computer
(`localhost`, `127.x.x.x`), link-local addresses (`169.254.x.x`, `fe80::`) and
custom `http://` addresses are flagged and start unticked. Cameras you already
have are marked "Already added"; if the share carries a different login for
one, you can update just that login. A camera in the share that doesn't pass
OmaCam's checks is skipped, and the preview says how many. Nothing you have is
deleted or overwritten otherwise. The shared settings are only applied if you
turn on **Also apply the shared settings**; your current `config.json` is
saved as `config.json.bak` first (if the copy fails, they aren't applied).
Only settings OmaCam knows are taken, within their allowed ranges, so a share
can't bind a key that doesn't exist.

**What is in a share:** each camera's name, brand, address or URL, stream
layout and hidden/visible state; your settings only if included. Pinned
players and snapshots are not. **Without logins**, usernames and passwords are
left out, and in custom addresses `user:pass@` and the query parameters
`user`, `usr`, `username`, `login`, `pwd`, `pass`, `passwd`, `password`,
`token` and `auth` are removed as well. Anything else inside a custom address
(for example a login in the path) is shared as stored, so check those
addresses yourself.

**Format.** The passphrase is stretched with scrypt (N = 2^17, r = 8, p = 1)
and the share is encrypted with AES-256-GCM, with the header authenticated
too. The plaintext is padded to a multiple of 512 bytes so password lengths
don't show. This is passphrase encryption: someone who gets the file can try
passphrases offline, so a long one matters (the generated ones have 100 bits).
A wrong passphrase and a damaged file look the same on purpose. It all runs in
`share.py` with Python's standard library and the system OpenSSL, nothing to
install. Your own `cameras.json` stays plain text, readable only by you (mode
600).

## Using it

| Where | Action |
|---|---|
| Bar icon | left click: dropdown · right click: manage cameras · middle click: camera wall |
| Dropdown | click: enlarge · double click: fullscreen · `1`–`9` (or the numpad) open the numbered camera · `f` fullscreen · `a` wall · `n` new · `m` manage · `esc` close |
| Enlarged | `←` `→` switch · `m` sound · `e` edit · `p` pin · `f` fullscreen |
| Fullscreen | `1`–`9` jump · `←` `→` switch · `h` hide strip · `m` sound · `p` pin · `a` wall · `⌫` back · `esc` close |
| Camera wall | arrows or `hjkl` move · `↵` open · `p` pin · `⌫` back · `esc` close |
| Pinned player | drag to move (snaps to edges) · any corner resizes · double click: fullscreen |

These are the defaults; every key and click can be changed in the
[config file](#configuration).

**Sound** plays only in the enlarged view, fullscreen and pinned players, and
only for one camera at a time: the view opened or pinned last gets it. Press
`m` or the speaker button to mute; after 20 s muted the audio stream closes.
Switching cameras stops the previous camera's audio immediately. An active
player can be muted while OmaCam checks for audio. Cameras with no audio
track or no audio packets show "No sound".

### Keybinding and IPC

```
bind = SUPER, C, exec, omarchy-shell omacam toggle
```

Other calls: `open`, `close`, `wall`, `manage`, `add`, `edit <n|name>`,
`camera <n|name>`, `fullscreen <n|name>`, `pin <n|name>`, `sound` (mute or
unmute whatever is playing), `soundState` (JSON: which view owns the sound and
whether it plays), `exportCameras` and `importCameras <file>` (open the share
view; the file may be empty). There is no passphrase argument on purpose:
command-line arguments are visible to other users in the process list.

## Configuration

Everything about how OmaCam behaves lives in one plain JSON file:
**`~/.config/omacam/config.json`**. It is created on first run with every
option and its default, and changes apply as soon as the file is saved, with
no restart. That makes it easy to edit by hand or to hand to an AI agent.

| Section | What it controls |
|---|---|
| `connection` | always connected, how long streams stay up after closing, retries, network checks, low latency |
| `sound` | when a muted audio stream disconnects |
| `bar` | the online count, and what left, middle and right click do |
| `dropdown` | columns, number badges, what click and double click on a tile do |
| `fullscreen` | crop to fill the screen, show the camera strip |
| `wall` | columns, crop to fill, what a click does |
| `pinned` | size of a new pinned player, edge-snapping distance |
| `keys` | every key, per screen: `dropdown`, `enlarged`, `fullscreen`, `wall` |

The two connection settings can also be changed under **Manage cameras →
Connection**; they are saved to the same file.

**Keys** are lists, so an action can have several keys, or none (`[]`). Use a
character (`"f"`, `"F"`, `"?"`) or a key name (`Escape`, `Return`, `Enter`,
`BackSpace`, `Tab`, `Space`, `Delete`, `Left`, `Right`, `Up`, `Down`, `Home`,
`End`, `PageUp`, `PageDown`, `F1`–`F12`), optionally with modifiers:
`"Ctrl+q"`, `"Shift+Tab"`, `"Alt+m"`, `"Super+w"`. On-screen hints follow
whatever you set. `keys.cameraNumbers` turns the `1`–`9` shortcuts on or off.

**Click actions** are `enlarge`, `fullscreen`, `pin` or `none` for tiles, and
`dropdown`, `wall`, `manage`, `fullscreen` (first camera) or `none` for the bar
icon.

Anything missing or of the wrong type falls back to its default. If the file
isn't valid JSON, OmaCam keeps the last good settings, leaves the file
untouched, and shows the error at the bottom of **Manage cameras**.

<details>
<summary><b>Full default <code>config.json</code></b></summary>

```json
{
  "version": 1,
  "connection": {
    "alwaysConnected": false,
    "keepConnectedSeconds": 180,
    "warmOnHoverSeconds": 15,
    "keepFullQualitySeconds": 30,
    "retrySeconds": 15,
    "statusCheckSeconds": 60,
    "lowLatency": true
  },
  "sound": {
    "closeAfterMutedSeconds": 20
  },
  "bar": {
    "showCount": true,
    "leftClick": "dropdown",
    "middleClick": "wall",
    "rightClick": "manage"
  },
  "dropdown": {
    "columns": 2,
    "showNumbers": true,
    "click": "enlarge",
    "doubleClick": "fullscreen"
  },
  "fullscreen": {
    "fill": false,
    "showStrip": true
  },
  "wall": {
    "columns": 0,
    "click": "fullscreen",
    "fill": false
  },
  "pinned": {
    "width": 360,
    "snapDistance": 28
  },
  "keys": {
    "cameraNumbers": true,
    "dropdown": {
      "up": ["Up", "k"],
      "down": ["Down", "j"],
      "left": ["Left", "h"],
      "right": ["Right", "l"],
      "open": ["Return", "Enter"],
      "fullscreen": ["f", "F"],
      "wall": ["a", "w"],
      "add": ["n"],
      "manage": ["m"],
      "nextPanel": ["Tab"],
      "previousPanel": ["Shift+Tab"],
      "close": ["Escape"]
    },
    "enlarged": {
      "previous": ["Left", "h"],
      "next": ["Right", "l"],
      "fullscreen": ["f", "F"],
      "sound": ["m"],
      "pin": ["p"],
      "edit": ["e"],
      "wall": ["a", "w"],
      "add": ["n"],
      "back": ["Escape"]
    },
    "fullscreen": {
      "previous": ["Left"],
      "next": ["Right", "l"],
      "toggleStrip": ["h"],
      "sound": ["m"],
      "pin": ["p"],
      "wall": ["a", "g"],
      "back": ["BackSpace", "f"],
      "close": ["Escape", "q"]
    },
    "wall": {
      "up": ["Up", "k"],
      "down": ["Down", "j"],
      "left": ["Left", "h"],
      "right": ["Right", "l"],
      "open": ["Return", "Enter", "f"],
      "pin": ["p"],
      "back": ["BackSpace"],
      "close": ["Escape", "q"]
    }
  }
}
```
</details>

> [!TIP]
> **For AI agents:** edit `~/.config/omacam/config.json` and keep it valid
> JSON; it reloads by itself. The camera list is a separate file,
> `~/.config/omacam/cameras.json`, which holds passwords: leave it alone
> unless the user asks for a camera change. The Hyprland binding that opens
> OmaCam lives in the user's Hyprland config (see above).

## How streams work

- Streams run only while something is on screen, plus a grace period after
  closing (3 minutes by default, `connection.keepConnectedSeconds`).
- The dropdown and wall use each camera's low-res stream. The enlarged view,
  fullscreen and pinned players add the full-quality stream; until it is live
  the low-res picture is shown, and it stays connected 30 s after you leave so
  switching back and forth is instant.
- Opening a view can show a fresh still picture while the camera connects.
  OmaCam keeps the picture in memory until the live video takes over.
- When everything is closed, the widget checks once a minute which cameras
  answer on the network, and the bar shows `online/total`.

## Privacy and security

- Video goes straight from the camera to your machine. Nothing is sent
  anywhere else, and nothing is recorded or saved to disk.
- OmaCam stores camera logins in `~/.config/omacam/cameras.json`. It
  secures the directory (mode 700) and creates the file with mode 600
  before writing credentials.
- Logins never appear on a command line: helper processes get them through
  stdin, so other users on the machine can't read them from the process list.
- Logins stay out of the shell's log too. Qt's video player logs every
  address it opens, so it never gets one with a password in it: a small
  local relay (`relay.py`, reachable only from this machine and only with a
  random per-session token) connects to the camera and logs in for it.
  Streams through the relay use RTSP over TCP.
- Shares (`.omacam` files) are encrypted with a passphrase you choose, see
  [Sharing cameras](#sharing-cameras). `share.py` gets the passphrase and
  any logins through stdin, writes nothing to the log, and rejects anything
  it doesn't understand: the brand, address, name and login of every shared
  camera are checked before it is shown, and shown as plain text. Camera
  addresses are only ever passed to helper programs as arguments, never built
  into shell commands. An imported camera is contacted at the address the
  share names, which is why the preview lists every address, unticks
  non-local ones and asks you to import only from people you trust.
- OmaCam verifies the camera certificate when fetching snapshots over HTTPS.
  For a legacy camera you trust, **Allow unverified HTTPS for snapshots from
  this camera** enables self-signed certificates and older TLS versions. This
  setting stays on your machine when you share a camera. Some presets can fall
  back to plain HTTP with Digest authentication.
- Give OmaCam a **view-only camera account** rather than the admin login.
  Watching needs no more than that.

## Troubleshooting

<details>
<summary><b>A camera shows "Wrong password", "Offline" or "Wrong path"</b></summary>

OmaCam asks the camera why it refused and shows the reason on the tile, then
retries every 15 s. Check the details under **Manage cameras → edit**, and
press **Test connection** to try the brand's other stream addresses.
</details>

<details>
<summary><b>The picture visibly "snaps" every second or two</b></summary>

That is the camera's encoder: each full frame (I-frame) replaces the slightly
smeared frames before it. It shows most at low bitrates. In the camera's own
app or web page, raise the main stream's bitrate (for 4 MP cameras, 4096 kbps
or more) and set the I-frame interval to 2× the frame rate.
</details>

<details>
<summary><b>Live video takes a few seconds to start</b></summary>

Video can only start at a full frame, and cameras send one every 1–4 s. The
still picture covers the wait. To skip it entirely, turn on **Keep cameras
connected all the time**.
</details>

<details>
<summary><b>Changes to the QML don't show up</b></summary>

Run `omarchy-restart-shell`. Plugin hot reload keeps already-loaded files
cached.
</details>

## Tests

Run `python3 -m unittest discover -s tests` and `omarchy plugin validate .`.
The headless runtime tests use Quickshell. The JavaScript tests use Node.js.

## License

[MIT](LICENSE) © Entroit
