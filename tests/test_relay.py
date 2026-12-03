from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest


RELAY = Path(__file__).resolve().parents[1] / "relay.py"


class FixtureCamera(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/basic":
            self.server.saw_login |= self.headers.get("Authorization") is not None
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="fixture"')
            self.end_headers()
        elif self.path == "/stall":
            self.send_response(200)
            self.end_headers()
            self.connection.settimeout(4)
            try:
                if not self.connection.recv(1):
                    self.server.upstream_closed.set()
            except TimeoutError:
                pass
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/live?token=fixture")
            self.end_headers()
        elif self.path == "/live?token=fixture":
            self.send_response(200)
            self.send_header("Content-Location", self.path)
            self.end_headers()
            self.wfile.write(b"camera data")
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


class HttpRelay(unittest.TestCase):
    def test_upstream_addresses_stay_in_the_relay(self):
        with HTTPServer(("127.0.0.1", 0), FixtureCamera) as camera:
            camera.saw_login = False
            camera.upstream_closed = threading.Event()
            thread = threading.Thread(target=camera.serve_forever)
            thread.start()
            try:
                self.check_routes(camera)
            finally:
                camera.shutdown()
                thread.join()

    def check_routes(self, camera):
        with subprocess.Popen([sys.executable, "-I", RELAY], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as relay:
            try:
                _, port, token = relay.stdout.readline().split()
                for status, path, body in (
                    (200, "/live?token=fixture", b"camera data"),
                    (502, "/redirect", b""),
                    (401, "/basic", b""),
                ):
                    route = {"id": f"test-{status}", "url": f"http://fixture:dummy@127.0.0.1:{camera.server_port}{path}"}
                    relay.stdin.write(json.dumps(route) + "\n")
                    relay.stdin.flush()
                    player = HTTPConnection("127.0.0.1", int(port), timeout=5)
                    try:
                        player.request("GET", f"/{token}/{route['id']}")
                        response = player.getresponse()
                        self.assertEqual(response.status, status)
                        self.assertIsNone(response.getheader("Location"))
                        self.assertIsNone(response.getheader("Content-Location"))
                        self.assertEqual(response.read(), body)
                    finally:
                        player.close()
                self.assertFalse(camera.saw_login)

                route = {"id": "stalled", "url": f"http://127.0.0.1:{camera.server_port}/stall"}
                relay.stdin.write(json.dumps(route) + "\n")
                relay.stdin.flush()
                player = HTTPConnection("127.0.0.1", int(port), timeout=5)
                try:
                    player.request("GET", f"/{token}/stalled")
                    response = player.getresponse()
                    self.assertEqual(response.status, 200)
                    relay.stdin.write('{"id":"stalled"}\n')
                    relay.stdin.flush()
                    self.assertEqual(response.read(), b"")
                    self.assertTrue(camera.upstream_closed.wait(2))
                    player.request("GET", f"/{token}/stalled")
                    self.assertEqual(player.getresponse().status, 404)
                finally:
                    player.close()
            finally:
                relay.terminate()
