"""The bridge's HTTP side (no Qt): the config file, the token check, the routes and the message queue.

Every route but /request runs on the app's main thread through `call` (the Qt side gives it); /request only
waits on the queue, so a long poll does not hold the window up."""
import hmac
import json
import logging
import os
import queue
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_PORT = 47615
MAX_BODY = 1 << 20
MAX_WAIT = 300               # seconds a GET /request may wait for a message


class HttpError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.body = status, {"error": message, **extra}


# ---------------------------------------------------------------- config
def read_config(path):
    """{enabled, port, token} from bridge.json; a token is made the first time."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    cfg = {"enabled": bool(d.get("enabled", False)),
           "port": d.get("port") if isinstance(d.get("port"), int) else DEFAULT_PORT,
           "token": d.get("token") if isinstance(d.get("token"), str) and len(d["token"]) >= 32 else ""}
    if not cfg["token"]:
        cfg["token"] = secrets.token_urlsafe(32)
        write_config(path, cfg)
    return cfg


def write_config(path, cfg):
    """bridge.json, readable by this user only (it holds the token)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    os.chmod(path, 0o600)


# ---------------------------------------------------------------- messages from the app's assistant
class Inbox:
    """What the app's "Gerar timbre" (and its adjustments) sends to the agent, in order."""

    def __init__(self):
        self.q = queue.Queue()
        self.next_id = 1
        self.lock = threading.Lock()

    def post(self, kind, text, **extra):
        with self.lock:
            msg = {"id": self.next_id, "kind": kind, "text": text, **extra}
            self.next_id += 1
        self.q.put(msg)
        return msg

    def get(self, wait):
        try:
            return self.q.get(timeout=wait) if wait > 0 else self.q.get_nowait()
        except queue.Empty:
            return None

    def waiting(self):
        return self.q.qsize()


# ---------------------------------------------------------------- HTTP
def make_server(port, token, routes, inbox):
    """A server on 127.0.0.1:port. routes: {(method, path): fn(body) -> (status, dict)}, run as they come
    (the Qt side wraps them to run on the main thread). Port 0 takes a free one (tests)."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "PedalForgeBridge"

        def log_message(self, fmt, *args):
            log.debug("bridge: " + fmt, *args)

        def _send(self, status, body=None):
            data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _check(self):
            # Host: only this computer's names (a web page cannot reach it through DNS rebinding)
            bound = self.server.server_address[1]
            if self.headers.get("Host", "") not in (f"127.0.0.1:{bound}", f"localhost:{bound}"):
                raise HttpError(HTTPStatus.FORBIDDEN, "bad host")
            auth = self.headers.get("Authorization", "")
            given = auth[7:] if auth.startswith("Bearer ") else ""
            if not hmac.compare_digest(given.encode(), token.encode()):
                raise HttpError(HTTPStatus.UNAUTHORIZED, "missing or wrong token (see bridge.json)")

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise HttpError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body too large")
            if not n:
                return {}
            try:
                d = json.loads(self.rfile.read(n).decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as e:
                raise HttpError(HTTPStatus.BAD_REQUEST, f"the body is not JSON: {e}")
            if not isinstance(d, dict):
                raise HttpError(HTTPStatus.BAD_REQUEST, "the body must be a JSON object")
            return d

        def _handle(self, method):
            try:
                self._check()
                path, _, query = self.path.partition("?")
                if method == "GET" and path == "/request":
                    params = dict(p.partition("=")[::2] for p in query.split("&") if p)
                    try:
                        wait = min(MAX_WAIT, max(0.0, float(params.get("wait") or 0)))
                    except ValueError:
                        raise HttpError(HTTPStatus.BAD_REQUEST, "wait must be a number of seconds")
                    msg = inbox.get(wait)
                    self._send(HTTPStatus.OK, msg) if msg else self._send(HTTPStatus.NO_CONTENT)
                    return
                fn = routes.get((method, path))
                if fn is None:
                    raise HttpError(HTTPStatus.NOT_FOUND, f"no route {method} {path}")
                status, body = fn(self._body() if method == "POST" else {})
                self._send(status, body)
            except HttpError as e:
                self._send(e.status, e.body)
            except Exception as e:                                   # noqa: BLE001
                log.exception("bridge: %s %s failed", method, self.path)
                self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(e).__name__}: {e}"})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    return srv
