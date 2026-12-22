import QtQuick
import Quickshell.Io
import "Brands.js" as Brands
import "Shared.js" as Shared

// Asks cameras for a single JPEG over HTTPS (a fraction of a second, versus
// seconds for the first live picture), so views open with a fresh picture
// while video connects. Nothing is written anywhere: the picture comes back
// as a data URL and only lives in memory. Logins reach the helper through
// stdin, so they never show up in the process list.
Item {
  id: root
  visible: false

  property var _queued: null
  property int _queuedAge: 0
  property string _input: ""
  // Job number -> the camera and address it asks, for the answers.
  property var _asked: ({})
  property int _serial: 0

  // Fetch for these camera records, skipping ones with a recent picture.
  function fetch(cams, maxAgeMs) {
    if (proc.running) { _queued = cams; _queuedAge = maxAgeMs || 0; return }
    var jobs = []
    var asked = {}
    var now = Date.now()
    for (var i = 0; i < cams.length; i++) {
      var c = cams[i]
      var have = Shared.snapshotFor(c)
      if (have && now - have.time < (maxAgeMs || 20000)) continue
      var req = Brands.snapshotRequest(c)
      if (!req) continue
      _serial += 1
      asked[_serial] = { id: c.id, source: Shared.snapshotSource(c) }
      jobs.push({ id: String(_serial), url: req.url, plainUrl: req.plainUrl, user: req.user, password: req.password,
                  allowInsecure: c.allowInsecureSnapshots === true })
    }
    if (jobs.length === 0) return
    _asked = asked
    _input = JSON.stringify(jobs) + "\n"
    proc.running = true
  }

  // A hard limit on the whole helper, however slowly cameras answer.
  Timer {
    interval: 15000
    running: proc.running
    onTriggered: proc.running = false
  }

  Process {
    id: proc
    stdinEnabled: true
    command: ["python3", "-I", "-c", `
import base64, json, ssl, sys, threading, time, urllib.request, warnings

jobs = json.loads(sys.stdin.readline())
lock = threading.Lock()
verified = ssl.create_default_context()
# Some older cameras need self-signed certificates and legacy TLS.
# Only use this context when the user opted in for that camera.
warnings.simplefilter("ignore", DeprecationWarning)
insecure = ssl.create_default_context()
insecure.check_hostname = False
insecure.verify_mode = ssl.CERT_NONE
insecure.minimum_version = ssl.TLSVersion.TLSv1
insecure.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
insecure.set_ciphers("DEFAULT:@SECLEVEL=0")
LIMIT = 4_000_000

# Redirects are refused: following one reads its whole body with no size
# limit, and could carry the request somewhere else.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

# At most LIMIT bytes, and only while there is time left.
def read_capped(r, deadline):
    data = b""
    while len(data) <= LIMIT:
        if time.monotonic() > deadline:
            return None
        chunk = r.read(65536)
        if not chunk:
            return data
        data += chunk
    return None

def get(url, user, password, encrypted, allow_insecure):
    deadline = time.monotonic() + 6
    handlers = [urllib.request.HTTPSHandler(context=insecure if allow_insecure else verified), NoRedirect()]
    if user:
        pw = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        pw.add_password(None, url, user, password)
        handlers.append(urllib.request.HTTPDigestAuthHandler(pw))
        # Basic sends the password as readable text: HTTPS only.
        if encrypted:
            handlers.append(urllib.request.HTTPBasicAuthHandler(pw))
    with urllib.request.build_opener(*handlers).open(url, timeout=4) as r:
        if r.status == 200 and r.headers.get_content_type().startswith("image/"):
            data = read_capped(r, deadline)
            if data:
                return r.headers.get_content_type(), data
    return None

def run(job):
    # HTTPS first. Plain HTTP only where the request carries no login
    # (Brands.js leaves plainUrl empty otherwise), answering digest only.
    attempts = [(job["url"], True)]
    if job.get("plainUrl", "").startswith("http://"):
        attempts.append((job["plainUrl"], False))
    for url, encrypted in attempts:
        if not url.startswith("https://" if encrypted else "http://"):
            continue
        try:
            got = get(url, job["user"], job["password"], encrypted, job.get("allowInsecure") is True)
        except Exception:
            got = None
        if got:
            kind, data = got
            line = job["id"] + " data:" + kind + ";base64," + base64.b64encode(data).decode()
            with lock:
                print(line, flush=True)
            return

threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
for t in threads: t.start()
for t in threads: t.join()
`]
    onStarted: { write(root._input); root._input = "" }
    stdout: SplitParser {
      onRead: function(line) {
        var cut = String(line).indexOf(" ")
        var from = cut > 0 ? root._asked[line.slice(0, cut)] : null
        if (from) Shared.keepSnapshotData(from.id, from.source, line.slice(cut + 1))
      }
    }
    onExited: if (root._queued) { var q = root._queued; root._queued = null; root.fetch(q, root._queuedAge) }
  }
}
