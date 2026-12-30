"""A stand-in for a UniFi gateway, with its own certificate, that records every request."""

import json
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "test-key-0123456789"
PATHS = {
    "/proxy/network/api/s/default/stat/device": "devices",
    "/proxy/network/api/s/default/stat/sta": "clients",
    "/proxy/network/api/s/default/rest/user": "known",
    "/proxy/network/api/s/default/rest/networkconf": "networks",
    "/proxy/network/v2/api/site/default/topology": "topology",
    "/proxy/network/v2/api/fingerprint_devices/0": "fingerprints",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        stand_in = self.server.stand_in
        stand_in.requests.append(
            (self.command, self.path, self.headers.get("X-API-KEY"))
        )
        name = PATHS.get(self.path)
        if self.headers.get("X-API-KEY") != KEY:
            status, body = 401, b"{}"
        elif name is None:
            status, body = 404, b"{}"
        else:
            status, body = 200, json.dumps(stand_in.wrapped(name)).encode()
        if name in stand_in.broken:
            status, body = stand_in.broken[name]
        time.sleep(stand_in.delay)
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_PUT = do_DELETE = do_PATCH = do_GET

    def log_message(self, *arguments):
        pass


class QuietServer(ThreadingHTTPServer):
    def handle_error(self, *arguments):
        pass


class StandIn:
    def __init__(self, answers, folder):
        self.answers, self.requests, self.broken, self.delay = answers, [], {}, 0
        certificate, key = folder / "certificate.pem", folder / "key.pem"
        command = (
            "openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=unifi.local"
        )
        subprocess.run(
            [*command.split(), "-keyout", key, "-out", certificate],
            check=True,
            capture_output=True,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        self.server = QuietServer(("127.0.0.1", 0), Handler)
        self.server.stand_in = self
        self.server.daemon_threads = True
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wrapped(self, name):
        answer = self.answers[name]
        return (
            {"meta": {"rc": "ok"}, "data": answer}
            if isinstance(answer, list)
            else answer
        )

    def close(self):
        self.server.shutdown()
        self.server.server_close()
