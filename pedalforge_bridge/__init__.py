"""PedalForge bridge: a local HTTP API for an AI agent running on this computer (e.g. Claude Code).

Off by default (Configurações > API local). When on, the app listens on 127.0.0.1 only, and every request must
carry the token kept in <settings folder>/bridge.json (readable by this user only) as
"Authorization: Bearer <token>". The agent can do what the tone assistant does: read the open patch and the
pedal's catalogue, propose a tone (checked by the app, played as a preview), adjust it, keep or discard it.
Saving to the pedal stays a click of the player's.

While it is on, the assistant's own button also goes to the agent: the request waits in GET /request, and the
agent answers it with POST /tone.

    GET  /state             the pedal, the open patch, the preview and its versions, the player's gear
    GET  /context           the assistant's system prompt and answer schema for this pedal
    GET  /request?wait=s    the next message from the app's assistant (204 when none came within s seconds)
    POST /tone              {"answer": <patch JSON>, "request"?: text, "new"?: true}: checked, then played as a
                            new version of the tone being previewed (a new tone when none is, or with "new");
                            422 with the errors when the pedal cannot take it
    POST /version           {"n": k}: plays version k again
    POST /use | /drop       Usar este timbre | Descartar
"""
import json
import threading
from concurrent.futures import Future
from http import HTTPStatus

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QCheckBox

from app import ai_tone, settings
from app.i18n import t

from . import server
from .server import HttpError

CALL_TIMEOUT = 30


class _Invoker(QObject):
    """Runs a function on the main thread for the HTTP threads (the window may only be touched from there)."""
    job = Signal(object)

    def __init__(self):
        super().__init__()
        self.job.connect(self._run)

    @Slot(object)
    def _run(self, job):
        fn, fut = job
        if not fut.set_running_or_notify_cancel():
            return
        try:
            fut.set_result(fn())
        except BaseException as e:                                  # noqa: BLE001
            fut.set_exception(e)


class Bridge:
    def __init__(self):
        self.win = None
        self.cfg = None
        self.srv = None
        self.error = ""
        self.inbox = server.Inbox()
        self.invoker = None

    @property
    def path(self):
        return settings.DIR / "bridge.json"

    def config(self):
        if self.cfg is None:
            self.cfg = server.read_config(self.path)
        return self.cfg

    @property
    def running(self):
        return self.srv is not None

    @property
    def address(self):
        return f"http://127.0.0.1:{self.srv.server_address[1]}" if self.srv else ""

    # ------------------------------------------------------------ on and off
    def start(self):
        if self.srv is not None:
            return True
        cfg = self.config()
        if self.invoker is None:
            self.invoker = _Invoker()
        routes = {key: self._on_main(fn) for key, fn in ROUTES.items()}
        try:
            self.srv = server.make_server(cfg["port"], cfg["token"], routes, self.inbox)
        except OSError as e:
            self.error = str(e)
            return False
        self.error = ""
        threading.Thread(target=self.srv.serve_forever, name="pedalforge-bridge", daemon=True).start()
        return True

    def stop(self):
        if self.srv is not None:
            self.srv.shutdown()
            self.srv.server_close()
            self.srv = None

    def set_enabled(self, on):
        cfg = self.config()
        cfg["enabled"] = bool(on)
        server.write_config(self.path, cfg)
        if on:
            self.start()
        else:
            self.stop()
        self.refresh_button()

    def refresh_button(self):
        ed = self.editor()
        if ed is not None:
            ed.ai.refresh_mode()

    # ------------------------------------------------------------ the main thread
    def _on_main(self, fn):
        return lambda body: self.call(lambda: fn(self, body))

    def call(self, fn):
        if QApplication.instance() is None or threading.current_thread() is threading.main_thread():
            return fn()
        fut = Future()
        self.invoker.job.emit((fn, fut))
        return fut.result(timeout=CALL_TIMEOUT)

    def editor(self):
        return getattr(self.win, "editor_page", None) if self.win is not None else None


BRIDGE = Bridge()


# ---------------------------------------------------------------- routes (main thread)
def _need_patch(b):
    ed = b.editor()
    if ed is None or ed.patch is None:
        raise HttpError(HTTPStatus.CONFLICT, "no patch open: connect the pedal and open the editor")
    return ed


def r_state(b, _body):
    ed = b.editor()
    if ed is None:
        return HTTPStatus.OK, {"ready": False}
    p = ed.ai
    out = {"ready": True, "pedal": ed.spec.pedal, "connected": bool(ed.live.is_connected),
           "live_edit": bool(ed.playing), "program": ed.program, "panel_open": not p.isHidden(),
           "previewing": p.original is not None, "versions": len(p.versions),
           "current_version": p.current + 1 if p.versions else 0, "request": p.request.toPlainText(),
           "setup": p.setup().to_cfg(), "waiting_messages": b.inbox.waiting()}
    if ed.patch is not None:
        ctx = ed.ai_context()
        out["dsp_limit"] = ctx.dsp_limit
        out["patch"] = ai_tone.describe_patch(ed.patch, ctx)
        if p.original is not None:
            out["original"] = ai_tone.describe_patch(p.original, ctx)
    return HTTPStatus.OK, out


def r_context(b, _body):
    ctx = _need_patch(b).ai_context()
    return HTTPStatus.OK, {"system_prompt": ai_tone.system_prompt(ctx), "answer_schema": ai_tone.answer_schema(ctx),
                           "dsp_limit": ctx.dsp_limit}


def r_tone(b, body):
    ed = _need_patch(b)
    panel = ed.ai
    answer = body.get("answer")
    if answer is None:
        raise HttpError(HTTPStatus.BAD_REQUEST, "answer is missing")
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    try:
        parsed = ai_tone.parse_answer(text)
    except ai_tone.AnswerError as e:
        raise HttpError(HTTPStatus.UNPROCESSABLE_ENTITY, f"no tone in the answer: {e}")
    ctx = ed.ai_context()
    checked = ai_tone.check(parsed, ctx, panel.setup())
    if not checked.ok:
        return HTTPStatus.UNPROCESSABLE_ENTITY, {"ok": False, "errors": checked.errors, "warnings": checked.warnings}
    if panel.isHidden():
        ed.btn_ai.setChecked(True)                          # opens the panel
    request = body.get("request")
    if isinstance(request, str) and request.strip():
        panel.request.setPlainText(request.strip())
    if body.get("new") or panel.original is None:         # no preview playing: a tone of its own
        panel._new_tone()
    n = len(panel.versions) + 1
    QTimer.singleShot(0, lambda: panel._add_version(checked))   # its NAM/IR tip may open a dialog: after replying
    panel.status.setText(t(f"Timbre do agente de IA tocando (v{n}).", f"The AI agent's tone is playing (v{n})."))
    return HTTPStatus.OK, {"ok": True, "version": n, "name": checked.name, "dsp": checked.dsp,
                           "dsp_limit": ctx.dsp_limit, "summary": checked.summary, "why": checked.why,
                           "warnings": checked.warnings, "rig_tip": checked.rig_tip}


def r_version(b, body):
    panel = _need_patch(b).ai
    n = body.get("n")
    if not isinstance(n, int) or not 1 <= n <= len(panel.versions):
        raise HttpError(HTTPStatus.BAD_REQUEST, f"n must be a version from 1 to {len(panel.versions)}")
    panel._pick_version(n - 1)
    return HTTPStatus.OK, {"ok": True, "version": n}


def r_use(b, _body):
    panel = _need_patch(b).ai
    if panel.original is None:
        raise HttpError(HTTPStatus.CONFLICT, "no preview playing")
    panel._use()
    return HTTPStatus.OK, {"ok": True}


def r_drop(b, _body):
    panel = _need_patch(b).ai
    if panel.original is None:
        raise HttpError(HTTPStatus.CONFLICT, "no preview playing")
    panel._drop()
    return HTTPStatus.OK, {"ok": True}


ROUTES = {("GET", "/state"): r_state, ("GET", "/context"): r_context, ("POST", "/tone"): r_tone,
          ("POST", "/version"): r_version, ("POST", "/use"): r_use, ("POST", "/drop"): r_drop}


# ---------------------------------------------------------------- the assistant's button
class Sender:
    """While the bridge is on, the assistant's messages go to the agent's inbox (see ai_panel.PasteSender)."""

    def available(self, panel):
        return BRIDGE.running

    def button(self):
        return (t("Enviar ao agente", "Send to the agent"),
                t("Manda o pedido para o agente de IA deste computador pela API local (Configurações › API local). "
                  "O timbre aparece aqui quando ele responder.",
                  "Sends the request to the AI agent on this computer through the local API (Settings › Local API). "
                  "The tone shows up here when it answers."))

    def first(self, panel):
        BRIDGE.inbox.post("first", panel.first_text(), request=panel.request.toPlainText())
        panel.status.setText(t("Pedido enviado ao agente de IA. O timbre aparece aqui quando ele responder.",
                               "Request sent to the AI agent. The tone shows up here when it answers."))

    def follow_up(self, panel, text, intro):
        BRIDGE.inbox.post("adjust", text, version=panel.current + 1)
        panel.status.setText(t("Ajuste enviado ao agente de IA.", "Adjustment sent to the AI agent."))

    def correct(self, panel, title, why, errors):
        BRIDGE.inbox.post("correct", ai_tone.repair_message(errors), errors=list(errors))
        panel.status.setText(t("A resposta tinha problemas: o agente de IA recebeu o pedido de correção.",
                               "The answer had problems: the AI agent got the correction request."))


SENDER = Sender()


# ---------------------------------------------------------------- Configurações
def card(page):
    from app.editor import label
    BRIDGE.win = page.win
    f, v = page._card(t("API local (agente de IA)", "Local API (AI agent)"),
                      t("Deixa um agente de IA deste computador (como o Claude Code) ler o patch aberto e propor timbres, "
                        "que tocam como prévia no assistente. Gravar no pedal continua sendo com você. Só aceita "
                        "conexões deste computador, com a chave guardada em bridge.json.",
                        "Lets an AI agent on this computer (such as Claude Code) read the open patch and propose tones, "
                        "which play as a preview in the assistant. Saving to the pedal stays with you. It only takes "
                        "connections from this computer, with the key kept in bridge.json."))
    box = QCheckBox(t("Ligar a API local", "Turn the local API on"))
    info = label("", "faint", wrap=True)
    info.setTextInteractionFlags(Qt.TextSelectableByMouse)

    def show():
        if BRIDGE.running:
            info.setText(t(f"Ouvindo em {BRIDGE.address} · chave em {BRIDGE.path}",
                           f"Listening on {BRIDGE.address} · key in {BRIDGE.path}"))
        elif BRIDGE.error:
            info.setText(t(f"Não foi possível abrir a porta: {BRIDGE.error}", f"Could not open the port: {BRIDGE.error}"))
        else:
            info.setText(t("Desligada.", "Off."))

    def toggled(on):
        BRIDGE.set_enabled(on)
        show()

    on = BRIDGE.config()["enabled"]
    if on:
        BRIDGE.start()
    box.setChecked(on)
    box.toggled.connect(toggled)
    show()
    BRIDGE.refresh_button()
    v.addWidget(box)
    v.addWidget(info)
    return f


def register(ext):
    ext.set_tone_sender(SENDER)
    ext.add_settings_card(t("API local", "Local API"), card)
