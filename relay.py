# OmaCam stream relay.
#
# The video player logs every address it opens, so an address with a login
# in it (rtsp://user:password@camera/...) ends up in the shell's log. Players
# open rtsp://127.0.0.1:<port>/<token>/<id> here instead, and this relay
# connects to the camera and answers its login challenge itself. Logins
# arrive on stdin and only live in memory.
#
# stdin:  one JSON object per line: {"id": "s1", "url": "rtsp://u:p@host/path"}
#         ({"id": "s1"} with no url forgets it). Closing stdin stops the relay.
# stdout: "ready <port> <token>" once listening.
#
# Only 127.0.0.1 can connect, every address needs the random token of this
# run, and only addresses handed over on stdin are ever contacted. A connection
# has HANDSHAKE_SECONDS to show the token, and only MAX_HANDSHAKES may be waiting
# at once: one more drops the oldest, never a running stream.
#
# RTSP is relayed over TCP: a player asking for UDP gets "461 Unsupported
# transport" and asks again for TCP. HTTP (MJPEG cameras) is one request.
# TLS for RTSPS and HTTPS ends here, before the loopback connection to Qt.

import base64, hashlib, json, os, re, secrets, select, socket, ssl, sys, threading, time
from urllib.parse import quote, urljoin, urlsplit, unquote

TOKEN = secrets.token_hex(16)
MAX_HEAD = 64 * 1024
MAX_BODY = 1024 * 1024
HANDSHAKE_SECONDS = 5
MAX_HANDSHAKES = 32

routes = {}
routes_cv = threading.Condition()

handshakes = {}                     # sessions that haven't shown the token, oldest first
handshakes_lock = threading.Lock()


def begin_handshake(session):
    with handshakes_lock:
        oldest = next(iter(handshakes)) if len(handshakes) >= MAX_HANDSHAKES else None
        handshakes.pop(oldest, None)
        handshakes[session] = True
    if oldest:
        oldest.close()


def end_handshake(session):
    """False when the session was dropped to make room."""
    with handshakes_lock:
        return handshakes.pop(session, False)


class Route:
    def __init__(self, url):
        self.url = url
        self.sessions = set()


def read_routes():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
            rid = str(msg["id"])
        except Exception:
            continue
        with routes_cv:
            previous = routes.pop(rid, None)
            if msg.get("url"):
                routes[rid] = Route(str(msg["url"]))
            sessions = tuple(previous.sessions) if previous else ()
            routes_cv.notify_all()
        for session in sessions:
            session.close()
    os._exit(0)


def route(rid, session):
    # A player may connect a moment before its address arrives.
    deadline = time.monotonic() + 3
    with routes_cv:
        while rid not in routes:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            routes_cv.wait(left)
        registered = routes[rid]
        registered.sessions.add(session)
        return registered


class TlsStream:
    # RTSP reads and writes in separate threads. Serialize calls into OpenSSL,
    # releasing the lock whenever the socket needs to wait for I/O.
    def __init__(self, sock):
        self.sock = sock
        self.lock = threading.Lock()
        sock.setblocking(False)

    def transfer(self, operation, value):
        while True:
            try:
                with self.lock:
                    return operation(value)
            except ssl.SSLWantReadError:
                select.select([self.sock], [], [])
            except ssl.SSLWantWriteError:
                select.select([], [self.sock], [])

    def recv(self, size):
        return self.transfer(self.sock.recv, size)

    def sendall(self, data):
        remaining = memoryview(data)
        while remaining:
            sent = self.transfer(self.sock.send, remaining)
            if not sent:
                raise EOFError
            remaining = remaining[sent:]

    def shutdown(self, how):
        with self.lock:
            self.sock.shutdown(how)

    def close(self):
        with self.lock:
            self.sock.close()


class Upstream:
    PORTS = {"rtsp": 554, "rtsps": 322, "http": 80, "https": 443}

    def __init__(self, url):
        u = urlsplit(url)
        self.scheme = u.scheme
        self.tls = self.scheme in ("https", "rtsps")
        if self.scheme not in self.PORTS or not u.hostname:
            raise ValueError("Unsupported stream URL")
        self.user = unquote(u.username or "")
        self.password = unquote(u.password or "")
        self.host = u.hostname.encode("idna").decode("ascii")
        self.port = u.port if u.port is not None else self.PORTS[self.scheme]
        hp = "[%s]" % self.host if ":" in self.host else self.host
        self.hostport = "%s:%d" % (hp, self.port)
        self.path = quote(u.path or "/", safe="/%:@!$&'()*+,;=")
        if u.query:
            self.path += "?" + quote(u.query, safe="/?%:@!$&'()*+,;=[]")
        self.base = "%s://%s%s" % (self.scheme, self.hostport, self.path)
        self.auth = None
        self.nc = 0

    def connect(self):
        s = socket.create_connection((self.host, self.port), timeout=5)
        if self.tls:
            try:
                s = ssl.create_default_context().wrap_socket(s, server_hostname=self.host)
            except OSError:
                s.close()
                raise
        s.settimeout(None)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        return TlsStream(s) if self.scheme == "rtsps" else s

    # --- login ----------------------------------------------------------------
    def challenge(self, values):
        best = None
        for v in values:
            scheme, _, rest = v.strip().partition(" ")
            params = {m.group(1).lower(): m.group(3) if m.group(3) is not None else m.group(4)
                      for m in re.finditer(r'(\w+)\s*=\s*("([^"]*)"|([^,\s]*))', rest)}
            if scheme.lower() == "digest":
                best = ("digest", params)
                break
            if scheme.lower() == "basic" and best is None:
                best = ("basic", params)
        if best is None or not self.user:
            return False
        self.auth = best
        self.nc = 0
        return True

    def authorization(self, method, uri):
        if not self.auth:
            return None
        kind, p = self.auth
        if kind == "basic":
            return "Basic " + base64.b64encode((self.user + ":" + self.password).encode()).decode()
        algo = p.get("algorithm", "MD5")
        h = (lambda s: hashlib.sha256(s.encode()).hexdigest()) if algo.upper().startswith("SHA-256") \
            else (lambda s: hashlib.md5(s.encode()).hexdigest())
        realm, nonce = p.get("realm", ""), p.get("nonce", "")
        ha1 = h("%s:%s:%s" % (self.user, realm, self.password))
        ha2 = h("%s:%s" % (method, uri))
        fields = 'username="%s", realm="%s", nonce="%s", uri="%s"' % (self.user, realm, nonce, uri)
        qop = p.get("qop", "")
        if "auth" in [q.strip() for q in qop.split(",")]:
            self.nc += 1
            nc, cnonce = "%08x" % self.nc, secrets.token_hex(8)
            resp = h("%s:%s:%s:%s:auth:%s" % (ha1, nonce, nc, cnonce, ha2))
            fields += ', qop=auth, nc=%s, cnonce="%s"' % (nc, cnonce)
        else:
            resp = h("%s:%s:%s" % (ha1, nonce, ha2))
        fields += ', response="%s"' % resp
        if "opaque" in p:
            fields += ', opaque="%s"' % p["opaque"]
        if "algorithm" in p:
            fields += ", algorithm=%s" % algo
        return "Digest " + fields


class Reader:
    """Reads RTSP/HTTP messages and RTSP interleaved ($) frames."""

    def __init__(self, sock, deadline=None):
        self.sock = sock
        self.buf = bytearray()
        self.deadline = deadline    # for everything read until it is cleared

    def fill(self):
        if self.deadline is not None:
            left = self.deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            self.sock.settimeout(left)
        chunk = self.sock.recv(65536)
        if not chunk:
            raise EOFError
        self.buf += chunk

    def frames(self):
        """Complete $ frames at the front of the buffer, as one bytes run."""
        i, n = 0, len(self.buf)
        while i + 4 <= n and self.buf[i] == 0x24:
            size = 4 + int.from_bytes(self.buf[i + 2:i + 4], "big")
            if i + size > n:
                break
            i += size
        out = bytes(self.buf[:i])
        del self.buf[:i]
        return out

    def message(self):
        """(head lines, body) of the next message, or None if a frame is next."""
        while True:
            if self.buf[:1] == b"$":
                return None
            end = self.buf.find(b"\r\n\r\n")
            if end >= 0:
                break
            if len(self.buf) > MAX_HEAD:
                raise EOFError
            self.fill()
        head = bytes(self.buf[:end]).decode("latin-1")
        del self.buf[:end + 4]
        lines = head.split("\r\n")
        length = int(header(lines, "content-length") or 0)
        if length < 0 or length > MAX_BODY:
            raise EOFError
        while len(self.buf) < length:
            self.fill()
        body = bytes(self.buf[:length])
        del self.buf[:length]
        return lines, body


def header(lines, name):
    for l in lines[1:]:
        k, _, v = l.partition(":")
        if k.strip().lower() == name:
            return v.strip()
    return None


def headers_all(lines, name):
    return [l.partition(":")[2].strip() for l in lines[1:] if l.partition(":")[0].strip().lower() == name]


def without(lines, *names):
    return [lines[0]] + [l for l in lines[1:] if l.partition(":")[0].strip().lower() not in names]


def pack(lines, body=b""):
    lines = without(lines, "content-length")
    if body:
        lines.append("Content-Length: %d" % len(body))
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body


class Session:
    def __init__(self, client, port):
        self.client = client
        self.port = port
        self.up = None
        self.upsock = None
        self.lock = threading.Lock()
        self.pending = {}
        self.cseq = 0
        self.local = ""
        self.controls = {}
        self.route = None
        self.closed = threading.Event()

    def close(self):
        self.closed.set()
        if self.route is not None:
            with routes_cv:
                self.route.sessions.discard(self)
        for s in (self.client, self.upsock):
            if s:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                s.close()

    def connect_upstream(self):
        self.upsock = self.up.connect()
        if self.closed.is_set():
            self.upsock.close()
            raise EOFError

    def read_http(self):
        upstream = self.upsock
        buffered = isinstance(upstream, ssl.SSLSocket) and upstream.pending()
        ready, _, _ = select.select([self.client, upstream], [], [], 0 if buffered else 20)
        if self.client in ready or self.closed.is_set():
            raise EOFError
        if upstream not in ready and not buffered:
            raise TimeoutError
        return upstream.recv(65536)

    def reply(self, code, text, cseq=None):
        lines = ["RTSP/1.0 %d %s" % (code, text)]
        if cseq:
            lines.append("CSeq: " + cseq)
        self.client.sendall(pack(lines))

    def player_address(self, url):
        for address, target in self.controls.items():
            if target == url:
                return address
        address = "%s/c%d" % (self.local, len(self.controls))
        self.controls[address] = url
        return address

    def player_sdp(self, body, base):
        lines = body.decode("latin-1").splitlines(keepends=True)
        media = False
        for i, line in enumerate(lines):
            if line.startswith("m="):
                media = True
            if not line.startswith("a=control:"):
                continue
            value = line[10:].strip()
            if value == "*":
                continue
            # FFmpeg appends a relative track to the aggregate RTSP URL.
            parts = urlsplit(base)
            control = urljoin(parts._replace(path=parts.path.rstrip("/") + "/").geturl(), value)
            if not media:
                base = control
            lines[i] = "a=control:" + self.player_address(control) + "\r\n"
        return "".join(lines).encode("latin-1")

    def open(self, url):
        """Check the token, find the camera; returns the request path's route."""
        m = re.match(r"^[a-z]+://[^/]+/([0-9a-f]{32})/([A-Za-z0-9_-]+)", url)
        if not m or not secrets.compare_digest(m.group(1), TOKEN):
            return False
        if not end_handshake(self):
            return False
        self.route = route(m.group(2), self)
        if not self.route or self.closed.is_set():
            return False
        self.up = Upstream(self.route.url)
        self.local = "rtsp://127.0.0.1:%d/%s/%s" % (self.port, TOKEN, m.group(2))
        self.controls[self.local] = self.up.base
        return True

    # --- RTSP -----------------------------------------------------------------
    def send_up(self, entry):
        self.cseq += 1
        method, url, lines, body = entry["method"], entry["url"], entry["lines"], entry["body"]
        out = ["%s %s RTSP/1.0" % (method, url), "CSeq: %d" % self.cseq] + \
              [l for l in without(lines, "cseq", "authorization", "content-length")[1:]]
        auth = self.up.authorization(method, url)
        if auth:
            out.append("Authorization: " + auth)
        self.pending[self.cseq] = entry
        with self.lock:
            self.upsock.sendall(pack(out, body))

    def rtsp(self, reader, first):
        lines, body = first
        while True:
            if lines is None:
                frames = reader.frames()
                if frames:
                    with self.lock:
                        self.upsock.sendall(frames)
                    continue
                reader.fill()
                got = reader.message()
                lines, body = got if got else (None, b"")
                continue
            method, url, _ = (lines[0].split(" ") + ["", ""])[:3]
            cseq = header(lines, "cseq")
            if self.up is None:
                if not self.open(url) or self.up.scheme not in ("rtsp", "rtsps"):
                    self.reply(404, "Not Found", cseq)
                    return
                try:
                    self.connect_upstream()
                except ssl.SSLError:
                    self.reply(502, "Upstream TLS Failed", cseq)
                    return
                except OSError:
                    self.reply(504, "Camera Unavailable", cseq)
                    return
                threading.Thread(target=self.from_camera, daemon=True).start()
            target = "*" if url == "*" else self.controls.get(url)
            if target is None:
                self.reply(404, "Not Found", cseq)
                return
            transport = header(lines, "transport") or ""
            if method == "SETUP" and "/TCP" not in transport.upper():
                self.reply(461, "Unsupported Transport", cseq)
            else:
                self.send_up({"method": method, "url": target, "lines": lines,
                              "body": body, "cseq": cseq, "retried": False})
            got = reader.message()
            lines, body = got if got else (None, b"")

    def from_camera(self):
        reader = Reader(self.upsock)
        try:
            while True:
                frames = reader.frames()
                if frames:
                    self.client.sendall(frames)
                    continue
                if not reader.buf:
                    reader.fill()
                    continue
                got = reader.message()
                if got is None:
                    reader.fill()
                    continue
                lines, body = got
                if not lines[0].startswith("RTSP/"):
                    continue            # requests from the camera: not needed
                code = int((lines[0].split(" ") + ["0", "0"])[1] or 0)
                entry = self.pending.pop(int(header(lines, "cseq") or -1), None)
                if entry is None:
                    continue
                if code == 401 and not entry["retried"] and self.up.challenge(headers_all(lines, "www-authenticate")):
                    entry["retried"] = True
                    self.send_up(entry)
                    continue
                if 300 <= code < 400:
                    self.reply(502, "Upstream Redirect", entry["cseq"])
                    return
                out = [lines[0]]
                if entry["cseq"]:
                    out.append("CSeq: " + entry["cseq"])
                base = entry["url"]
                for name in ("content-base", "content-location"):
                    value = header(lines, name)
                    if value:
                        base = urljoin(entry["url"], value)
                        out.append(name + ": " + self.player_address(base))
                        break
                for line in without(lines, "cseq", "www-authenticate", "content-base", "content-location", "location")[1:]:
                    out.append(re.sub(r"rtsps?://\S+?(?=;seq=|;rtptime=|,\s*url=|\s|$)",
                                      lambda match: self.player_address(match[0]), line, flags=re.I))
                ctype = (header(lines, "content-type") or "").lower()
                if body and "sdp" in ctype:
                    body = self.player_sdp(body, base)
                self.client.sendall(pack(out, body))
        except (OSError, EOFError, ValueError):
            pass
        finally:
            self.close()

    # --- HTTP -----------------------------------------------------------------
    def http(self, lines):
        method, url, _ = (lines[0].split(" ") + ["", ""])[:3]
        if method != "GET" or not self.open("http://x" + url) or self.up.scheme not in ("http", "https"):
            self.client.sendall(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            return
        auth = None
        for attempt in range(2):
            try:
                self.connect_upstream()
            except ssl.SSLError:
                self.client.sendall(b"HTTP/1.0 502 Upstream TLS Failed\r\nContent-Length: 0\r\n\r\n")
                return
            except OSError:
                self.client.sendall(b"HTTP/1.0 504 Camera Unavailable\r\nContent-Length: 0\r\n\r\n")
                return
            self.client.settimeout(20)
            self.upsock.settimeout(5)
            req = ["GET %s HTTP/1.1" % self.up.path, "Host: " + self.up.hostport,
                   "User-Agent: OmaCam", "Accept: */*", "Connection: close"]
            if auth:
                req.append("Authorization: " + auth)
            self.upsock.sendall(pack(req))
            buf = bytearray()
            got = None
            while got is None:
                chunk = self.read_http()
                if not chunk:
                    return
                buf += chunk
                end = buf.find(b"\r\n\r\n")
                if end >= 0:
                    got = bytes(buf[:end]).decode("latin-1").split("\r\n")
                elif len(buf) > MAX_HEAD:
                    return
            code = int((got[0].split(" ") + ["0", "0"])[1] or 0)
            challenges = headers_all(got, "www-authenticate")
            if not self.up.tls:
                challenges = [value for value in challenges if value.lower().startswith("digest ")]
            if code == 401 and attempt == 0 and self.up.challenge(
                    challenges):
                auth = self.up.authorization("GET", self.up.path)
                self.upsock.close()
                continue
            if 300 <= code < 400:
                self.client.sendall(b"HTTP/1.0 502 Upstream Redirect\r\nContent-Length: 0\r\n\r\n")
                return
            head = without(got, "www-authenticate", "location", "content-location", "link", "refresh")
            self.client.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + buf[end + 4:])
            while True:
                chunk = self.read_http()
                if not chunk:
                    return
                self.client.sendall(chunk)

    def run(self):
        try:
            reader = Reader(self.client, time.monotonic() + HANDSHAKE_SECONDS)
            got = reader.message()
            if got is None:
                return
            reader.deadline = None
            self.client.settimeout(None)
            lines, body = got
            if lines[0].endswith("RTSP/1.0"):
                self.rtsp(reader, (lines, body))
            elif " HTTP/1." in lines[0]:
                self.http(lines)
        except (OSError, EOFError, ValueError):
            pass
        finally:
            end_handshake(self)
            self.close()


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(64)
    port = srv.getsockname()[1]
    threading.Thread(target=read_routes, daemon=True).start()
    print("ready %d %s" % (port, TOKEN), flush=True)
    while True:
        client, _ = srv.accept()
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        session = Session(client, port)
        begin_handshake(session)
        threading.Thread(target=session.run, daemon=True).start()


main()
