"""Local API for an AI agent (pedalforge_bridge): the HTTP layer (token, Host, routes, the inbox's long poll) and
the routes on an offscreen window with no pedal: state, context, a tone checked and played as a preview, a
refused tone, versions, Usar/Descartar, and the assistant's button going to the inbox."""
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http import HTTPStatus
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import ai_tone, editor, i18n, live, settings, start  # noqa: E402
import pedalforge_bridge as bridge  # noqa: E402
from pedalforge_bridge import server  # noqa: E402
from pedalforge_bridge.server import HttpError  # noqa: E402

TOKEN = "t" * 43


def ans(name, fx):
    return {"name": name, "slots": [{"effect": f, "on": True, "knobs": [], "why": "w"} for f in fx], "summary": "s"}


class HttpTest(unittest.TestCase):
    def setUp(self):
        self.inbox = server.Inbox()

        def echo(body):
            return HTTPStatus.OK, {"got": body}

        def conflict(body):
            raise HttpError(HTTPStatus.CONFLICT, "no patch open")

        self.srv = server.make_server(0, TOKEN, {("POST", "/echo"): echo, ("GET", "/busy"): conflict}, self.inbox)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, body=None, token=TOKEN, host=None):
        data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        if token:
            r.add_header("Authorization", f"Bearer {token}")
        if host:
            r.add_header("Host", host)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def test_token(self):
        self.assertEqual(self.req("POST", "/echo", {"a": 1}, token=None)[0], 401)
        self.assertEqual(self.req("POST", "/echo", {"a": 1}, token="wrong")[0], 401)
        self.assertEqual(self.req("POST", "/echo", {"a": 1}), (200, {"got": {"a": 1}}))

    def test_host(self):
        self.assertEqual(self.req("POST", "/echo", {}, host="evil.example:80")[0], 403)
        self.assertEqual(self.req("POST", "/echo", {}, host=f"localhost:{self.port}")[0], 200)

    def test_errors(self):
        self.assertEqual(self.req("GET", "/nothing")[0], 404)
        self.assertEqual(self.req("GET", "/busy"), (409, {"error": "no patch open"}))
        self.assertEqual(self.req("POST", "/echo", b"{not json")[0], 400)
        self.assertEqual(self.req("POST", "/echo", [1, 2])[0], 400)

    def test_inbox(self):
        self.assertEqual(self.req("GET", "/request"), (204, None))
        threading.Timer(0.2, lambda: self.inbox.post("first", "blues", request="blues")).start()
        status, msg = self.req("GET", "/request?wait=3")
        self.assertEqual((status, msg["id"], msg["kind"], msg["text"]), (200, 1, "first", "blues"))
        self.assertEqual(self.req("GET", "/request?wait=x")[0], 400)


class ConfigTest(unittest.TestCase):
    def test_token_made_once_and_private(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "bridge.json"
            a = server.read_config(path)
            self.assertEqual((a["enabled"], a["port"]), (False, server.DEFAULT_PORT))
            self.assertGreaterEqual(len(a["token"]), 32)
            self.assertEqual(server.read_config(path)["token"], a["token"])
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


class RoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = (settings.save, live.Live.connect, start.StartScreen.detect, editor.EditorPage.connect_pedal)
        settings.save = lambda cfg: None
        live.Live.connect = lambda self: None
        start.StartScreen.detect = lambda self: None
        editor.EditorPage.connect_pedal = lambda self: None
        cls.app = QApplication.instance() or QApplication(sys.argv)
        i18n.set_lang("pt")
        from app.window import MainWindow
        cls.win = MainWindow()
        cls.win.cfg["pedal"] = "g3"
        cls.b = bridge.Bridge()
        cls.b.win = cls.win

    @classmethod
    def tearDownClass(cls):
        (settings.save, live.Live.connect, start.StartScreen.detect, editor.EditorPage.connect_pedal) = cls.saved

    def setUp(self):
        self.ed = self.win.editor_page
        p = ai_tone.blank_patch(self.ed.spec)
        p.name = "ORIGINAL"
        self.ed.patch, self.ed.program = p, 3
        self.ed._refresh_all()
        self.win.cfg["ai_tip_alert"] = False

    def tearDown(self):
        self.ed.ai._drop()
        self.ed.btn_ai.setChecked(False)

    def route(self, name, body=None):
        return bridge.ROUTES[name](self.b, body or {})

    def tone(self, body):
        status, out = self.route(("POST", "/tone"), body)
        self.app.processEvents()                                  # the version is added just after the reply
        return status, out

    def test_state_and_context(self):
        status, s = self.route(("GET", "/state"))
        self.assertEqual((status, s["pedal"], s["program"], s["patch"]["name"], s["previewing"]),
                         (200, "g3", 3, "ORIGINAL", False))
        json.dumps(s)
        status, c = self.route(("GET", "/context"))
        self.assertEqual(status, 200)
        self.assertIn("T Scream", json.dumps(c["answer_schema"]))
        self.assertTrue(c["system_prompt"])

    def test_no_patch(self):
        self.ed.patch = None
        with self.assertRaises(HttpError) as e:
            self.route(("GET", "/context"))
        self.assertEqual(e.exception.status, 409)

    def test_tone_versions_use(self):
        status, out = self.tone({"answer": ans("B1", ["T Scream", "US BLUES"]), "request": "blues"})
        self.assertEqual((status, out["ok"], out["version"]), (200, True, 1))
        self.assertFalse(self.ed.ai.isHidden())
        self.assertEqual((self.ed.patch.name, self.ed.ai.request.toPlainText()), ("B1", "blues"))
        status, out = self.tone({"answer": json.dumps(ans("B2", ["T Scream", "MS 1959"]))})
        self.assertEqual((status, out["version"], self.ed.patch.name), (200, 2, "B2"))
        self.assertEqual(self.route(("POST", "/version"), {"n": 1})[0], 200)
        self.assertEqual(self.ed.patch.name, "B1")
        with self.assertRaises(HttpError):
            self.route(("POST", "/version"), {"n": 3})
        self.assertEqual(self.route(("POST", "/use"))[0], 200)
        self.assertEqual((self.ed.patch.name, self.ed.ai.original), ("B1", None))
        with self.assertRaises(HttpError):
            self.route(("POST", "/drop"))                         # nothing to discard any more

    def test_new_tone_starts_over_and_drop(self):
        self.tone({"answer": ans("C1", ["T Scream"])})
        status, out = self.tone({"answer": ans("D1", ["US BLUES"]), "new": True})
        self.assertEqual((out["version"], len(self.ed.ai.versions)), (1, 1))
        self.assertEqual(self.route(("POST", "/drop"))[0], 200)
        self.assertEqual(self.ed.patch.name, "ORIGINAL")

    def test_refused_tone(self):
        status, out = self.tone({"answer": ans("X", ["Nope"])})
        self.assertEqual((status, out["ok"]), (422, False))
        self.assertTrue(out["errors"])
        self.assertEqual(self.ed.patch.name, "ORIGINAL")
        with self.assertRaises(HttpError) as e:
            self.tone({"answer": "no json here"})
        self.assertEqual(e.exception.status, 422)

    def test_over_http_on_the_main_thread(self):
        """A request on the server's thread runs on the main thread (_Invoker) while the window's loop spins."""
        b = bridge.Bridge()
        b.win, b.cfg = self.win, {"enabled": True, "port": 0, "token": TOKEN}
        self.assertTrue(b.start())
        try:
            got = {}

            def client():
                r = urllib.request.Request(b.address + "/tone", method="POST",
                                           data=json.dumps({"answer": ans("H1", ["T Scream"])}).encode(),
                                           headers={"Authorization": f"Bearer {TOKEN}"})
                with urllib.request.urlopen(r, timeout=10) as resp:
                    got["out"] = json.loads(resp.read())

            th = threading.Thread(target=client)
            th.start()
            while th.is_alive():
                self.app.processEvents()
                th.join(0.01)
            self.app.processEvents()
            self.assertEqual((got["out"]["ok"], self.ed.patch.name), (True, "H1"))
        finally:
            b.stop()
        self.assertFalse(b.running)

    def test_button_goes_to_inbox(self):
        sender, inbox = bridge.Sender(), bridge.BRIDGE.inbox
        while inbox.get(0):
            pass
        self.ed.btn_ai.setChecked(True)
        self.ed.ai.request.setPlainText("funk limpo")
        sender.first(self.ed.ai)
        msg = inbox.get(0)
        self.assertEqual((msg["kind"], msg["request"]), ("first", "funk limpo"))
        self.assertIn("funk limpo", msg["text"])
        sender.correct(self.ed.ai, "", "", ["bad effect"])
        self.assertEqual(inbox.get(0)["errors"], ["bad effect"])


if __name__ == "__main__":
    unittest.main()
