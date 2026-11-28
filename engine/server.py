"""Private HTTP interface for the offline simulation."""

import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from simulator import DeploymentStore, RequestError


REQUEST_PATH = re.compile(r"/deployments/([a-z0-9][a-z0-9-]{0,79})(/approve)?")
MAX_BODY_BYTES = 4096


def unique_fields(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


class SimulationServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], store: DeploymentStore):
        self.store = store
        super().__init__(address, SimulationHandler)

    def get_request(self):
        socket, address = super().get_request()
        socket.settimeout(10)
        return socket, address


class SimulationHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        # Raw request lines can contain token or credential values.
        return

    def do_GET(self):
        self.respond(self.get_action)

    def do_POST(self):
        self.respond(self.post_action)

    def get_action(self) -> dict:
        if self.path == "/health":
            return {"status": "ok", "mode": "simulation"}
        match = REQUEST_PATH.fullmatch(self.path)
        if match and not match[2]:
            return self.server.store.get(match[1])
        raise RequestError(404, "Route not found.")

    def post_action(self) -> dict:
        if self.path == "/deployments":
            return self.server.store.create(self.read_object())
        match = REQUEST_PATH.fullmatch(self.path)
        if match and match[2]:
            return self.server.store.approve(match[1], self.read_object())
        raise RequestError(404, "Route not found.")

    def read_object(self) -> dict:
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Expected application/json.")
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise RequestError(400, "Invalid request length.") from None
        if not 0 < size <= MAX_BODY_BYTES:
            raise RequestError(413, "Invalid request length.")
        try:
            data = json.loads(self.rfile.read(size), object_pairs_hook=unique_fields)
        except (ValueError, UnicodeError):
            raise RequestError(400, "Invalid JSON request.") from None
        if not isinstance(data, dict):
            raise RequestError(400, "Expected a JSON object.")
        return data

    def respond(self, action):
        try:
            body = action()
            status = 200
        except RequestError as exc:
            body = {"error": str(exc)}
            status = exc.status
        except Exception:
            logging.error("Simulation request failed.")
            body = {"error": "Simulation request failed."}
            status = 500
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    db_path = os.environ.get("DEPLOY_STUDIO_DB", "/data/deploy-studio.sqlite3")
    with SimulationServer(("0.0.0.0", 8080), DeploymentStore(db_path)) as server:
        server.serve_forever()
