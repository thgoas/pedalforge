"""Firmware page, as in the mockup (Firmware.dc.html).

Left: what goes in the image (CabIR, NAM capture, IR in place of a CAB) and its base.
Centre: CabIR's IRs as cards (position, display preview, name lines, taps, options) with the
response graph opening under the card; the space bar on top. Or the NAM page, or the CAB swap.
Right: "Gravar na pedaleira" in 3 steps, over USB or with Zoom's updater.
The work is done by loader/core.py, update.py and zoom_usb.py."""
import hashlib
import shutil
import sys
import time
import webbrowser
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, QRegularExpression, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLayout, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                               QRadioButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import device, fitpool, settings, theme, tone3000  # noqa: F401  (device puts loader/ on sys.path)
from .i18n import num, t
from .plot import ResponsePlot
from .widgets import Task

import core                                                   # noqa: E402
import pedals                                                 # noqa: E402
import zoom_usb                                               # noqa: E402

PEDALS = {p.id: p for p in pedals.PEDALS}
CHANNELS = [("left", t("Esquerdo", "Left")), ("right", t("Direito", "Right")), ("average", t("Média dos dois", "Average of both"))]
NAME_CHARS = QRegularExpression(r'[ !#-\[\]-~]*')             # printable ASCII without " and \
COLORS = ["#f2b24c", "#e0803a", "#4fa3d9", "#7fbf6a", "#b98be0"]
SHOWN_TAPS = [1024, 512, 256]                                 # as in the mockup (768 shows only if an IR uses it)
REPO_DOCS = "https://github.com/jrgomessep/pedalforge/blob/main"


def label(text="", name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


class ElideLabel(QLabel):
    """A one-line label that may get narrower than its text: it ends in "…" and the whole
    text goes to the tooltip, so a long .wav name doesn't push the row's buttons to a new line."""

    def __init__(self, name=None):
        super().__init__()
        self.full = ""
        if name:
            self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(40)

    def setText(self, text):
        self.full = text
        self._elide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        shown = self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, max(10, self.width()))
        super().setText(shown)
        self.setToolTip(self.full if shown != self.full else "")


def restyle(w, name):
    w.setObjectName(name)
    w.style().unpolish(w)
    w.style().polish(w)


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)


def br(text):
    """Decimal comma, as in Portuguese."""
    import re
    return re.sub(r"(\d)\.(\d)", r"\1,\2", text)


def short_path(p, n=46):
    p = str(p)
    return p if len(p) <= n else "…" + p[-(n - 1):]


def thousands(n):
    return num(n, 0)


def frame(name, margins=(16, 14, 16, 14), spacing=10, horizontal=False):
    f = QFrame()
    f.setObjectName(name)
    lay = (QHBoxLayout if horizontal else QVBoxLayout)(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


class SpaceBar(QWidget):
    """The space in the new section: code/filters/names/art in grey, then one colour per IR."""

    def __init__(self):
        super().__init__()
        self.parts = []                   # [(bytes, colour, tooltip)]
        self.limit = 1
        self.setFixedHeight(14)

    def set_parts(self, parts, limit):
        self.parts, self.limit = parts, max(1, limit)
        self.setToolTip("\n".join(t for _, _, t in parts))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#23252b"))
        p.drawRoundedRect(r, 6, 6)
        p.setClipRect(r)
        x = 0.0
        over = sum(b for b, _, _ in self.parts) > self.limit
        for k, (b, colour, _) in enumerate(self.parts):
            w = r.width() * b / self.limit
            p.setBrush(QColor(theme.ERROR if over and k else colour))
            p.drawRect(QRectF(x, 0, w, r.height()))
            if k:
                p.setBrush(QColor("#23252b"))
                p.drawRect(QRectF(x, 0, 2, r.height()))
            x += w


class Lcd(QLabel):
    """The pedal's display with the IR's 3 lines."""

    def __init__(self):
        super().__init__()
        self.setObjectName("lcd")
        self.setFixedSize(92, 64)
        self.setAlignment(Qt.AlignCenter)

    def set_lines(self, lines):
        self.setText("\n".join(x or " " for x in lines))


class FlexWrap(QLayout):
    """A CSS flex-wrap row, as in the mockup: items keep their width and go to the next line
    when they don't fit; the free width of a line goes to its items with grow > 0; each item
    is centred vertically in its line."""

    def __init__(self, parent=None, gap=16, vgap=10):
        super().__init__(parent)
        self.items, self.grows = [], []
        self.gap, self.vgap = gap, vgap
        self.setContentsMargins(0, 0, 0, 0)

    def add(self, w, grow=0):
        self.addWidget(w)
        self.grows[-1] = grow

    def addItem(self, item):
        self.items.append(item)
        self.grows.append(0)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        if 0 <= i < len(self.items):
            self.grows.pop(i)
            return self.items.pop(i)
        return None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._place(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._place(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        w = max((self._basis(it, g) for it, g in zip(self.items, self.grows) if not it.isEmpty()), default=0)
        return QSize(w, self.heightForWidth(w))

    @staticmethod
    def _basis(item, grow):
        return item.minimumSize().width() if grow else item.sizeHint().width()

    def _place(self, rect, test):
        lines, cur, used = [], [], 0
        for it, g in zip(self.items, self.grows):
            if it.isEmpty():
                continue
            w = self._basis(it, g)
            if cur and used + self.gap + w > rect.width():
                lines.append(cur)
                cur, used = [], 0
            used += (self.gap if cur else 0) + w
            cur.append((it, w, g))
        if cur:
            lines.append(cur)
        y = rect.y()
        for k, line in enumerate(lines):
            h = max(it.sizeHint().height() for it, _, _ in line)
            free = rect.width() - sum(w for _, w, _ in line) - self.gap * (len(line) - 1)
            grow = sum(g for _, _, g in line)
            x = rect.x()
            for it, w, g in line:
                w += free * g // grow if grow and free > 0 else 0
                ih = min(h, it.sizeHint().height())
                if not test:
                    it.setGeometry(QRect(x, y + (h - ih) // 2, w, ih))
                x += w + self.gap
            y += h + (self.vgap if k < len(lines) - 1 else 0)
        return y - rect.y()


def graph_icon(colour=None):
    """The little response-curve icon of the mockup's "Gráfico" button."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(colour or theme.TEXT), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPoint(4, 4), QPoint(4, 28), QPoint(28, 28)])
    path = QPainterPath(QPoint(8, 20))
    path.cubicTo(11, 11, 14, 8, 17, 14)
    path.cubicTo(20, 20, 23, 19, 26, 9)
    p.drawPath(path)
    p.end()
    return QIcon(pm)


G3_LIMITS = {False: 210, True: 260}           # the G3's DSP limit: original (300 MHz) / unlocked (372 MHz)


def g3_nam_option_text(key, boost):
    """The G3's NAM option button: its cost and the DSP left for the other effects, in the processing mode
    the G3 runs (the other mode in brackets)."""
    cost = core.nam_cost(key)
    room = {b: round(G3_LIMITS[b] - cost) for b in (False, True)}
    title = t("Completa", "Full") if key == "full" else t("Econômica", "Economy")
    sound = (t("Som fiel da captura (44,1 kHz).", "The capture's own sound (44.1 kHz).") if key == "full" else
             t("A rede em meia taxa: som mais escuro (os agudos acima de 4 kHz caem).",
               "The network at half rate: darker (highs above 4 kHz drop)."))
    fits = {28: t("um efeito leve (delay, reverb Spring, chorus ou gate)", "one light effect (delay, Spring reverb, chorus or gate)"),
            62: t("um drive e mais 2 ou 3 efeitos", "a drive and 2 or 3 more effects"),
            78: t("um drive e mais 2 efeitos leves", "a drive and 2 more light effects"),
            112: t("um drive e mais 4 ou 5 efeitos", "a drive and 4 or 5 more effects")}
    now, other = room[boost], room[not boost]
    what = fits.get(now, "")
    line = (t(f"Sobram {now} de DSP", f"{now} of DSP left") + (f": {what}" if what else "") + ". "
            + (t(f"(No processamento original: {other}.)", f"(With the original processing: {other}.)") if boost else
               t(f"(Com o processamento liberado: {other}.)", f"(With the unlocked processing: {other}.)")))
    return f"{title} · {t('custo', 'cost')} {cost:.0f}\n{sound}\n{line}"


T3K_DIR = Path(__file__).parent / "assets" / "tone3000"


def t3k_credit_label():
    """A line under a file that came from TONE3000: tone, creator (links) and license."""
    lab = QLabel()
    lab.setObjectName("faint")
    lab.setTextFormat(Qt.RichText)
    lab.setOpenExternalLinks(True)
    lab.setWordWrap(True)
    lab.hide()
    return lab


def set_t3k_credit(lab, path):
    info = tone3000.credit(path)
    lab.setText(tone3000.credit_text(info) if info else "")
    lab.setVisible(bool(info))


def bring_to_front(win):
    """PedalForge back in front after the browser (TONE3000): Windows only lets the foreground app hand the
    focus over, so the input of the window in front is borrowed for a moment (AttachThreadInput)."""
    if win is None:
        return
    if win.isMinimized():
        win.showNormal()
    win.raise_()
    win.activateWindow()
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = int(win.winId())
        fg = user32.GetForegroundWindow()
        if not fg or fg == hwnd:
            return
        theirs = user32.GetWindowThreadProcessId(fg, None)
        ours = kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(ours, theirs, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            user32.AttachThreadInput(ours, theirs, False)
    except (OSError, AttributeError, ValueError):
        pass


def t3k_button(text, tip):
    """A "Procurar no TONE3000" button with TONE3000's compact T3K mark."""
    b = QPushButton(text)
    b.setIcon(QIcon(str(T3K_DIR / "t3k_logo.png")))
    b.setIconSize(QSize(30, 10))
    b.setToolTip(tip)
    return b


def powered_by_t3k(button=None, library=None):
    """The "Procurar no TONE3000" button, then "Powered by TONE3000" with the full logo and a link to
    tone3000.com (TONE3000's API terms)."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    if button is not None:
        h.addWidget(button)
    if library is not None:
        h.addWidget(library)
    if button is not None or library is not None:
        h.addSpacing(8)
    txt = QLabel(f"<a href='{tone3000.SITE}' style='color:{theme.TEXT3}; text-decoration:none'>Powered by</a>")
    txt.setTextFormat(Qt.RichText)
    txt.setOpenExternalLinks(True)
    h.addWidget(txt)
    logo = QLabel()
    pix = QPixmap(str(T3K_DIR / "tone3000_logo.png"))
    if not pix.isNull():
        logo.setPixmap(pix.scaledToHeight(14, Qt.SmoothTransformation))
    logo.setCursor(Qt.PointingHandCursor)
    logo.setToolTip(tone3000.SITE)
    logo.mousePressEvent = lambda e: webbrowser.open(tone3000.SITE)
    h.addWidget(logo)
    h.addStretch(1)
    return w


class IRCard(QFrame):
    """One IR of the bank, as a card. The graph panel opens under it."""

    def __init__(self, page, k):
        super().__init__()
        self.page, self.k = page, k
        self.setObjectName("irCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)
        flow_box = QWidget()
        row = FlexWrap(flow_box, gap=16, vgap=10)

        def box(lay, grow=0):
            w = QWidget()
            w.setLayout(lay)
            lay.setContentsMargins(0, 0, 0, 0)
            row.add(w, grow)
            return w
        pos = QVBoxLayout()
        pos.setSpacing(2)
        self.up = QPushButton("▲")
        self.up.setObjectName("arrow")
        self.up.clicked.connect(lambda: page._move(self.k, -1))
        self.pos = label("", "irPos")
        self.pos.setAlignment(Qt.AlignCenter)
        self.down = QPushButton("▼")
        self.down.setObjectName("arrow")
        self.down.clicked.connect(lambda: page._move(self.k, 1))
        for w in (self.up, self.pos, self.down):
            pos.addWidget(w, 0, Qt.AlignHCenter)
        box(pos).setFixedWidth(56)
        self.lcd = Lcd()
        row.add(self.lcd)
        mid = QVBoxLayout()
        mid.setSpacing(8)
        self.file = label("", "h3")
        mid.addWidget(self.file)
        self.credit = t3k_credit_label()
        mid.addWidget(self.credit)
        names = QHBoxLayout()
        names.setSpacing(8)
        self.lines = []
        for j, lim in enumerate(core.LIMITS):
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(label(f"Linha {j + 1}", "tiny"))
            e = QLineEdit()
            e.setMaxLength(lim)
            e.setValidator(QRegularExpressionValidator(NAME_CHARS, e))
            e.setFixedWidth(22 + 8 * lim)
            e.textEdited.connect(self._edited)
            col.addWidget(e)
            names.addLayout(col)
            self.lines.append(e)
        names.addStretch(1)
        mid.addLayout(names)
        box(mid, 1).setMinimumWidth(220)
        taps = QHBoxLayout()
        taps.setSpacing(6)
        self.taps = QButtonGroup(self)
        self.tap_btns = {}
        for n in core.TAPS[::-1]:
            b = QPushButton(str(n))
            b.setObjectName("tap")
            b.setCheckable(True)
            self.taps.addButton(b, n)
            self.tap_btns[n] = b
            taps.addWidget(b)
        self.taps.idClicked.connect(lambda n: page._set_taps(self.k, n, open_graph=True))
        self.graph_btn = QPushButton(t("Gráfico", "Graph"))
        self.graph_btn.setObjectName("graphBtn")
        self.graph_btn.setCheckable(True)
        self.graph_btn.setIcon(graph_icon())
        self.graph_btn.clicked.connect(lambda: page._toggle_graph(self.k))
        taps.addWidget(self.graph_btn)
        box(taps)
        opts = QVBoxLayout()
        opts.setSpacing(6)
        self.norm = QCheckBox(t("Igualar volume", "Match volume"))
        self.norm.toggled.connect(self._edited)
        self.trim = QCheckBox(t("Cortar silêncio inicial", "Trim leading silence"))
        self.trim.toggled.connect(self._edited)
        opts.addWidget(self.norm)
        opts.addWidget(self.trim)
        box(opts)
        self.remove = QPushButton("✕")
        self.remove.setObjectName("remove")
        self.remove.setToolTip(t("Remover este IR", "Remove this IR"))
        self.remove.clicked.connect(lambda: page._remove(self.k))
        row.add(self.remove)
        outer.addWidget(flow_box)
        self.panel = None
        self.filling = False

    def fill(self, ir, k, n, colour, is_open):
        self.k = k
        self.filling = True
        self.setStyleSheet(f"QFrame#irCard {{ border-left: 4px solid {colour}; }}")
        self.pos.setText(str(k))
        self.up.setEnabled(k > 0)
        self.down.setEnabled(k < n - 1)
        self.file.setText(ir.file_name())
        self.file.setToolTip(ir.path)
        set_t3k_credit(self.credit, ir.path)
        for e, text in zip(self.lines, ir.lines):
            if e.text() != text:
                e.setText(text)
        self.lcd.set_lines(ir.lines)
        for taps, b in self.tap_btns.items():
            b.setVisible(taps in SHOWN_TAPS or taps == ir.taps)
            b.setChecked(taps == ir.taps)
        self.norm.setChecked(ir.normalize)
        self.trim.setChecked(ir.trim_start)
        self.graph_btn.setChecked(is_open)
        self.filling = False

    def _edited(self, *_):
        if not self.filling:
            self.page._edit_card(self.k, [e.text() for e in self.lines], self.norm.isChecked(), self.trim.isChecked())


class GraphPanel(QFrame):
    """Frequency response under an IR card (or under the CAB row): legend, plot, options."""

    def __init__(self, on_close):
        super().__init__()
        self.setObjectName("graphPanel")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(label(t("Resposta em frequência", "Frequency response"), "h3"))
        self.legend = label("", "faint")          # the plot draws its own legend; kept for the CAB page
        self.legend.hide()
        head.addStretch(1)
        self.head = head
        close = QPushButton("✕")
        close.setObjectName("arrow")
        close.setToolTip(t("Fechar gráfico", "Close graph"))
        close.clicked.connect(on_close)
        head.addWidget(close)
        v.addLayout(head)
        self.plot = ResponsePlot()
        self.plot.setMinimumHeight(240)
        self.plot.setMaximumHeight(260)
        v.addWidget(self.plot)
        self.extra = QHBoxLayout()
        self.extra.setSpacing(8)
        v.addLayout(self.extra)
        self.note = label("", "faint", wrap=True)
        v.addWidget(self.note)


class CabRow(QFrame):
    """One of the 22 CABs, as in the mockup: number, display, name ("← arquivo.wav" and the error
    under it), IR picker, Gráfico, ✕ (undo). The graph panel opens under the row."""

    def __init__(self, page, n):
        super().__init__()
        self.page, self.n = page, n
        self.setObjectName("irCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(10)
        flow_box = QWidget()
        row = FlexWrap(flow_box, gap=16, vgap=10)
        self.num = label(str(n), "irPos")
        self.num.setFixedWidth(36)
        self.num.setAlignment(Qt.AlignCenter)
        row.add(self.num)
        self.lcd = Lcd()
        self.lcd.setFixedSize(92, 56)
        row.add(self.lcd)
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(3)
        self.title = label("", "h3")
        mid.addWidget(self.title)
        self.sub = ElideLabel("faint")
        mid.addWidget(self.sub)
        # the error sits on its own line under "← arquivo.wav", hugging its text
        self.err = label("", "errPill")
        mid.addWidget(self.err, 0, Qt.AlignLeft)
        # while the IR is being fitted, a thin bar takes the error's place
        self.busy = QWidget()
        bl = QHBoxLayout(self.busy)
        bl.setContentsMargins(0, 2, 0, 0)
        bl.setSpacing(8)
        self.bar = QProgressBar()
        self.bar.setObjectName("fitBar")
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(90, 6)
        bl.addWidget(self.bar)
        self.busy_lbl = label("", "fitText")
        bl.addWidget(self.busy_lbl)
        bl.addStretch(1)
        self.busy.hide()
        mid.addWidget(self.busy)
        w = QWidget()
        w.setLayout(mid)
        w.setMinimumWidth(140)
        row.add(w, 1)
        # no "IR" caption above the picker: it pushed the combo below the Gráfico/✕ buttons
        self.ir = QComboBox()
        self.ir.setMinimumWidth(200)
        self.ir.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.ir.setMinimumContentsLength(18)
        self.ir.setToolTip(t(f"IR que entra no lugar do CAB {n}", f"IR that goes in place of CAB {n}"))
        self.ir.setAccessibleName(t(f"IR do CAB {n}", f"IR of CAB {n}"))
        self.ir.activated.connect(lambda _i: page._cab_ir_chosen(self.n))
        row.add(self.ir)
        self.graph_btn = QPushButton(t("Gráfico", "Graph"))
        self.graph_btn.setObjectName("graphBtn")
        self.graph_btn.setCheckable(True)
        self.graph_btn.setIcon(graph_icon())
        self.graph_btn.setToolTip(t(f"Gráfico do CAB {n}", f"Graph of CAB {n}"))
        self.graph_btn.clicked.connect(lambda: page._toggle_cab_graph(self.n))
        row.add(self.graph_btn)
        self.undo = QPushButton("✕")
        self.undo.setObjectName("remove")
        self.undo.setToolTip(t(f"Desfazer a troca do CAB {n}", f"Undo the swap of CAB {n}"))
        self.undo.clicked.connect(lambda: page._undo_cab(self.n))
        sp = self.undo.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.undo.setSizePolicy(sp)
        row.add(self.undo)
        outer.addWidget(flow_box)

    def set_err(self, err, bad=False, tip=""):
        """The error pill under the file name; None hides it (no swap, or the fit is still running)."""
        self.err.setVisible(err is not None and not self.busy.isVisible())
        if err is not None:
            self.err.setText(err)
            self.err.setToolTip(tip)
            restyle(self.err, "errPillBad" if bad else "errPill")

    def set_fitting(self, prog):
        """prog = (done, total) while the IR is being fitted to this CAB, None when it isn't."""
        if prog is None:
            self.busy.hide()
            return
        done, total = prog
        self.err.hide()
        self.busy.show()
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        self.busy_lbl.setText(f"Ajustando {round(100 * done / max(1, total))}%" if done else "Ajustando...")
        self.busy.setToolTip(t("Ajustando os 6 filtros do CAB ao IR", "Fitting the CAB's 6 filters to the IR"))

    def fill(self, orig, swap, lines, irs, is_open, err, err_bad, enabled):
        on = swap is not None
        colour = theme.ACCENT if on else "#2c2e35"
        self.setStyleSheet(f"QFrame#irCard {{ border-left: 4px solid {colour}; background: {'#17181c' if on else '#141519'}; }}"
                           f"QLabel#irPos {{ color: {theme.ACCENT if on else '#6b6f79'}; }}")
        self.title.setText(f"CAB {self.n} · {orig}")
        self.sub.setText(f"← {Path(swap.path).name}" + (t(" · nome trocado no display", " · name changed on the display") if swap.label else "") if on
                         else "Original")
        restyle(self.sub, "warn" if on else "faint")
        self.sub._elide()
        self.sub.setToolTip(swap.path if on else "")
        self.set_err(err if on else None, err_bad)
        self.lcd.set_lines(lines)
        self.lcd.setStyleSheet("" if on else "QLabel#lcd { color: #3f7a5c; border-color: #173e2c; }")
        self.ir.blockSignals(True)
        self.ir.clear()
        self.ir.addItem(t("Original (sem troca)", "Original (no swap)"), "")
        for p in irs:
            self.ir.addItem(Path(p).name, p)
        self.ir.addItem(t("Escolher arquivo...", "Choose file..."), "?")
        self.ir.setCurrentIndex(max(0, self.ir.findData(swap.path)) if on else 0)
        self.ir.blockSignals(False)
        self.ir.setEnabled(enabled)
        self.graph_btn.setEnabled(on)
        self.graph_btn.setChecked(is_open)
        self.undo.setVisible(on)
        self.undo.setEnabled(enabled)


HOST_NAMES = ((9, "Bomber"), (2, "Z-Organ"), (11, "MonoSynth"))    # effects g5_image.py may replace


def replaced_effects(pedal_id, hosts):
    """[(original effect, what takes its place)] for an image's hosts ({effect ID: (kind, irs)}). A G3 NAM
    image also empties Z-Organ and M-Filter (their code areas hold the weights)."""
    names = {**dict(HOST_NAMES), 0: "M-Filter"}
    empty = core.empty_names()
    out = []
    for eid, (kind, _) in sorted((hosts or {}).items(), key=lambda kv: (kv[0] != 9, kv[0])):
        what = "NAM" if kind.startswith("nam") else "CabIR" if kind == "cabir" else empty[0]
        out.append((names.get(eid, f"ID {eid}"), what))
    if pedal_id == "g3" and any(k.startswith("nam") for k, _ in (hosts or {}).values()):
        out += [("Z-Organ", empty[0]), ("M-Filter", empty[1])]
    return out


class FirmwarePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("page")
        self.project = core.Project()
        self.fw = None                       # core.Firmware of the updater, once read
        self.fw_task = None
        self.cache = {}                      # (path, taps, channel, normalize, trim) -> core.process result or Exception
        self.pending = set()
        self.tasks = []
        self.last_bin = None
        self.dirty = False
        self.flashing = False
        self.cancel_flag = False
        self.mode = "cabir"
        self.graph = None                    # index of the IR whose graph is open
        self.cards = []
        self.fits = {}                       # n_cab -> core.fit_cab() result
        self.fitting = set()
        self.fit_prog = {}                   # n_cab -> (done, total) of the fit running for it
        self.phase = "idle"                  # idle | built | searching | erasing | writing | stopped | done | error
        self.flash_original = False
        self.built_kind = None               # what the last image puts in ID 9: "cabir", "nam_full", "nam_eco" or None
        self.built_irs = []                  # the display names of its IRs (Patches shows them on the IR knob)
        try:
            self.nam = core.NamProject.from_json(dict(win.cfg.get("nam") or {}, format=core.NAM_FORMAT))
        except (ValueError, TypeError):
            self.nam = core.NamProject()
        self.nam_read = (None, None, None)   # (path, metadata, error) of the capture last read
        self.nam_suggest = False             # a capture was just chosen: suggest its name for the art
        self.built_hosts = None              # {effect ID: (kind, irs)} the last image replaces
        self.built_rig = None                # the capture and IR file names in it (settings.rig)
        self.built_ref = None                # (mode, project json, NAM json or None) of the last image (settings.last_flash)
        self.restored_for = None             # the pedal whose last flashed list was loaded at start
        self.setAcceptDrops(True)

        page = QHBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.t_modes = self._mode_column()         # t_*: the parts the first-run tour points at
        page.addWidget(self.t_modes)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._cabir_page())
        self.stack.addWidget(self._nam_page())
        self.stack.addWidget(self._cab_page())
        page.addWidget(self.stack, 1)
        self.t_flash = self._flash_column()
        page.addWidget(self.t_flash)

    # ------------------------------------------------------------ layout: left column
    def _mode_column(self):
        side, v = frame("side", (16, 16, 16, 16), 16)
        side.setFixedWidth(260)
        v.addWidget(label(t("O QUE VAI NA IMAGEM", "WHAT GOES IN THE IMAGE"), "sideTitle"))
        modes = QVBoxLayout()
        modes.setSpacing(6)
        self.modes = QButtonGroup(self)
        self.mode_btns = {}
        for i, key in enumerate(("cabir", "nam", "cab")):
            b = QPushButton()
            b.setObjectName("modeCard")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.modes.addButton(b, i)
            self.mode_btns[key] = b
            modes.addWidget(b)
        self.modes.idClicked.connect(lambda i: self._set_mode(("cabir", "nam", "cab")[i]))
        self.mode_btns["cabir"].setChecked(True)
        v.addLayout(modes)
        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFixedHeight(1)
        v.addWidget(sep)
        v.addWidget(label(t("BASE DA IMAGEM", "IMAGE BASE"), "sideTitle"))
        self.updater_lbl = label("", "faint", wrap=True)
        v.addWidget(self.updater_lbl)
        go = label(t(f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">Updater, gravação e Edit&amp;Share '
                   'ficam em Configurações</a>', f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">Updater, flashing and Edit&amp;Share are in Settings</a>'), wrap=True)
        go.linkActivated.connect(lambda _: self.win._go(2))
        v.addWidget(go)
        v.addStretch(1)
        return side

    def _page(self):
        """A scrolling centre page; returns (scroll area, its layout)."""
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("page")
        v = QVBoxLayout(body)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(14)
        scroll.setWidget(body)
        return scroll, v

    @staticmethod
    def _title(v, title, sub, right=None, badge=None):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(4)
        t = QHBoxLayout()
        t.setSpacing(10)
        h = label(title, "h1")
        t.addWidget(h)
        if badge:
            t.addWidget(label(badge, "badge"))
        t.addStretch(1)
        col.addLayout(t)
        col.addWidget(label(sub, "muted", wrap=True))
        row.addLayout(col, 1)
        for b in right or []:
            row.addWidget(b, 0, Qt.AlignBottom)
        v.addLayout(row)
        return h

    # ------------------------------------------------------------ on the pedal now
    def _on_pedal_card(self):
        """What PedalForge put on the pedal (NAM, CabIR, CAB swaps), what the next flash will put there, and a
        button that takes a part off the NEXT image (nothing is flashed until the flash button). One card on
        each page; _fill_on_pedal keeps them current."""
        card, cv = frame("card", (16, 12, 16, 12), 10, horizontal=True)
        text = label("", "muted", wrap=True)
        cv.addWidget(text, 1)
        b = QPushButton(t("Remover...", "Remove..."))
        b.setToolTip(t("Escolha o que tirar: a próxima gravação sai sem isso. Nada é gravado até você clicar em Gravar.",
                       "Choose what to take off: the next flash goes without it. Nothing is flashed until you click Flash."))
        b.setMenu(QMenu(b))
        cv.addWidget(b, 0, Qt.AlignVCenter)
        if not hasattr(self, "on_pedal"):
            self.on_pedal = []
        self.on_pedal.append((card, text, b))
        return card

    def _fill_on_pedal(self):
        p = self.pedal
        hosts = settings.hosts(self.win.cfg, p.id)
        rig = settings.rig(self.win.cfg, p.id)
        names = dict(HOST_NAMES)
        parts = []
        for eid, (kind, irs) in sorted(hosts.items()):
            where = t(f"no lugar do {names.get(eid, f'ID {eid}')}", f"in place of the {names.get(eid, f'ID {eid}')}")
            n = len(irs) if irs else 0
            nir = t(f", {n} IRs", f", {n} IRs") if n else ""
            if kind.startswith("nam"):
                cap = f" \u201c{rig['nam']}\u201d" if rig.get("nam") else ""
                opt = t("Completa", "Full") if kind == "nam_full" else t("Econômica", "Economy")
                parts.append(f"<b>NAM</b>{cap} ({opt}{nir}) {where}")
            elif kind == "cabir":
                parts.append(f"<b>CabIR</b> ({n} IRs) {where}" if n else f"<b>CabIR</b> {where}")
        on = self._pedal_parts()
        if "cabs" in on:
            k = len(self._flashed_project(p).cabs)
            parts.append(t(f"<b>{k} CAB(s) trocado(s)</b>", f"<b>{k} swapped CAB(s)</b>"))
        if parts:
            text = t(f"Na sua {p.name} agora: ", f"On your {p.name} now: ") + "; ".join(parts) + "."
        else:
            text = ""
        rec = settings.last_flash(self.win.cfg, p.id)
        when = t(f" Última gravação: {rec['date']}.", f" Last flash: {rec['date']}.") if rec.get("date") else ""
        if parts:
            text += when
        else:
            text = t(f"Na sua {p.name} agora: firmware original, sem NAM nem CabIR.",
                     f"On your {p.name} now: original firmware, no NAM or CabIR.") + when
        nxt = self._next_text()
        if nxt:
            text += "<br>" + t("Próxima gravação: ", "Next flash: ") + nxt
        for card, lab, b in getattr(self, "on_pedal", []):
            lab.setTextFormat(Qt.RichText)
            lab.setText(text)
            b.setVisible(bool(on) or self._original_pending())
            b.setEnabled(not self.flashing)
            self._fill_remove_menu(b.menu(), on)

    def _pedal_parts(self):
        """What PedalForge put on the pedal, from the last flash: a subset of ("nam", "cabir", "cabs")."""
        p = self.pedal
        kinds = [k for k, _ in settings.hosts(self.win.cfg, p.id).values()]
        out = [x for x, has in (("nam", any(k.startswith("nam") for k in kinds)), ("cabir", "cabir" in kinds)) if has]
        rec = settings.last_flash(self.win.cfg, p.id)
        pr = self._flashed_project(p)
        if pr is not None and pr.cabs and rec.get("mode") != "nam":
            out.append("cabs")
        return out

    def _next_text(self):
        """What the next flash puts on the pedal, when it differs from what is there now (else "")."""
        if self._original_pending():
            return t("<b>firmware original</b> (tira tudo).", "<b>original firmware</b> (takes everything off).")
        if not self.dirty or self.flashing:
            return ""
        if self.mode == "nam":
            g5 = self.pedal.id == "g5"
            return "<b>NAM</b>" + (" + <b>CabIR</b>" if g5 and self.nam.with_cabir else "") + "."
        bits = ([f"<b>CabIR</b> ({len(self.project.irs)} IRs)"] if self.project.irs else []) + \
               ([t(f"<b>{len(self.project.cabs)} CAB(s) trocado(s)</b>", f"<b>{len(self.project.cabs)} swapped CAB(s)</b>")]
                if self.project.cabs else [])
        return " + ".join(bits) + "." if bits else ""

    def _fill_remove_menu(self, menu, on):
        names = {"nam": "NAM", "cabir": "CabIR", "cabs": t("as trocas de CAB", "the CAB swaps")}
        menu.clear()
        if self._original_pending():
            menu.addAction(t("Não gravar o original (manter como está)", "Don't flash the original (keep as is)"),
                           self._undo_original)
            return
        if len(on) > 1:
            for key in on:
                rest = ", ".join(names[k] for k in on if k != key)
                menu.addAction(t(f"Tirar {names[key]} (fica: {rest})", f"Take off {names[key]} (stays: {rest})"),
                               lambda key=key: self._remove_part(key))
            menu.addSeparator()
        menu.addAction(t("Tirar tudo (firmware original)", "Take everything off (original firmware)"),
                       self._flash_original)

    def _remove_part(self, key):
        """Takes one part off the next image: the page gets what is on the pedal (the last flash) without it.
        Nothing is flashed here; the flash button builds and flashes as usual."""
        if self.flashing:
            return
        p = self.pedal
        rest = [k for k in self._pedal_parts() if k != key]
        if not rest:
            self._flash_original()
            return
        rec = settings.last_flash(self.win.cfg, p.id)
        self.flash_original = False
        if "nam" in rest:                                   # CabIR taken off a G5 NAM + CabIR image
            try:
                nam = core.NamProject.from_json(rec["nam"])
            except (KeyError, TypeError, ValueError):
                nam = self.nam
            nam.with_cabir = False
            self.nam = nam
            self.win.cfg["nam"] = {k: v for k, v in nam.to_json().items() if k != "format"}
            settings.save(self.win.cfg)
            mode = "nam"
        else:
            pr = self._flashed_project(p) or core.Project(irs=list(self.project.irs), cabs=dict(self.project.cabs))
            if "cabir" not in rest:
                pr.irs = []
            if "cabs" not in rest:
                pr.cabs = {}
            self.project = pr
            self.graph = None
            mode = "cabir" if pr.irs else "cab"
        self._set_mode(mode)
        self._changed()
        self._fill_cards()
        self._fill_cabs()
        self._fill_nam()
        self._update_all()
        self.log_write(t(f"próxima gravação sem {key}: gere a imagem e grave", f"next flash without {key}: build and flash"))

    def _original_pending(self):
        """The original firmware is prepared for the next flash (not flashing now, not just flashed)."""
        return self.flash_original and not self.flashing and self.phase != "done"

    def _undo_original(self):
        if self._original_pending():
            self.flash_original = False
            self.phase = "idle"
            self._update_all()

    # ------------------------------------------------------------ layout: CabIR
    def _cabir_page(self):
        scroll, v = self._page()
        self.btn_open = QPushButton(t("Abrir projeto", "Open project"))
        self.btn_open.clicked.connect(self._open_project)
        self.btn_save = QPushButton(t("Salvar projeto", "Save project"))
        self.btn_save.clicked.connect(self._save_project)
        self.btn_add = QPushButton(t("Adicionar IRs...", "Add IRs..."))
        self.btn_add.setObjectName("primary")
        self.btn_add.clicked.connect(lambda: self._add())
        self.btn_t3k_irs = t3k_button(t("Procurar no TONE3000", "Browse TONE3000"),
                                      t("Escolha IRs de caixa no TONE3000 (abre no navegador, com a sua conta de lá) "
                                        "e eles entram na lista", "Pick cabinet IRs on TONE3000 (opens in the browser, "
                                        "with your account there) and they go into the list"))
        self.btn_t3k_irs.clicked.connect(lambda: self._t3k_irs("cabir"))
        self._title(v, "CabIR", t("Entra no lugar do Bomber. O knob IR escolhe o gabinete; HPF, LPF e Level ajustam o som.", "Goes in place of the Bomber. The IR knob picks the cabinet; HPF, LPF and Level shape the sound."),
                    [self.btn_open, self.btn_save, self.btn_add])
        self.btn_t3k_lib_irs = QPushButton(t("Baixados", "Downloaded"))
        self.btn_t3k_lib_irs.setToolTip(t("Os IRs que você já baixou do TONE3000, para usar de novo ou apagar",
                                          "The IRs you already downloaded from TONE3000, to use again or delete"))
        self.btn_t3k_lib_irs.clicked.connect(lambda: self.t3k_library("cabir"))
        v.addWidget(powered_by_t3k(self.btn_t3k_irs, self.btn_t3k_lib_irs))
        v.addWidget(self._on_pedal_card())
        space, sv = frame("card", (16, 14, 16, 14), 8)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label(t("Espaço na pedaleira", "Room on the pedal"), "h3"))
        self.space_used = label("", "mono")
        row.addWidget(self.space_used)
        self.space_note = label("", "muted")
        row.addWidget(self.space_note, 1)
        sv.addLayout(row)
        self.space_bar = SpaceBar()
        sv.addWidget(self.space_bar)
        v.addWidget(space)
        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(10)
        v.addLayout(self.cards_box)
        self.empty = label(t("Nenhum IR ainda. Clique em \"Adicionar IRs...\" e escolha arquivos .wav: cada um vira uma "
                           "posição do knob IR.", "No IR yet. Click \"Add IRs...\" and choose .wav files: each one becomes a position of the IR knob."), "muted", wrap=True)
        v.addWidget(self.empty)
        v.addStretch(1)
        self.graph_panel = GraphPanel(lambda: self._toggle_graph(self.graph))
        self.res_btns = {}
        for n in core.TAPS[::-1]:
            b = QPushButton()
            b.setObjectName("resOpt")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=n: self._set_taps(self.graph, n))
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumWidth(150)
            self.graph_panel.extra.addWidget(b, 1)
            self.res_btns[n] = b
        self.g_channel = QComboBox()
        for key, text in CHANNELS:
            self.g_channel.addItem(f"Canal: {text}", key)
        self.g_channel.currentIndexChanged.connect(self._edit_channel)
        self.graph_panel.head.insertWidget(self.graph_panel.head.count() - 1, self.g_channel)
        self.graph_panel.note.setText(t("Menos pontos encurtam o IR: os graves somem abaixo da frequência indicada e os "
                                      "detalhes dos agudos ficam alisados. Δ é a diferença média para o original entre "
                                      "100 Hz e 8 kHz.", "Fewer taps shorten the IR: the lows below the frequency shown fade and the highs' detail is smoothed. Δ is the average difference to the original between 100 Hz and 8 kHz."))
        self.graph_panel.hide()
        return scroll

    # ------------------------------------------------------------ layout: NAM
    def _nam_page(self):
        scroll, v = self._page()
        self.btn_nam_pick = QPushButton(t("Escolher captura...", "Choose capture..."))
        self.btn_nam_pick.setObjectName("primary")
        self.btn_nam_pick.clicked.connect(self._nam_pick)
        self.btn_t3k_nam = t3k_button(t("Procurar no TONE3000", "Browse TONE3000"),
                                      t("Escolha uma captura NAM no TONE3000 (abre no navegador, com a sua conta de "
                                        "lá); o PedalForge baixa a versão A2 Lite, a que a pedaleira roda",
                                        "Pick a NAM capture on TONE3000 (opens in the browser, with your account there); "
                                        "PedalForge downloads the A2 Lite version, the one the pedal runs"))
        self.btn_t3k_nam.clicked.connect(lambda: self.t3k_nam())
        self._title(v, t("Captura NAM", "NAM capture"),
                    t("Uma captura A2 Lite como efeito, com gabinetes (IRs): na G3 no lugar do Bomber, até 7 IRs; na G5 no "
                      "lugar do efeito que você escolher, até 14 IRs. Arraste um .nam ou arquivos .wav para esta página.",
                      "An A2 Lite capture as an effect, with cabinets (IRs): on the G3 in place of the Bomber, up to 7 IRs; on "
                      "the G5 in place of the effect you choose, up to 14 IRs. Drop a .nam or .wav files on this page."), [self.btn_nam_pick], badge="Beta")
        self.btn_t3k_lib_nam = QPushButton(t("Baixados", "Downloaded"))
        self.btn_t3k_lib_nam.setToolTip(t("As capturas e os IRs que você já baixou do TONE3000, para usar de novo ou "
                                          "apagar", "The captures and IRs you already downloaded from TONE3000, to use "
                                          "again or delete"))
        self.btn_t3k_lib_nam.clicked.connect(lambda: self.t3k_library("nam"))
        v.addWidget(powered_by_t3k(self.btn_t3k_nam, self.btn_t3k_lib_nam))
        v.addWidget(self._on_pedal_card())
        cap, cv = frame("card", (16, 14, 16, 14), 6)
        top = QHBoxLayout()
        top.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(label(t("Captura", "Capture"), "tiny"))
        self.nam_file = label("", "h3")
        col.addWidget(self.nam_file)
        top.addLayout(col, 1)
        self.btn_nam_clear = QPushButton(t("Tirar captura", "Remove capture"))
        self.btn_nam_clear.setToolTip(t("Tira a captura da imagem (os IRs ficam); a do TONE3000 pode ser apagada do PC",
                                        "Takes the capture out of the image (the IRs stay); one from TONE3000 can be "
                                        "deleted from the PC"))
        self.btn_nam_clear.clicked.connect(self._nam_clear)
        top.addWidget(self.btn_nam_clear, 0, Qt.AlignTop)
        cv.addLayout(top)
        self.nam_gear = label("", "muted", wrap=True)
        cv.addWidget(self.nam_gear)
        self.nam_credit = t3k_credit_label()
        cv.addWidget(self.nam_credit)
        v.addWidget(cap)
        opt, ov = frame("card", (16, 14, 16, 14), 10)
        ov.addWidget(label(t("Opção", "Option"), "h3"))
        row = QVBoxLayout()
        row.setSpacing(8)
        self.nam_opts = QButtonGroup(self)
        self.nam_opt_btns = {}
        for key, title, sub in (
                ("full", t("Completa", "Full"),
                 t("Som fiel da captura (44,1 kHz). Cabe mais um efeito leve:\ndelay, reverb Spring, chorus ou "
                   "gate (até 28 de DSP).", "The capture's own sound (44.1 kHz). Room for one light effect:\n"
                   "delay, Spring reverb, chorus or gate (up to 28 of DSP).")),
                ("eco", t("Econômica", "Economy"),
                 t("A rede em meia taxa: som mais escuro (os agudos acima de 4 kHz caem).\nCabe um drive na frente "
                   "e mais 2 ou 3 efeitos (até 62 de DSP).", "The network at half rate: darker (highs above 4 kHz "
                   "drop).\nRoom for a drive in front and 2 or 3 more effects (up to 62 of DSP)."))):
            b = QRadioButton(f"{title} · {t('custo', 'cost')} {core.nam_cost(key):.0f}\n{sub}")
            b.setProperty("g3_text", b.text())
            b.setObjectName("option")
            b.setCursor(Qt.PointingHandCursor)
            self.nam_opts.addButton(b)
            self.nam_opt_btns[key] = b
            b.toggled.connect(lambda on, key=key: on and self._nam_option(key))
            row.addWidget(b)
        ov.addLayout(row)
        self.nam_opt_note = label("", "faint", wrap=True)
        ov.addWidget(self.nam_opt_note)
        v.addWidget(opt)
        self.nam_g5_card = self._nam_g5_card()
        v.addWidget(self.nam_g5_card)
        irs, iv = frame("card", (16, 14, 16, 14), 8)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(label(t("Gabinetes (IRs)", "Cabinets (IRs)"), "h3"))
        self.nam_ir_count = label("", "mono")
        head.addWidget(self.nam_ir_count)
        head.addStretch(1)
        self.btn_nam_irs = QPushButton(t("Adicionar IRs...", "Add IRs..."))
        self.btn_nam_irs.clicked.connect(lambda: self._nam_add_irs())
        self.btn_t3k_nam_irs = t3k_button(t("TONE3000", "TONE3000"), t("Escolha IRs de caixa no TONE3000 para o NAM",
                                                                         "Pick cabinet IRs on TONE3000 for the NAM"))
        self.btn_t3k_nam_irs.clicked.connect(lambda: self._t3k_irs("nam"))
        head.addWidget(self.btn_t3k_nam_irs)
        head.addWidget(self.btn_nam_irs)
        iv.addLayout(head)
        self.nam_ir_box = QVBoxLayout()
        self.nam_ir_box.setSpacing(6)
        iv.addLayout(self.nam_ir_box)
        self.nam_ir_rows = []
        self.nam_ir_note = label("", "faint", wrap=True)
        iv.addWidget(self.nam_ir_note)
        v.addWidget(irs)
        warn, wv = frame("warnBox", (16, 14, 16, 14), 6)
        self.nam_warn_title = label(t("Esta imagem não tem o CabIR", "This image has no CabIR"), "h3")
        wv.addWidget(self.nam_warn_title)
        self.nam_warn = label("", "warnText", wrap=True)
        wv.addWidget(self.nam_warn)
        v.addWidget(warn)
        v.addStretch(1)
        self._fill_nam()
        return scroll

    def _nam_g5_card(self):
        """G5: the effect the NAM replaces, the capture's name on its art, and CabIR in the same image."""
        card, cv = frame("card", (16, 14, 16, 14), 8)
        cv.addWidget(label(t("Na G5", "On the G5"), "h3"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.nam_host = QComboBox()
        for eid, name in HOST_NAMES:
            self.nam_host.addItem(t(f"no lugar do {name}", f"in place of the {name}"), eid)
        self.nam_host.setFixedWidth(240)
        self.nam_host.currentIndexChanged.connect(lambda i: self._nam_g5_set("host", self.nam_host.itemData(i)))
        self.cabir_host = label(t("no lugar do Bomber", "in place of the Bomber"), "muted")
        self.cabir_host.setToolTip(t("O código de áudio do CabIR fica no espaço do Bomber: em outro efeito, o Bomber "
                                     "também viraria \"Vazio\".", "CabIR's audio code lives in the Bomber's space: in "
                                     "another effect the Bomber would turn \"Empty\" too."))
        grid.addWidget(label("NAM", "mono"), 0, 0)
        grid.addWidget(self.nam_host, 0, 1)
        grid.addWidget(label(t("Nome na capa", "Name on the art"), "mono"), 1, 0)
        self.nam_label = QLineEdit()
        self.nam_label.setMaxLength(core.LABEL_MAX)
        self.nam_label.setFixedWidth(240)
        self.nam_label.setValidator(QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9 .+/'-]*"), self.nam_label))
        self.nam_label.setPlaceholderText(t("ex.: JCM800 (vazio = só NAM)", "e.g. JCM800 (empty = NAM only)"))
        self.nam_label.textEdited.connect(lambda text: self._nam_g5_set("label", text))
        grid.addWidget(self.nam_label, 1, 1)
        self.nam_with_cabir = QCheckBox(t("Incluir o CabIR", "Include CabIR"))
        self.nam_with_cabir.toggled.connect(lambda on: self._nam_g5_set("with_cabir", on))
        grid.addWidget(self.nam_with_cabir, 2, 0)
        grid.addWidget(self.cabir_host, 2, 1)
        grid.setColumnStretch(2, 1)
        cv.addLayout(grid)
        self.nam_g5_note = label("", "faint", wrap=True)
        cv.addWidget(self.nam_g5_note)
        return card

    def _nam_g5_set(self, key, value):
        if key == "label":
            value = core.clean_label(value) if value.strip() else ""
            if getattr(self.nam, key) == value:
                return
            setattr(self.nam, key, value)
            self.win.cfg["nam"] = {k: v for k, v in self.nam.to_json().items() if k != "format"}
            settings.save(self.win.cfg)
            if self.mode == "nam":
                self._changed()
            self._fill_nam_g5()
            self._update_all()
            return
        if value is None or getattr(self.nam, key) == value:
            return
        setattr(self.nam, key, value)
        if key == "with_cabir" and value and self.nam.host == 9:   # the Bomber is CabIR's: the NAM moves out
            self.nam.host = 2
        self._nam_save()

    def _nam_g5_problem(self):
        """Why this G5 NAM image cannot be built, or None."""
        n = self.nam
        if n.with_cabir:
            if n.host == 9:
                return t("Com o CabIR (no lugar do Bomber), o NAM vai no lugar do Z-Organ ou do MonoSynth.",
                         "With CabIR (in place of the Bomber), the NAM goes in place of the Z-Organ or the MonoSynth.")
            if not self.project.irs:
                return t("O CabIR junto com o NAM usa os IRs da página CabIR: adicione de 1 a {n} lá.",
                         "CabIR beside the NAM uses the CabIR page's IRs: add 1 to {n} there.").format(n=core.CABIR_WITH_NAM)
            if len(self.project.irs) > core.CABIR_WITH_NAM:
                return t("Junto com o NAM cabem {n} IRs no CabIR (a página CabIR tem {k}).",
                         "Beside the NAM, CabIR takes {n} IRs (the CabIR page has {k}).").format(
                             n=core.CABIR_WITH_NAM, k=len(self.project.irs))
        if self.fw is not None and n.label:
            try:
                if not core.nam_art_fits(self.fw, n.label, n.host):
                    name = dict(HOST_NAMES)[n.host]
                    return t("O nome \"{label}\" não cabe na capa no lugar do {name}: use um nome mais curto ou outro efeito.",
                             "The name \"{label}\" does not fit the art in place of the {name}: use a shorter name or "
                             "another effect.").format(label=n.label, name=name)
            except (ValueError, OSError) as e:
                return str(e)
        return None

    def _fill_nam_g5(self):
        g5 = self.pedal.id == "g5"
        self.nam_g5_card.setVisible(g5)
        self.nam_warn_title.setText(t("Esta imagem tem o NAM e o CabIR", "This image has NAM and CabIR")
                                    if g5 and self.nam.with_cabir else t("Esta imagem não tem o CabIR", "This image has no CabIR"))
        if not g5:
            return
        n = self.nam
        box = self.nam_host
        box.blockSignals(True)
        box.model().item(box.findData(9)).setEnabled(not n.with_cabir)    # the Bomber is CabIR's
        box.setCurrentIndex(max(0, box.findData(n.host)))
        box.setEnabled(not self.flashing)
        box.blockSignals(False)
        self.cabir_host.setEnabled(n.with_cabir)
        self.nam_with_cabir.blockSignals(True)
        self.nam_with_cabir.setChecked(n.with_cabir)
        self.nam_with_cabir.setEnabled(not self.flashing)
        self.nam_with_cabir.blockSignals(False)
        if self.nam_label.text() != n.label and not self.nam_label.hasFocus():
            self.nam_label.setText(n.label)
        self.nam_label.setEnabled(not self.flashing)
        note = []
        if n.with_cabir:
            note.append(t("O CabIR usa os IRs da página CabIR (até {n}: os dois dividem a memória livre). Num patch com o "
                          "NAM ligado, o CabIR fica sem efeito e mostra \"NAM ON\" (os dois juntos estalam): use os IRs "
                          "do próprio NAM.", "CabIR uses the CabIR page's IRs (up to {n}: both share the free memory). "
                          "In a patch with the NAM on, CabIR passes the dry signal and shows \"NAM ON\" (both together "
                          "crackle): use the NAM's own IRs.").format(n=core.CABIR_WITH_NAM))
        else:
            note.append(t("Sem o CabIR, a imagem só tem o NAM. Nome na capa: até {n} caracteres (A–Z, 0–9).",
                          "Without CabIR the image has only the NAM. Name on the art: up to {n} characters (A-Z, 0-9).")
                        .format(n=core.LABEL_MAX))
        err = self._nam_g5_problem()
        if err:
            note.append("✗ " + err)
        self.nam_g5_note.setText("\n".join(note))
        restyle(self.nam_g5_note, "error" if err else "faint")

    def _nam_check(self):
        """Reads the capture when it changed: (metadata, error)."""
        path = self.nam.capture
        if path and self.nam_read[0] != path:
            try:
                import build_nam
                _, meta = build_nam.read_capture(path)
                self.nam_read = (path, meta, None)
            except (ValueError, OSError) as e:
                self.nam_read = (path, None, t("não é uma captura A2 Lite (rede WaveNet de 3 canais, 1.871 pesos). "
                                               "Capturas Standard, Lite e Feather são grandes demais para a G3.",
                                               "not an A2 Lite capture (3-channel WaveNet, 1,871 weights). "
                                               "Standard, Lite and Feather captures are too big for the G3.")
                                 if "A2 Lite" in str(e) else str(e))
        return (self.nam_read[1], self.nam_read[2]) if path else (None, None)

    def _fill_nam(self):
        meta, err = self._nam_check()
        if self.nam_suggest and self.nam.capture and meta and not err:
            self.nam_suggest = False
            self.nam.label = core.suggested_label(self.nam.capture, meta)   # the user may change or clear it
            self.win.cfg["nam"] = {k: v for k, v in self.nam.to_json().items() if k != "format"}
            settings.save(self.win.cfg)
        self._fill_nam_g5()
        if not self.nam.capture:
            self.nam_file.setText(t("Nenhuma captura", "No capture"))
            self.nam_gear.setText(t("Escolha um arquivo .nam (A2 Lite).", "Choose a .nam file (A2 Lite)."))
            restyle(self.nam_gear, "muted")
        else:
            missing = not Path(self.nam.capture).exists()
            self.nam_file.setText(Path(self.nam.capture).name)
            if missing:
                self.nam_gear.setText(t("✗ arquivo não encontrado", "✗ file not found"))
            elif err:
                self.nam_gear.setText("✗ " + err)
            else:
                gear = " ".join(x for x in (meta.get("gear_make"), meta.get("gear_model")) if x)
                by = meta.get("modeled_by")
                self.nam_gear.setText("✓ A2 Lite" + (f" · {gear}" if gear else "") + (f" · {t('por', 'by')} {by}" if by else ""))
            restyle(self.nam_gear, "error" if missing or err else "muted")
        set_t3k_credit(self.nam_credit, self.nam.capture)
        self.btn_nam_clear.setVisible(bool(self.nam.capture))
        self.btn_nam_clear.setEnabled(not self.flashing)
        g5 = self.pedal.id == "g5"
        options = core.nam_options(self.pedal.id)
        for key, b in self.nam_opt_btns.items():
            b.setVisible(key in options)
        if g5:
            self.nam_opt_btns["full"].setText(
                t("Completa · taxa cheia\nSom fiel da captura (44,1 kHz). Na G5 sobra DSP: testado com 7 amps pesados "
                  "nos outros slots, sem estalo.", "Full · full rate\nThe capture's own sound (44.1 kHz). The G5 has DSP "
                  "to spare: tried with 7 heavy amps in the other slots, no crackle."))
        else:
            for key, b in self.nam_opt_btns.items():
                b.setText(g3_nam_option_text(key, bool(self.win.cfg.get("g3_boost"))))
        boost = bool(self.win.cfg.get("g3_boost"))
        self.nam_opt_note.setText(
            t("Medido numa G5 em 07/12/2026. A Econômica (meia taxa) não faz falta nela.",
              "Measured on a G5 on 07/12/2026. The Economy option (half rate) is not needed there.") if g5 else
            (t(f"Sua G3: processamento liberado (372 MHz, Configurações), limite de DSP {G3_LIMITS[True]}. ",
               f"Your G3: unlocked processing (372 MHz, Settings), DSP limit {G3_LIMITS[True]}. ") if boost else
             t(f"Sua G3: processamento original (300 MHz), limite de DSP {G3_LIMITS[False]}. Com o processamento "
               f"liberado (Configurações) o limite vai a {G3_LIMITS[True]}. ",
               f"Your G3: original processing (300 MHz), DSP limit {G3_LIMITS[False]}. With the unlocked processing "
               f"(Settings) the limit goes to {G3_LIMITS[True]}. "))
            + t("Medido numa G3: além disso o som estala. A pedaleira e o medidor de DSP do editor recusam o que passa.",
                "Measured on a G3: past that the sound crackles. The pedal and the editor's DSP meter refuse what goes "
                "past."))
        self.nam_warn.setText(
            t("O NAM entra no lugar do efeito escolhido em \"Na G5\" (e o CabIR, se incluído, no de outro); os outros "
              "efeitos continuam como são. Para voltar, grave o CabIR ou o firmware original.",
              "NAM takes the place of the effect chosen in \"On the G5\" (and CabIR, if included, another one's); the "
              "other effects stay as they are. To go back, flash CabIR or the original firmware.") if g5 else
            t("O NAM entra no lugar do Bomber, e o Z-Organ e o M-Filter viram \"Vazio\" e \"Vazio2\" (os pesos da rede "
              "ficam no espaço deles). Para voltar, grave o CabIR ou o firmware original.",
              "NAM takes the Bomber's place, and Z-Organ and M-Filter become \"Empty\" and \"Empty2\" (the network's "
              "weights live in their space). To go back, flash CabIR or the original firmware."))
        b = self.nam_opt_btns[self.nam.option if self.nam.option in options else "full"]
        b.blockSignals(True)                 # the G5 shows "full" without forgetting the G3's choice
        b.setChecked(True)
        b.blockSignals(False)
        while self.nam_ir_rows:
            w = self.nam_ir_rows.pop()
            w.setParent(None)
            w.deleteLater()
        self.nam.sync_names()
        for k, path in enumerate(self.nam.irs):
            row, rl = frame("irRow", (10, 8, 8, 8), 10, horizontal=True)
            rl.addWidget(label(f"IR {k + 1}", "mono"))
            lcd = Lcd()
            lcd.set_lines(self.nam.names[k])
            rl.addWidget(lcd)
            mid = QVBoxLayout()
            mid.setSpacing(6)
            name = label(Path(path).name + ("" if Path(path).exists() else t("  (não encontrado)", "  (not found)")),
                         "error" if not Path(path).exists() else None)
            mid.addWidget(name)
            cr = t3k_credit_label()
            set_t3k_credit(cr, path)
            mid.addWidget(cr)
            lines = QHBoxLayout()
            lines.setSpacing(6)
            for j, lim in enumerate(core.LIMITS):
                e = QLineEdit(self.nam.names[k][j])
                e.setMaxLength(lim)
                e.setValidator(QRegularExpressionValidator(NAME_CHARS, e))
                e.setPlaceholderText(t("Linha {n}", "Line {n}").format(n=j + 1))
                e.setFixedWidth(84)
                e.setToolTip(t("Nome no display da G3: até {n} caracteres, sem acentos",
                               "Name on the G3's display: up to {n} characters, no accents").format(n=lim))
                e.setEnabled(not self.flashing)
                e.textEdited.connect(lambda text, k=k, j=j, lcd=lcd: self._nam_name(k, j, text, lcd))
                lines.addWidget(e)
            lines.addStretch(1)
            mid.addLayout(lines)
            rl.addLayout(mid, 1)
            for text, tip, fn, ok in (("↑", t("Subir", "Up"), lambda _=False, k=k: self._nam_move(k, -1), k > 0),
                                      ("↓", t("Descer", "Down"), lambda _=False, k=k: self._nam_move(k, 1),
                                       k < len(self.nam.irs) - 1),
                                      ("✕", t("Tirar", "Remove"), lambda _=False, k=k: self._nam_remove(k), True)):
                b = QPushButton(text)
                b.setObjectName("iconBtn")
                b.setFixedSize(30, 28)
                b.setToolTip(tip)
                b.setEnabled(ok and not self.flashing)
                b.clicked.connect(fn)
                rl.addWidget(b)
            self.nam_ir_box.addWidget(row)
            self.nam_ir_rows.append(row)
        n = len(self.nam.irs)
        most = core.nam_max_irs(self.pedal.id)
        self.nam_ir_count.setText(f"{n} {t('de', 'of')} {most}")
        self.btn_nam_irs.setEnabled(n < most and not self.flashing)
        self.btn_t3k_nam_irs.setEnabled(n < most and not self.flashing)
        self.btn_nam_pick.setEnabled(not self.flashing)
        self.nam_ir_note.setText(
            t("Sem IR, a captura toca como foi gravada: use assim se ela já tem o gabinete (full rig). Com IRs, o efeito "
              "ganha os knobs IR (0 = sem gabinete), HPF e LPF; cada IR vira 6 filtros, ajustados na hora de gerar.",
              "With no IR the capture plays as recorded: use it like that if it already has the cabinet (full rig). "
              "With IRs the effect gets the IR (0 = no cabinet), HPF and LPF knobs; each IR becomes 6 filters, "
              "fitted when the image is built.") if not n else
            t("Knob IR: 0 = sem gabinete (NO CAB), 1 a {n} = os IRs nesta ordem, com o nome de 3 linhas no display. "
              "Cada IR vira 6 filtros (como no \"IR no lugar de um CAB\"), ajustados na hora de gerar.",
              "IR knob: 0 = no cabinet (NO CAB), 1 to {n} = these IRs in this order, with the 3-line name on the "
              "display. Each IR becomes 6 filters (as in \"IR in place of a CAB\"), fitted when the image is "
              "built.").format(n=n))

    def _nam_save(self):
        self.win.cfg["nam"] = {k: v for k, v in self.nam.to_json().items() if k != "format"}
        settings.save(self.win.cfg)
        if self.mode == "nam":
            self._changed()
        self._fill_nam()
        self._update_all()

    def _nam_set_capture(self, path):
        self.nam.capture = str(path)
        self.nam_suggest = True
        self.nam_read = (None, None, None)
        self._nam_save()

    def _nam_clear(self):
        """Firmware > NAM > Tirar captura: no capture; a file downloaded from TONE3000 may also be deleted."""
        path = self.nam.capture
        if not path or self.flashing:
            return
        info = tone3000.credit(path)
        delete = False
        if info and Path(path).exists():
            box = QMessageBox(QMessageBox.Question, "PedalForge",
                              t(f"Tirar a captura “{Path(path).name}”?", f"Remove the capture “{Path(path).name}”?"),
                              parent=self)
            box.setInformativeText(t("Ela veio do TONE3000. Você pode só tirar da imagem ou também apagar o arquivo "
                                     "baixado (dá para baixar de novo quando quiser).",
                                     "It came from TONE3000. You can just take it out of the image or also delete the "
                                     "downloaded file (you can download it again any time)."))
            only = box.addButton(t("Só tirar", "Just remove"), QMessageBox.AcceptRole)
            gone = box.addButton(t("Tirar e apagar o arquivo", "Remove and delete the file"), QMessageBox.DestructiveRole)
            box.addButton(t("Cancelar", "Cancel"), QMessageBox.RejectRole)
            clicked = self.ask_box(box)
            if clicked not in (only, gone):
                return
            delete = clicked is gone
        self.nam.capture = ""
        self.nam.label = ""
        self.nam_read = (None, None, None)
        self._nam_save()
        if delete:
            tone3000.delete_download(path)
            self.log_write(t(f"captura apagada: {path}", f"capture deleted: {path}"))

    def ask_box(self, box):
        """Shows a question box; tests replace this. Returns the button clicked."""
        box.exec()
        return box.clickedButton()

    def _nam_pick(self):
        start = str(Path(self.nam.capture).parent) if self.nam.capture else ""
        path, _ = QFileDialog.getOpenFileName(self, t("Escolher captura NAM", "Choose NAM capture"), start,
                                              t("Capturas NAM (*.nam)", "NAM captures (*.nam)"))
        if path:
            self._nam_set_capture(path)

    def _nam_add_irs(self, paths=None):
        if paths is None:
            start = str(Path(self.nam.irs[-1]).parent) if self.nam.irs else ""
            paths, _ = QFileDialog.getOpenFileNames(self, t("Adicionar IRs", "Add IRs"), start, "IR (*.wav)")
        most = core.nam_max_irs(self.pedal.id)
        room = most - len(self.nam.irs)
        if len(paths) > room:
            QMessageBox.information(self, "PedalForge", t("Cabem {most} IRs; entraram os {n} primeiros.",
                                                          "{most} IRs fit; the first {n} went in.").format(most=most, n=room))
        self.nam.irs += [str(p) for p in paths[:room]]
        if paths:
            self._nam_save()

    def _nam_move(self, k, d):
        for lst in (self.nam.irs, self.nam.names):
            lst[k], lst[k + d] = lst[k + d], lst[k]
        self._nam_save()

    def _nam_remove(self, k):
        del self.nam.irs[k]
        del self.nam.names[k]
        self._nam_save()

    def _nam_name(self, k, j, text, lcd):
        """A display line typed: saved without rebuilding the rows (the field keeps the focus)."""
        self.nam.names[k][j] = text
        lcd.set_lines(self.nam.names[k])
        self.win.cfg["nam"] = {key: v for key, v in self.nam.to_json().items() if key != "format"}
        settings.save(self.win.cfg)
        if self.mode == "nam":
            self._changed()
            self._update_all()

    def _nam_option(self, key):
        if self.nam.option != key:
            self.nam.option = key
            self._nam_save()

    # ------------------------------------------------------------ TONE3000
    def t3k_root(self):
        """Where TONE3000 downloads go: Documents\\PedalForge\\TONE3000\\<creator> - <tone>."""
        return settings.default_backups().parent / "TONE3000"

    def t3k_open(self, url):
        """Opens TONE3000's page in the browser; tests replace this."""
        return webbrowser.open(url)

    def _t3k_pick(self, fmt, then, gears=None, term=""):
        """The player picks a tone in TONE3000's page (system browser); then(pick) on the window thread.
        term: what the tone assistant suggests searching for (shown and copied to the clipboard)."""
        if getattr(self, "t3k_busy", False):
            return
        self.t3k_busy = True
        self.t3k_cancel = False
        box = QMessageBox(QMessageBox.Information, "PedalForge",
                          "<b>" + t("Escolha no TONE3000", "Pick on TONE3000") + "</b>", parent=self)
        box.setInformativeText(t("A página do TONE3000 abriu no seu navegador. Na primeira vez, entre com a sua conta de "
                                 "lá (é grátis: só o e-mail e um código que chega nele; o PedalForge não vê nem guarda "
                                 "o seu login). Escolha {what}: o PedalForge volta para a frente e baixa sozinho.",
                                 "TONE3000's page opened in your browser. The first time, sign in with your account "
                                 "there (it's free: just your e-mail and a code sent to it; PedalForge neither sees nor "
                                 "keeps your sign-in). Pick {what}: PedalForge comes back to the front and downloads "
                                 "it by itself.").format(
            what=t("uma captura NAM", "a NAM capture") if fmt == "nam" else t("um IR de caixa", "a cabinet IR")))
        if term:
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(term)
            box.setInformativeText(box.informativeText() + "\n\n" + t(
                f"Busque por: “{term}” (já está copiado: cole na busca do TONE3000).",
                f"Search for: “{term}” (already copied: paste it into TONE3000's search)."))
        box.setStandardButtons(QMessageBox.Cancel)
        box.setWindowModality(Qt.WindowModal)
        box.rejected.connect(lambda: setattr(self, "t3k_cancel", True))
        self.t3k_box = box
        task = Task(lambda: tone3000.fetch(fmt, self.t3k_root(), gears, lambda: self.t3k_cancel, self.t3k_open), self)

        def end():
            self.t3k_busy = False
            box.done(0)

        def ok(pick):
            end()
            bring_to_front(self.window())
            self.log_write(t(f"TONE3000: \u201c{pick['tone'].get('title')}\u201d, de {tone3000.creator(pick['tone'])}",
                             f"TONE3000: \u201c{pick['tone'].get('title')}\u201d, by {tone3000.creator(pick['tone'])}"))
            then(pick)

        def bad(e):
            end()
            if not isinstance(e, tone3000.Cancelled):
                self.t3k_error(str(e))
        task.done.connect(ok)
        task.failed.connect(bad)
        self.tasks.append(task)
        task.start()
        self.t3k_show(box)

    def t3k_show(self, box):
        """Shows the waiting box (not blocking); tests replace this."""
        box.show()

    def t3k_error(self, text):
        QMessageBox.warning(self, "PedalForge", t("Não deu para trazer do TONE3000:\n", "Could not get it from TONE3000:\n") + text)

    def _t3k_download(self, fn, then):
        task = Task(fn, self)
        task.done.connect(then)
        task.failed.connect(lambda e: self.t3k_error(str(e)))
        self.tasks.append(task)
        task.start()

    def t3k_nam(self, gears=None, term=""):
        """Firmware > NAM > Procurar no TONE3000: the A2 Lite version of the picked capture becomes the capture."""
        def got(pick):
            def check(path):
                import build_nam
                build_nam.read_capture(path)

            def failed(e):
                if str(e) != "no-lite":
                    self.t3k_error(str(e))
                    return
                have = ", ".join(tone3000.sizes(pick["models"])) or t("nenhum", "none")
                self.t3k_error(t(f"“{pick['tone'].get('title')}” não tem uma versão A2 Lite que a pedaleira "
                                 f"rode (o TONE3000 lista: {have}). Escolha outra captura; no TONE3000, procure as que "
                                 "têm o tamanho Lite.", f"“{pick['tone'].get('title')}” has no A2 Lite version "
                                 f"the pedal runs (TONE3000 lists: {have}). Pick another capture; on TONE3000, look "
                                 "for the ones with the Lite size."))
            task = Task(None, self)
            task.fn = lambda: tone3000.get_nam(pick, check, task.message.emit)
            task.message.connect(self.log_write)
            task.done.connect(self._t3k_nam_done)
            task.failed.connect(failed)
            self.tasks.append(task)
            task.start()
        self._set_mode("nam")
        self._t3k_pick("nam", got, gears, term)

    def _t3k_nam_done(self, path):
        self.log_write(t(f"captura baixada: {path}", f"capture downloaded: {path}"))
        self._nam_set_capture(path)

    def t3k_ir_for_tone(self, term=""):
        """The tone assistant's "Procurar IR": the IR goes in the CabIR list (on the G3 a CabIR image takes the
        NAM's place: the assistant said so)."""
        self._set_mode("cabir")
        self._t3k_irs("cabir", term)

    def t3k_use(self, path):
        """The tone assistant's "Usar" on a download: a capture becomes the NAM's; an IR goes in the CabIR
        list (on the G3 that image replaces the NAM, which the assistant's tip says). Then the player builds and
        flashes as usual."""
        path = str(path)
        if path.lower().endswith(".nam"):
            self._set_mode("nam")
            self._nam_set_capture(path)
        else:
            self._set_mode("cabir")
            if any(str(ir.path).lower() == path.lower() for ir in self.project.irs):
                return
            if len(self.project.irs) >= self.model().nir_max:
                QMessageBox.information(self, "PedalForge", t("A lista de IRs já está cheia: tire um para entrar este.",
                                                              "The IR list is already full: remove one first."))
                return
            self._add([path])

    def t3k_in_use(self):
        """Every file the current lists use (they are not deleted from the library)."""
        return [self.nam.capture, *self.nam.irs, *[ir.path for ir in self.project.irs],
                *[c.path for c in self.project.cabs.values()]]

    def t3k_library(self, where):
        """Firmware > NAM / CabIR > Baixados: downloads from TONE3000 used again (no network)."""
        from .t3k_library import Library
        kinds = (".nam", ".wav") if where == "nam" else (".wav",)
        d = Library(self, self.t3k_root(), kinds, self.t3k_in_use())
        if not self.run_library(d):
            return
        nams = [str(f) for f in d.chosen if f.suffix.lower() == ".nam"]
        wavs = [str(f) for f in d.chosen if f.suffix.lower() == ".wav"]
        if where == "nam":
            if nams:
                self._nam_set_capture(nams[0])
            if wavs:
                self._nam_add_irs(wavs)
        elif wavs:
            self._add(wavs)

    def run_library(self, d):
        """Shows the library; tests replace this. True = Usar."""
        from PySide6.QtWidgets import QDialog
        return d.exec() == QDialog.Accepted

    def _t3k_irs(self, where, term=""):
        """where: "cabir" (the CabIR list) or "nam" (the NAM's cabinets)."""
        if where == "nam":
            room = core.nam_max_irs(self.pedal.id) - len(self.nam.irs)
        else:
            room = self.model().nir_max - len(self.project.irs)
        if room <= 0:
            QMessageBox.information(self, "PedalForge", t("A lista de IRs já está cheia.", "The IR list is already full."))
            return

        def got(pick):
            ms = [m for m in pick["models"] if m.get("model_url")]
            if not ms:
                self.t3k_error(t("Este tom não tem IRs para baixar.", "This tone has no IRs to download."))
                return
            chosen = ms if len(ms) == 1 else self.t3k_choose(pick["tone"], ms, room)
            if not chosen:
                return

            def done(paths):
                self.log_write(t(f"{len(paths)} IR(s) baixado(s) do TONE3000", f"{len(paths)} IR(s) downloaded from TONE3000"))
                if where == "nam":
                    self._nam_add_irs([str(p) for p in paths])
                else:
                    self._add([str(p) for p in paths])
            self._t3k_download(lambda: tone3000.get_irs(pick, chosen[:room]), done)
        self._t3k_pick("ir", got, None, term)

    def t3k_choose(self, tone, ms, room):
        """A tone with several IRs: which ones to add (at most room). Tests replace this."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QListWidget, QListWidgetItem
        d = QDialog(self)
        d.setWindowTitle("TONE3000")
        lv = QVBoxLayout(d)
        lv.addWidget(label(t(f"\u201c{tone.get('title')}\u201d tem {len(ms)} IRs. Marque quais entram (cabem {room}).",
                             f"\u201c{tone.get('title')}\u201d has {len(ms)} IRs. Tick which go in ({room} fit)."), wrap=True))
        lst = QListWidget()
        for k, m in enumerate(ms):
            it = QListWidgetItem(m.get("name") or f"IR {k + 1}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if k < min(room, 1) else Qt.Unchecked)
            lst.addItem(it)
        lv.addWidget(lst, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lv.addWidget(bb)
        d.resize(460, 380)
        if d.exec() != QDialog.Accepted:
            return []
        picked = [m for k, m in enumerate(ms) if lst.item(k).checkState() == Qt.Checked]
        if len(picked) > room:
            QMessageBox.information(self, "PedalForge", t("Cabem {n}; entraram os {n} primeiros.",
                                                          "{n} fit; the first {n} went in.").format(n=room))
        return picked[:room]

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith((".nam", ".wav")) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls()]
        nams = [f for f in files if f.lower().endswith(".nam")]
        wavs = [f for f in files if f.lower().endswith(".wav")]
        if self.flashing or not (nams or (wavs and self.mode == "nam")):
            return
        if nams:
            self._set_mode("nam")
            self._nam_set_capture(nams[0])
        if wavs and self.mode == "nam":
            self._nam_add_irs(wavs)
        e.acceptProposedAction()

    # ------------------------------------------------------------ layout: IR in place of a CAB
    def _cab_page(self):
        scroll, v = self._page()
        fbox, fl = frame("filterBox", (4, 4, 4, 4), 4, horizontal=True)
        self.c_filter = QButtonGroup(self)
        self.c_filter_btns = []
        for i, text in enumerate((t("Todos os 22", "All 22"), t("Só os trocados", "Only the swapped ones"))):
            b = QPushButton(text)
            b.setObjectName("filter")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.c_filter.addButton(b, i)
            self.c_filter_btns.append(b)
            fl.addWidget(b)
        self.c_filter_btns[0].setChecked(True)
        self.c_filter.idClicked.connect(lambda _i: self._fill_cabs())
        self._title(v, t("IR no lugar de um CAB", "IR in place of a CAB"), t("Troca gabinetes dos amps por uma aproximação do seu IR (6 filtros). "
                    "Não ocupa DSP nem o espaço do CabIR.", "Swaps the amps' cabinets for an approximation of your IR (6 filters). Takes no DSP and no CabIR room."), [fbox])
        box, bv = frame("card", (16, 14, 16, 14), 6)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label(t("Trocados nesta imagem", "Swapped in this image"), "h3"))
        self.c_count = label("", "mono")
        row.addWidget(self.c_count)
        row.addWidget(label(t("· escolha um IR na linha do gabinete. A troca vale para todos os patches que usam aquele "
                            "CAB.", "· choose an IR on the cabinet's row. The swap applies to every patch that uses that CAB."), "muted", wrap=True), 1)
        bv.addLayout(row)
        self.c_error = label("", "error", wrap=True)
        self.c_error.hide()
        bv.addWidget(self.c_error)
        v.addWidget(box)
        self.c_rows = []
        for n in range(core.N_CABS):
            r = CabRow(self, n)
            self.c_rows.append(r)
            v.addWidget(r)
        self.c_empty = label(t("Nenhum CAB trocado ainda. Volte para \"Todos os 22\" e escolha um IR na linha do gabinete.", "No CAB swapped yet. Go back to \"All 22\" and choose an IR on the cabinet's row."),
                             "muted", wrap=True)
        v.addWidget(self.c_empty)
        v.addStretch(1)
        self.cab_graph = None                # n of the CAB whose graph is open
        self.c_panel = GraphPanel(lambda: self._toggle_cab_graph(self.cab_graph))
        self.c_channel = QComboBox()
        for key, text in CHANNELS:
            self.c_channel.addItem(f"Canal: {text}", key)
        self.c_channel.currentIndexChanged.connect(self._edit_cab)
        self.c_panel.head.insertWidget(self.c_panel.head.count() - 1, self.c_channel)
        self.c_relabel = QCheckBox(t("Trocar o nome no display", "Change the name on the display"))
        self.c_relabel.toggled.connect(self._edit_cab)
        self.c_panel.extra.addWidget(self.c_relabel, 0, Qt.AlignBottom)
        self.c_label = []
        for j, lim in enumerate(core.LABEL_LIMITS):
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(label(f"Linha {j + 1}", "tiny"))
            cb = QComboBox()
            cb.setEditable(True)
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(lim + 1)
            cb.currentTextChanged.connect(self._edit_cab)
            col.addWidget(cb)
            self.c_panel.extra.addLayout(col)
            self.c_label.append(cb)
        self.c_panel.extra.addStretch(1)
        self.c_panel.note.setText(t("O CAB só tem 6 filtros: compare a curva ajustada com a do IR antes de usar. O erro é a "
                                  "diferença média (RMS) entre as duas curvas. O nome no display só pode usar textos que já "
                                  "existem no firmware (nomes de efeitos, CABs etc.).", "The CAB has only 6 filters: compare the fitted curve with the IR's before using it. The error is the average (RMS) difference between the two curves. The name on the display can only use texts that already exist in the firmware (effect names, CABs etc.)."))
        self.c_panel.hide()
        self.loading_cab = False
        return scroll

    # ------------------------------------------------------------ layout: right column
    def _flash_column(self):
        side, v = frame("sideRight", (20, 20, 20, 20), 16)
        side.setFixedWidth(350)
        v.addWidget(label(t("Gravar na pedaleira", "Flash to the pedal"), "h2"))
        self.summary = label("", "muted", wrap=True)
        v.addWidget(self.summary)
        self.steps = []
        for _ in range(3):
            row = QHBoxLayout()
            row.setSpacing(12)
            badge = label("", "stepBadge")
            badge.setFixedSize(28, 28)
            badge.setAlignment(Qt.AlignCenter)
            row.addWidget(badge, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(4)
            title = label("", "h3")
            text = label("", "stepText", wrap=True)
            status = label("", "stepStatus", wrap=True)
            for w in (title, text, status):
                col.addWidget(w)
            row.addLayout(col, 1)
            v.addLayout(row)
            self.steps.append((badge, title, text, status))
        self.btn_flash = QPushButton(t("Gerar imagem", "Build image"))
        self.btn_flash.setObjectName("primary")
        self.btn_flash.setMinimumHeight(44)
        self.btn_flash.clicked.connect(self._main_action)
        v.addWidget(self.btn_flash)
        self.progress = QProgressBar()
        self.progress.setObjectName("flashBar")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        v.addWidget(self.progress)
        row = QHBoxLayout()
        self.flash_note = label("", "faint", wrap=True)
        row.addWidget(self.flash_note, 1)
        self.pct = label("", "mono")
        row.addWidget(self.pct, 0, Qt.AlignTop)
        v.addLayout(row)
        self.btn_cancel = QPushButton(t("Cancelar", "Cancel"))
        self.btn_cancel.clicked.connect(self._ask_cancel)
        self.btn_cancel.hide()
        v.addWidget(self.btn_cancel)
        self.confirm, cv = frame("dangerBox", (14, 12, 14, 12), 8)
        cv.addWidget(label(t("Parar no meio da gravação?", "Stop in the middle of flashing?"), "h3"))
        cv.addWidget(label(t("A pedaleira fica sem firmware até gravar de novo. O carregador continua intacto, então dá "
                           "para tentar outra vez no modo de atualização.", "The pedal has no firmware until you flash again. The boot loader stays intact, so you can try again in update mode."), "dangerText", wrap=True))
        row = QHBoxLayout()
        keep = QPushButton(t("Continuar gravando", "Keep flashing"))
        keep.clicked.connect(lambda: (self.confirm.hide(), self.btn_cancel.show()))
        stop = QPushButton(t("Parar mesmo", "Stop anyway"))
        stop.setObjectName("danger")
        stop.clicked.connect(self._cancel)
        row.addWidget(keep)
        row.addWidget(stop)
        cv.addLayout(row)
        self.confirm.hide()
        v.addWidget(self.confirm)
        v.addStretch(1)
        links = QVBoxLayout()
        links.setSpacing(8)
        a = label(t(f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">Voltar ao firmware original</a>', f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">Back to the original firmware</a>'))
        a.linkActivated.connect(lambda _: self._flash_original())
        links.addWidget(a)
        b = label(t(f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">Como fazer o backup da flash</a>', f'<a href="#" style="color:{theme.ACCENT}; text-decoration:none">How to back up the flash</a>'))
        b.linkActivated.connect(lambda _: webbrowser.open(
            f"{REPO_DOCS}/{self.pedal.id}/docs/hardware/backup-flash.pt-BR.md"))
        links.addWidget(b)
        c = label(t(f'<a href="#" style="color:{theme.TEXT3}; text-decoration:none">Ver registro</a>', f'<a href="#" style="color:{theme.TEXT3}; text-decoration:none">View log</a>'))
        c.linkActivated.connect(lambda _: self.log.setVisible(not self.log.isVisible()))
        links.addWidget(c)
        v.addLayout(links)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(180)
        self.log.hide()
        v.addWidget(self.log)
        return side

    # ------------------------------------------------------------ pedal / updater
    @property
    def pedal(self):
        return PEDALS.get(self.win.cfg.get("pedal"), pedals.G3)

    def model(self):
        if self.fw is not None:
            return self.fw.model()
        if getattr(self, "_model_for", None) is not self.pedal:
            self._model, self._model_for = core.Model.load(self.pedal.model), self.pedal
        return self._model

    def refresh(self):
        """Called when the page is shown or the pedal changes."""
        p = self.pedal
        if self.fw is not None and self.fw.pedal is not p:
            self.fw = None
        path = self.win.cfg.get("updater", {}).get(p.id, "")
        if self.fw is None and path and not self.fw_task:
            self._load_updater(path)
        elif not path:
            self.updater_lbl.setText(t(f"✗ Nenhum updater. Indique o da {p.name} {p.firmware} em Configurações.", f"✗ No updater. Point to the {p.name} {p.firmware} one in Settings."))
            restyle(self.updater_lbl, "error")
        self._restore_flashed()
        self._fill_cabs()
        self._fill_nam()
        self._update_all()

    def _record_flash(self, pedal, kept):
        """settings.last_flash: what was just flashed on that pedal, so the next start shows it again."""
        try:
            sha = hashlib.sha256(Path(self.flashed_image).read_bytes()).hexdigest()
        except OSError:
            sha = ""
        rec = {"date": time.strftime("%d/%m/%Y %H:%M"), "original": bool(self.flash_original), "image": kept,
               "sha256": sha, "boost": pedal.id == "g3" and not self.flash_original and bool(self.win.cfg.get("g3_boost"))}
        if not self.flash_original and self.built_ref:
            rec["mode"], rec["project"], rec["nam"] = self.built_ref
        settings.set_last_flash(self.win.cfg, pedal.id, rec)
        self.restored_for = pedal.id

    def _flashed_project(self, p):
        """core.Project of the last image flashed on pedal p, or None. Settings from before 2.7 have no
        record: then the output folder's loader_project.json is taken when its IRs are the files the
        pedal's CabIR was flashed with (settings.rig)."""
        rec = settings.last_flash(self.win.cfg, p.id)
        if rec:
            if rec.get("original") or not rec.get("project"):
                return None
            try:
                return core.Project.from_json(rec["project"])
            except (ValueError, TypeError, KeyError):
                return None
        files = (settings.rig(self.win.cfg, p.id).get("ir_files") or {}).get("9")
        out = self.win.cfg.get("output")
        if not files or not out or settings.hosts(self.win.cfg, p.id).get(9, ("",))[0] != "cabir":
            return None
        try:
            pr = core.Project.load(Path(out) / "loader_project.json")
        except (OSError, ValueError, TypeError, KeyError):
            return None
        return pr if [ir.file_name() for ir in pr.irs] == list(files) else None

    def _restore_flashed(self):
        """At start and when the pedal changes (nothing unsaved): the CabIR list and CAB swaps of the
        last image flashed on the pedal."""
        p = self.pedal
        if self.restored_for == p.id or self.flashing or self.dirty:
            return
        self.restored_for = p.id
        pr = self._flashed_project(p)
        if pr is None or not (pr.irs or pr.cabs):
            return
        self.project = core.Project(irs=pr.irs[:self.model().nir_max], cabs=pr.cabs)
        self.fits = {}
        self.graph = None
        self.last_bin = None
        self._fill_cards()
        self.log_write(t(f"lista da última gravação na {p.name} carregada ({len(pr.irs)} IRs)",
                         f"list of the last flash on the {p.name} loaded ({len(pr.irs)} IRs)"))
        missing = [ir.file_name() for ir in pr.irs if not Path(ir.path).exists()]
        if missing:
            self.log_write(t("IRs não encontrados: ", "IRs not found: ") + ", ".join(missing))

    def _load_updater(self, path):
        if not Path(path).exists():
            self.updater_lbl.setText(t(f"✗ arquivo não encontrado: {short_path(path)}", f"✗ file not found: {short_path(path)}"))
            restyle(self.updater_lbl, "error")
            return
        self.updater_lbl.setText(t("lendo o updater...", "reading the updater..."))
        restyle(self.updater_lbl, "faint")
        task = Task(lambda: core.Firmware(path), self)
        self.fw_task = task

        def ok(fw):
            self.fw_task = None
            if fw.pedal is not self.pedal:
                self.updater_lbl.setText(t(f"✗ este updater é da {fw.pedal.name}, e a pedaleira escolhida é a "
                                         f"{self.pedal.name}", f"✗ this updater is for the {fw.pedal.name}, and the chosen pedal is the {self.pedal.name}"))
                restyle(self.updater_lbl, "error")
                return
            self.fw = fw
            self.updater_lbl.setText(t(f"●  Firmware {fw.pedal.name} {fw.pedal.firmware} original", f"●  Original {fw.pedal.name} {fw.pedal.firmware} firmware"))
            self.updater_lbl.setToolTip(path)
            restyle(self.updater_lbl, "ok")
            self._fill_cabs()
            self._update_all()

        def bad(e):
            self.fw_task = None
            self.updater_lbl.setText(f"✗ {e}")
            restyle(self.updater_lbl, "error")
        task.done.connect(ok)
        task.failed.connect(bad)
        task.start()

    def _pick_updater(self):
        start = self.win.cfg.get("updater", {}).get(self.pedal.id, "")
        path, _ = QFileDialog.getOpenFileName(self, t(f"Updater oficial da {self.pedal.name}", f"Official {self.pedal.name} updater"),
                                              str(Path(start).parent) if start else "", "Programas (*.exe)")
        if path:
            self.win.cfg.setdefault("updater", {})[self.pedal.id] = path
            settings.save(self.win.cfg)
            self.fw = None
            self._load_updater(path)

    def _pick_output(self):
        path = QFileDialog.getExistingDirectory(self, t("Pasta das imagens geradas", "Generated images folder"), self.win.cfg.get("output", ""))
        if not path:
            return False
        if core.inside_app(path):
            QMessageBox.warning(self, "PedalForge", t("Escolha uma pasta fora da pasta do PedalForge: "
                                "uma versão nova do programa substitui essa pasta.", "Choose a folder outside the PedalForge folder: a new version of the program replaces that folder."))
            return False
        self.win.cfg["output"] = path
        settings.save(self.win.cfg)
        return True

    # ------------------------------------------------------------ mode
    def _set_mode(self, key):
        self.mode = key
        self.mode_btns[key].setChecked(True)
        self.stack.setCurrentIndex(("cabir", "nam", "cab").index(key))
        if key == "cab":
            fitpool.warm()                   # start the fit's processes now, so the first IR doesn't wait for them
        if self.phase in ("done", "stopped", "error") and not self.flashing:
            self.phase = "idle"
            self.flash_original = False
        self._update_all()

    # ------------------------------------------------------------ IR cards
    def _fill_cards(self):
        irs = self.project.irs
        while len(self.cards) < len(irs):
            c = IRCard(self, len(self.cards))
            self.cards.append(c)
        while len(self.cards) > len(irs):
            c = self.cards.pop()
            c.setParent(None)
            c.deleteLater()
        for k, (c, ir) in enumerate(zip(self.cards, irs)):
            self.cards_box.insertWidget(k, c)
            c.fill(ir, k, len(irs), COLORS[k % len(COLORS)], self.graph == k)
            c.setEnabled(not self.flashing)
        self.empty.setVisible(not irs)
        if self.graph is not None and self.graph < len(irs):
            card = self.cards[self.graph]
            if self.graph_panel.parent() is not card:
                self.graph_panel.setParent(card)
                card.layout().addWidget(self.graph_panel)
            self.graph_panel.show()
            self._show_curves()
        else:
            self.graph = None
            self.graph_panel.hide()

    def _toggle_graph(self, k):
        self.graph = None if self.graph == k else k
        self._fill_cards()

    def _move(self, k, d):
        j = k + d
        irs = self.project.irs
        if 0 <= j < len(irs):
            irs[k], irs[j] = irs[j], irs[k]
            if self.graph in (k, j):
                self.graph = j if self.graph == k else k
            self._changed()
            self._fill_cards()
            self._update_all()

    def _remove(self, k):
        if 0 <= k < len(self.project.irs):
            del self.project.irs[k]
            if self.graph == k:
                self.graph = None
            elif self.graph is not None and self.graph > k:
                self.graph -= 1
            self._changed()
            self._fill_cards()
            self._update_all()

    def _set_taps(self, k, n, open_graph=False):
        if k is None or not 0 <= k < len(self.project.irs):
            return
        self.project.irs[k].taps = n
        if open_graph:
            self.graph = k
        self._changed()
        self._fill_cards()
        self._update_all()

    def _edit_card(self, k, lines, normalize, trim):
        ir = self.project.irs[k]
        changed_sound = (normalize, trim) != (ir.normalize, ir.trim_start)
        ir.lines, ir.normalize, ir.trim_start = lines, normalize, trim
        self.cards[k].lcd.set_lines(lines)
        self._changed()
        if changed_sound and self.graph == k:
            self._show_curves()
        self._update_all()

    def _edit_channel(self, *_):
        if self.graph is None or getattr(self, "_filling_graph", False):
            return
        self.project.irs[self.graph].channel = self.g_channel.currentData()
        self._changed()
        self._show_curves()

    def _add(self, files=None):
        if files is None:
            files, _ = QFileDialog.getOpenFileNames(self, t("Adicionar IRs", "Add IRs"),
                                                    self.win.cfg.get("ir_folder", ""), "IRs (*.wav)")
            if files:
                self.win.cfg["ir_folder"] = str(Path(files[0]).parent)
                settings.save(self.win.cfg)
        if not files:
            return
        room = self.model().nir_max - len(self.project.irs)
        if len(files) > room:
            QMessageBox.information(self, "PedalForge", t(f"A {self.pedal.name} aceita {self.model().nir_max} IRs no "
                                    f"CabIR. Só os primeiros {max(room, 0)} foram adicionados.", f"The {self.pedal.name} takes {self.model().nir_max} IRs in CabIR. Only the first {max(room, 0)} were added."))
            files = files[:max(room, 0)]
        c = self.win.cfg
        for path in files:
            self.project.irs.append(core.IR(path=path, lines=core.fit_lines(core.suggested_name(path)),
                                            taps=int(c["ir_taps"]), normalize=bool(c["ir_normalize"]),
                                            trim_start=bool(c["ir_trim"])))
        self._changed()
        self._fill_cards()
        self._update_all()

    def _changed(self):
        self.dirty = True
        self.last_bin = None
        if self.phase in ("built", "done", "stopped", "error") and not self.flashing:
            self.phase = "idle"
            self.flash_original = False                  # an edit drops a prepared original flash

    # ------------------------------------------------------------ curves (core.process in the background)
    @staticmethod
    def _key(ir, taps=None):
        return (ir.path, taps or ir.taps, ir.channel, ir.normalize, ir.trim_start)

    def _compute(self, ir, taps):
        key = self._key(ir, taps)
        if key in self.cache or key in self.pending:
            return
        self.pending.add(key)
        probe = core.IR(path=ir.path, lines=["X", "", ""], taps=taps, channel=ir.channel,
                        normalize=ir.normalize, trim_start=ir.trim_start)
        task = Task(lambda: core.process(probe), self)
        self.tasks.append(task)

        def finish(result):
            self.pending.discard(key)
            self.cache[key] = result
            self.tasks.remove(task)
            if self.graph is not None and self.graph < len(self.project.irs):
                cur = self.project.irs[self.graph]
                if cur.path == key[0] and self._key(cur)[2:] == key[2:]:
                    self._show_curves()
        task.done.connect(finish)
        task.failed.connect(finish)
        task.start()

    @staticmethod
    def _delta(full, cut):
        g = np.asarray(core.TAP_GRID, float)
        band = (g >= 100) & (g <= 8000)
        a, b = np.asarray(full, float)[band], np.asarray(cut, float)[band]
        ok = np.isfinite(a) & np.isfinite(b)
        return float(np.mean(np.abs((b - b.max()) - (a - a.max()))[ok])) if ok.any() else float("nan")

    def _show_curves(self):
        k = self.graph
        if k is None or k >= len(self.project.irs):
            return
        ir = self.project.irs[k]
        colour = COLORS[k % len(COLORS)]
        self._filling_graph = True
        self.g_channel.setCurrentIndex([c for c, _ in CHANNELS].index(ir.channel))
        self._filling_graph = False
        shown = [n for n in core.TAPS[::-1] if n in SHOWN_TAPS or n == ir.taps]
        for n in core.TAPS:
            self._compute(ir, n)
        main = self.cache.get(self._key(ir))
        for n, b in self.res_btns.items():
            b.setVisible(n in shown)
            b.setChecked(n == ir.taps)
            b.setStyleSheet(f"QPushButton#resOpt:checked {{ border-color: {colour}; }}")
            r = self.cache.get(self._key(ir, n))
            ms = br(f"{1000 * n / core.FS:.1f}")
            sub = t(f"{ms} ms · graves desde ~{core.FS / n:.0f} Hz\n", f"{ms} ms · lows from ~{core.FS / n:.0f} Hz\n")
            sub += br(f"Δ {self._delta(r['full_curve'], r['cut_curve']):.1f} dB") if isinstance(r, dict) else "Δ ..."
            b.setText(f"{n} pontos\n{sub}")
        self.graph_panel.legend.setText(t(f"- - IR original    ━ Na pedaleira ({ir.taps} pontos)    ─ Outras resoluções", f"- - Original IR    ━ On the pedal ({ir.taps} taps)    ─ Other resolutions"))
        if main is None:
            self.graph_panel.plot.set_curves(None, [], "calculando...")
            return
        if isinstance(main, Exception):
            self.graph_panel.plot.set_curves(None, [], f"✗ {main}")
            return
        curves = [(main["full_curve"], "#e8e9ec", 1.5, True, t("IR original", "Original IR")),
                  (main["cut_curve"], colour, 2.5, False, f"{ir.taps} pontos")]
        for n in shown:
            r = self.cache.get(self._key(ir, n))
            if n != ir.taps and isinstance(r, dict):
                curves.append((r["cut_curve"], "#5b5f6a", 1.2, False, str(n)))
        ch = t("estéreo", "stereo") if main["channels"] > 1 else "mono"
        self.graph_panel.plot.set_curves(core.TAP_GRID, curves,
                                         br(t(f"{main['fs']} Hz · {ch} · {main['duration_ms']:.0f} ms · cauda cortada "
                                            f"{main['tail_pct']:.2f}%", f"{main['fs']} Hz · {ch} · {main['duration_ms']:.0f} ms · tail cut {main['tail_pct']:.2f}%")))

    # ------------------------------------------------------------ space, summary and the flash panel
    def _space(self):
        art = len(self.fw.art()) if self.fw is not None and self.fw._art is not None else core.estimated_art(self.pedal)
        return self.model().space([ir.taps for ir in self.project.irs], art)

    def _summary_text(self):
        if self.mode == "nam":
            n = len(self.nam.irs)
            option = self.nam.option if self.nam.option in core.nam_options(self.pedal.id) else "full"
            opt = t("Completa", "Full") if option == "full" else t("Econômica", "Economy")
            return t("Vai na imagem: NAM {opt} (custo {cost:.0f})", "Goes in the image: NAM {opt} (cost {cost:.0f})").format(
                opt=opt, cost=core.nam_cost(option)) + (t(" com {n} IR(s)", " with {n} IR(s)").format(n=n) if n else "") + (
                t(", no lugar do {name}", ", in place of the {name}").format(name=dict(HOST_NAMES)[self.nam.host])
                + (t(" + CabIR com {k} IR(s) no lugar do {name}", " + CabIR with {k} IR(s) in place of the {name}").format(
                    k=len(self.project.irs), name=dict(HOST_NAMES)[self.nam.cabir_host]) if self.nam.with_cabir else "")
                if self.pedal.id == "g5" else "")
        parts = []
        if self.project.irs:
            parts.append(t(f"CabIR com {len(self.project.irs)} IR(s)", f"CabIR with {len(self.project.irs)} IR(s)"))
        if self.project.cabs:
            parts.append("CAB " + ", ".join(str(n) for n in sorted(self.project.cabs)) + " trocado(s)")
        return t("Vai na imagem: ", "Goes in the image: ") + (" + ".join(parts) if parts else t("nada ainda (adicione IRs ou troque um CAB)", "nothing yet (add IRs or swap a CAB)"))

    def _label_error(self):
        if self.fw is None:
            return None
        for n, swap in self.project.cabs.items():
            if swap.label:
                error = core.validate_lines(swap.label, core.LABEL_LIMITS)
                missing = [x for x in swap.label if x and not self.fw.text_exists(x)]
                if error or missing:
                    return t(f"Rótulo do CAB {n}: ", f"CAB {n} label: ") + (error or t("textos que não existem no firmware: ", "texts that do not exist in the firmware: ") + ", ".join(missing))
        return None

    def problem(self):
        """Why the image cannot be built now, or None."""
        if self.fw is None:
            return t("Indique o updater oficial em Configurações.", "Point to the official updater in Settings.")
        if self.mode == "nam":
            if self.pedal.id not in ("g3", "g5"):
                return t("O NAM ainda não existe nesta pedaleira.", "NAM does not exist on this pedal yet.")
            if len(self.nam.irs) > core.nam_max_irs(self.pedal.id):
                return t("Cabem {n} IRs no NAM desta pedaleira: tire alguns.",
                         "This pedal's NAM takes {n} IRs: remove some.").format(n=core.nam_max_irs(self.pedal.id))
            if not self.nam.capture:
                return t("Escolha uma captura .nam.", "Choose a .nam capture.")
            if not Path(self.nam.capture).exists():
                return t("A captura não foi encontrada.", "The capture was not found.")
            _, err = self._nam_check()
            if err:
                return err
            if self.pedal.id == "g5" and (err := self._nam_g5_problem()):
                return err
            missing = [Path(p).name for p in self.nam.irs if not Path(p).exists()]
            return t("IRs não encontrados: ", "IRs not found: ") + ", ".join(missing) if missing else None
        if not self.project.irs and not self.project.cabs:
            return t("Adicione IRs ao CabIR ou troque um CAB.", "Add IRs to CabIR or swap a CAB.")
        if self._space()["free"] < 0:
            return t("Os IRs não cabem: tire um IR ou use menos pontos.", "The IRs do not fit: remove an IR or use fewer taps.")
        return next((f"{ir.file_name()}: {e}" for ir in self.project.irs if (e := core.validate_lines(ir.lines))),
                    None) or self._label_error()

    def _update_all(self):
        self._fill_on_pedal()
        m = self.model()
        n = len(self.project.irs)
        self.mode_btns["cabir"].setText(t(f"CabIR\nAté {m.nir_max} IRs como efeito", f"CabIR\nUp to {m.nir_max} IRs as an effect"))
        self.mode_btns["nam"].setText(t("NAM\nUma captura A2 Lite", "NAM\nAn A2 Lite capture"))
        self.mode_btns["nam"].setEnabled(self.pedal.id in ("g3", "g5"))
        cabs = len(self.project.cabs)
        self.mode_btns["cab"].setText(t("IR no lugar de um CAB\n", "IR in place of a CAB\n") + (f"{cabs} CAB(s) trocado(s)" if cabs else
                                                                    t("Sem efeito novo", "No new effect")))
        room = self._space()
        base = room["total"] - sum(room["per_ir"])
        parts = [(base, "#5b6270", t(f"Código, filtros, nomes e arte: {thousands(base)} B", f"Code, filters, names and art: {thousands(base)} B"))]
        parts += [(b, COLORS[k % len(COLORS)], f"{ir.file_name()}: {ir.taps} pontos, {thousands(b)} B")
                  for k, (b, ir) in enumerate(zip(room["per_ir"], self.project.irs))]
        self.space_bar.set_parts(parts, room["limit"])
        self.space_used.setText(t(f"{thousands(room['total'])} de {thousands(room['limit'])} B", f"{thousands(room['total'])} of {thousands(room['limit'])} B"))
        full = room["free"] < 0
        self.space_note.setText(t(f"· {n} de {m.nir_max} IRs · ", f"· {n} of {m.nir_max} IRs · ") + (f"faltam {thousands(-room['free'])} B" if full else
                                                                 t(f"{thousands(room['free'])} B livres", f"{thousands(room['free'])} B free")))
        restyle(self.space_note, "error" if full else "muted")
        self.btn_add.setEnabled(n < m.nir_max and not self.flashing)
        for b in (self.btn_open, self.btn_save):
            b.setEnabled(not self.flashing)
        self.summary.setText(self._summary_text())
        self._refresh_flash()

    def _refresh_flash(self):
        p = self.pedal
        official = self.win.cfg["flash_method"] == "official"
        ph = self.phase
        stage = {"idle": 0, "built": 1, "searching": 1, "erasing": 2, "writing": 2, "stopped": 2, "error": 2,
                 "done": 3}[ph]
        orig = self.flash_original
        texts = [
            (t("Gerar a imagem", "Build the image") if not orig else t("Firmware original", "Original firmware"),
             t("Confere a imagem, o espaço livre e o fim da área do firmware a partir do firmware original.", "Checks the image, the free room and the end of the firmware area from the original firmware."),
             t("✓ Firmware original da Zoom", "✓ Zoom's original firmware") if orig and stage > 0 else t("✓ Imagem gerada e conferida", "✓ Image built and checked") if stage > 0
             else "", "ok"),
            (t("Modo de atualização", "Update mode"), t(f"Pedaleira desligada: {p.update_mode_steps()}", f"{p.update_mode_steps()}"),
             t("Procurando a pedaleira na USB...", "Looking for the pedal on USB...") if ph == "searching" else
             t(f"✓ {p.name} encontrada no modo de atualização", f"✓ {p.name} found in update mode") if stage >= 2 and ph not in ("error",) else "",
             "muted" if ph == "searching" else "ok"),
            (t("Abrir o updater da Zoom", "Open Zoom's updater") if official else t("Gravar pela USB", "Flash over USB"),
             t("Abre uma cópia do updater oficial com a sua imagem; nele, clique em Execute.", "Opens a copy of the official updater with your image; in it, click Execute.") if official else
             t("O PedalForge grava direto, bloco a bloco, e confere cada um. Nenhum programa da Zoom é aberto.", "PedalForge writes directly, block by block, and checks each one. No Zoom program is opened."),
             t("Não desligue nem tire o cabo.", "Do not turn it off or unplug the cable.") if ph in ("erasing", "writing") else t("✓ Firmware gravado", "✓ Firmware flashed") if ph == "done"
             else "", "warn" if ph in ("erasing", "writing") else "ok"),
        ]
        for k, ((badge, title, text, status), (tt, x, s, style)) in enumerate(zip(self.steps, texts)):
            badge.setText("✓" if k < stage else str(k + 1))
            restyle(badge, "stepBadgeOn" if k <= min(2, stage) else "stepBadge")
            title.setText(tt)
            text.setText(x)
            status.setText(s)
            status.setVisible(bool(s))
            restyle(status, {"ok": "stepOk", "muted": "stepStatus", "warn": "stepWarn"}[style])
        problem = None if orig else self.problem()
        busy = ph in ("searching", "erasing", "writing")
        label_, note, note_style = {
            "idle": (t("Gerar imagem", "Build image"), problem or t("Nada é gravado até o passo 3.", "Nothing is flashed until step 3."), "error" if problem else "faint"),
            "built": (t("Abrir o updater da Zoom", "Open Zoom's updater") if official else t("Gravar na pedaleira", "Flash to the pedal"),
                      t("Tudo pronto. A gravação leva cerca de 1 minuto.", "All set. Flashing takes about 1 minute.") if not official else
                      t("Tudo pronto. Coloque a pedaleira no modo de atualização.", "All set. Put the pedal in update mode."), "faint"),
            "searching": ("Gravando...", t("Procurando a pedaleira...", "Looking for the pedal..."), "muted"),
            "erasing": ("Gravando...", t("Apagando a flash da pedaleira (pode demorar um pouco)...", "Erasing the pedal's flash (it may take a while)..."), "muted"),
            "writing": ("Gravando...", self.flash_note.text(), "muted"),
            "stopped": (t("Gravar de novo", "Flash again"), t("Gravação interrompida. Grave de novo antes de desligar a pedaleira.", "Flashing stopped. Flash again before turning the pedal off."), "warn"),
            "error": (t("Gravar de novo", "Flash again"), self.flash_note.text(), "error"),
            "done": (t("Gravar outra imagem", "Flash another image"), t("Gravação concluída e conferida. Desligue e ligue a pedaleira.", "Flashing done and checked. Turn the pedal off and on."), "ok"),
        }[ph]
        if getattr(self, "_building", False):
            label_, note, note_style = "Gerando...", t("Gerando a imagem...", "Building the image..."), "muted"
        self.btn_flash.setText(label_)
        self.btn_flash.setEnabled(not busy and not getattr(self, "_building", False) and
                                  (ph != "idle" or problem is None) and self.fw is not None)
        self.flash_note.setText(note)
        restyle(self.flash_note, note_style)
        self.progress.setVisible(ph in ("erasing", "writing", "stopped", "done", "error") and not official)
        restyle(self.progress, "flashBarDone" if ph == "done" else "flashBarStop" if ph in ("stopped", "error")
                else "flashBar")
        if ph not in ("writing", "done", "stopped", "error"):
            self.pct.setText("")
        if not busy:
            self.btn_cancel.hide()
            self.confirm.hide()

    def tasks_running(self):
        return getattr(self, "_building", False)

    # ------------------------------------------------------------ IR in place of a CAB
    def _fill_cabs(self):
        """Fills the 22 CAB rows, shows the ones the filter asks for and puts the graph under the open row."""
        self.loading_cab = True
        names = self.fw.cab_names() if self.fw is not None else [("", "", "")] * core.N_CABS
        paths = []
        for p in [ir.path for ir in self.project.irs] + [s.path for s in self.project.cabs.values()]:
            if p not in paths:
                paths.append(p)
        only_swapped = self.c_filter.checkedId() == 1
        enabled = self.fw is not None and not self.flashing
        swapped = len(self.project.cabs)
        self.c_filter_btns[1].setText(t(f"Só os trocados ({swapped})", f"Only the swapped ones ({swapped})"))
        self.c_count.setText(t(f"{swapped} de {core.N_CABS}", f"{swapped} of {core.N_CABS}"))
        if self.cab_graph is not None and self.cab_graph not in self.project.cabs:
            self.cab_graph = None
        for n, r in enumerate(self.c_rows):
            swap = self.project.cabs.get(n)
            orig = " ".join(x for x in names[n] if x) or "—"
            lines = swap.label if swap is not None and swap.label else list(names[n])
            err, bad = self._cab_err(n, swap)
            r.fill(orig, swap, lines, paths, self.cab_graph == n, err, bad, enabled)
            r.set_fitting(self.fit_prog.get(n) if swap is not None else None)
            if swap is not None and n not in self.fit_prog:
                r.set_err(err, bad)
            r.setVisible(not only_swapped or swap is not None)
        self.c_empty.setVisible(only_swapped and not swapped)
        if self.fw is not None:
            texts = self.fw.firmware_texts()
            for cb in self.c_label:
                cur = cb.currentText()
                cb.blockSignals(True)
                cb.clear()
                cb.addItem("")
                cb.addItems(texts)
                cb.setCurrentText(cur)
                cb.blockSignals(False)
        err = self._label_error()
        self.c_error.setText(f"✗ {err}" if err else "")
        self.c_error.setVisible(bool(err))
        self.loading_cab = False
        self._place_cab_panel()

    def _cab_err(self, n, swap):
        """The text of the row's error pill and whether it is high, or (None, False) while there is none."""
        if swap is None:
            return None, False
        adj = self.fits.get(n)
        if not core.fit_still_valid(adj, swap):
            self._fit(n, swap)
            return None, False                            # the row shows the fit's progress bar instead
        return br(f"Erro {adj['rms_error_db']:.1f} dB"), adj["rms_error_db"] > 2.5

    def _place_cab_panel(self):
        n = self.cab_graph
        swap = self.project.cabs.get(n) if n is not None else None
        if swap is None:
            self.cab_graph = None
            self.c_panel.hide()
            return
        row = self.c_rows[n]
        if self.c_panel.parent() is not row:
            self.c_panel.setParent(row)
            row.layout().addWidget(self.c_panel)
        self.loading_cab = True
        self.c_channel.setCurrentIndex([k for k, _ in CHANNELS].index(swap.channel))
        self.c_relabel.setChecked(bool(swap.label))
        lines = swap.label or list(self.fw.cab_names()[n])
        for cb, text in zip(self.c_label, lines):
            cb.setCurrentText(text)
            cb.setEnabled(bool(swap.label))
        self.loading_cab = False
        self.c_panel.show()
        self._show_cab()

    def _cab_ir_chosen(self, n):
        data = self.c_rows[n].ir.currentData()
        if data == "?":
            path, _ = QFileDialog.getOpenFileName(self, t(f"IR para o CAB {n}", f"IR for CAB {n}"), self.win.cfg.get("ir_folder", ""),
                                                  "IRs (*.wav)")
            if not path:
                self._fill_cabs()
                return
            self.win.cfg["ir_folder"] = str(Path(path).parent)
            settings.save(self.win.cfg)
            data = path
        if not data:
            self._undo_cab(n)
            return
        old = self.project.cabs.get(n)
        if old is not None and old.path == data:
            return
        self.project.cabs[n] = core.CabSwap(data, channel=old.channel if old else "left",
                                            label=old.label if old else None)
        self.fits.pop(n, None)
        self._changed()
        self._fill_cabs()
        self._update_all()

    def _undo_cab(self, n):
        if self.project.cabs.pop(n, None) is None:
            return
        self.fits.pop(n, None)
        if self.cab_graph == n:
            self.cab_graph = None
        self._changed()
        self._fill_cabs()
        self._update_all()

    def _toggle_cab_graph(self, n):
        self.cab_graph = None if self.cab_graph == n or n not in self.project.cabs else n
        self._fill_cabs()

    def _edit_cab(self, *_):
        n = self.cab_graph
        swap = self.project.cabs.get(n) if n is not None else None
        if swap is None or self.loading_cab:
            return
        channel = self.c_channel.currentData()
        refit = channel != swap.channel
        if refit:
            swap.channel = channel
            self.fits.pop(n, None)
        for cb in self.c_label:
            cb.setEnabled(self.c_relabel.isChecked())
        swap.label = [cb.currentText().strip() for cb in self.c_label] if self.c_relabel.isChecked() else None
        self._changed()
        r = self.c_rows[n]
        r.lcd.set_lines(swap.label or list(self.fw.cab_names()[n]))
        r.sub.setText(f"← {Path(swap.path).name}" + (t(" · nome trocado no display", " · name changed on the display") if swap.label else ""))
        err, bad = self._cab_err(n, swap)
        r.set_fitting(self.fit_prog.get(n))
        r.set_err(err, bad)
        lerr = self._label_error()
        self.c_error.setText(f"✗ {lerr}" if lerr else "")
        self.c_error.setVisible(bool(lerr))
        self._show_cab()
        self._update_all()

    def _show_cab(self):
        n = self.cab_graph
        swap = self.project.cabs.get(n) if n is not None else None
        if swap is None:
            return
        adj = self.fits.get(n)
        if not core.fit_still_valid(adj, swap):
            self._fit(n, swap)
            self.c_panel.plot.set_curves(None, [], self._fit_text(n))
            return
        self.c_panel.plot.set_curves(adj["tap_grid"], [(adj["target_curve"], "#e8e9ec", 1.5, True, "IR"),
                                                       (adj["fit_curve"], theme.ACCENT, 2.5, False, "CAB ajustado (6 filtros)"),
                                                       (adj["original_curve"], "#5b5f6a", 1.2, False, t("CAB original", "Original CAB"))],
                                     br(t(f"Erro {adj['rms_error_db']:.1f} dB · {adj['max_error_db']:.1f} dB no pior ponto", f"Error {adj['rms_error_db']:.1f} dB · {adj['max_error_db']:.1f} dB at the worst point")))
        self.c_panel.plot.setToolTip(br(t(f"estabilidade dos filtros: {adj['max_pole_radius']:.4f}", f"filter stability: {adj['max_pole_radius']:.4f}")))

    def _fit_text(self, n):
        done, total = self.fit_prog.get(n, (0, 1))
        return f"ajustando o CAB ao IR... {round(100 * done / max(1, total))}%"

    def _fit(self, n, swap):
        key = (n, swap.path, swap.channel)
        if key in self.fitting:
            return
        self.fitting.add(key)
        fw, probe = self.fw, core.CabSwap(swap.path, swap.channel)
        task = Task(None, self)
        task.fn = lambda: core.fit_cab(fw, probe, n, progress=task.progress.emit, pool=fitpool.get(),
                                       cache_dir=fitpool.CACHE_DIR)
        self.tasks.append(task)
        self.fit_prog[n] = (0, core.RESTARTS_CAB)
        self.c_rows[n].set_fitting(self.fit_prog[n])

        def step(done, total):
            if n not in self.fit_prog:
                return
            self.fit_prog[n] = (done, total)
            self.c_rows[n].set_fitting(self.fit_prog[n])
            if self.cab_graph == n and n not in self.fits:
                self.c_panel.plot.set_curves(None, [], self._fit_text(n))

        def end(result):
            self.fitting.discard(key)
            self.tasks.remove(task)
            if not any(k[0] == n for k in self.fitting):
                self.fit_prog.pop(n, None)
                self.c_rows[n].set_fitting(None)
            if isinstance(result, Exception):
                self.log_write(f"CAB {n}: {result}")
                self.c_rows[n].set_err(t("✗ erro no ajuste", "✗ fit error"), True, str(result))
                if self.cab_graph == n:
                    self.c_panel.plot.set_curves(None, [], f"✗ {result}")
                return
            cur = self.project.cabs.get(n)
            if cur is not None and core.fit_still_valid(result, cur):
                self.fits[n] = result
                err, bad = self._cab_err(n, cur)
                self.c_rows[n].set_err(err, bad)
                if self.cab_graph == n:
                    self._show_cab()
        task.progress.connect(step)
        task.done.connect(end)
        task.failed.connect(end)
        task.start()

    # ------------------------------------------------------------ project
    def _open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, t("Abrir projeto", "Open project"), self.win.cfg.get("project", ""),
                                              t("Projetos do loader (*.json)", "Loader projects (*.json)"))
        if not path:
            return
        try:
            pr = core.Project.load(path)
        except Exception as e:                                       # noqa: BLE001
            QMessageBox.critical(self, "PedalForge", t(f"Não consegui abrir o projeto:\n{e}", f"Could not open the project:\n{e}"))
            return
        missing = [ir.file_name() for ir in pr.irs if not Path(ir.path).exists()]
        missing += [Path(s.path).name for s in pr.cabs.values() if not Path(s.path).exists()]
        self.project = core.Project(irs=pr.irs[:self.model().nir_max], cabs=pr.cabs)
        self.fits = {}
        self.graph = None
        self.win.cfg["project"] = path
        settings.save(self.win.cfg)
        self._changed()
        self._fill_cards()
        self._fill_cabs()
        self._update_all()
        self.log_write(t(f"projeto aberto: {path}", f"project opened: {path}") + (f" ({len(pr.cabs)} CAB(s) trocado(s))" if pr.cabs else ""))
        if missing:
            QMessageBox.warning(self, "PedalForge", t("Estes IRs não foram encontrados:\n", "These IRs were not found:\n") + "\n".join(missing))

    def load_project(self, project):
        """For tests and other pages: show this project."""
        self.project = project
        self.graph = None
        self._changed()
        self._fill_cards()
        self._fill_cabs()
        self._update_all()

    def _save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, t("Salvar projeto", "Save project"), self.win.cfg.get("project", "") or
                                              "projeto_loader.json", t("Projetos do loader (*.json)", "Loader projects (*.json)"))
        if path:
            self.project.save(path)
            self.win.cfg["project"] = path
            settings.save(self.win.cfg)
            self.log_write(t(f"projeto salvo: {path}", f"project saved: {path}"))

    # ------------------------------------------------------------ build and write
    def log_write(self, text):
        self.log.appendPlainText(text)

    def _main_action(self):
        """The big button: build, then write; after an interruption write again; after the end start over."""
        if self.phase == "idle":
            self.flash_original = False
            self._build()
        elif self.phase in ("built", "stopped", "error"):
            self._flash()
        elif self.phase == "done":
            self.phase = "idle"
            self.flash_original = False
            self._update_all()

    def _build(self, then=None):
        out = self.win.cfg.get("output", "")
        if not out or not Path(out).is_dir():
            if not self._pick_output():
                return
            out = self.win.cfg["output"]
        self._building = True
        self._update_all()
        self.log_write(t("gerando a imagem...", "building the image..."))
        fw, project = self.fw, core.Project(irs=list(self.project.irs), cabs=dict(self.project.cabs))
        fits = dict(self.fits)
        boost = self.pedal.id == "g3" and bool(self.win.cfg.get("g3_boost"))   # Configurações: 372 MHz
        if boost:
            self.log_write(t("processamento liberado ligado (Configurações): 372 MHz, limite 260",
                             "unlocked processing on (Settings): 372 MHz, limit 260"))
        task = Task(None, self)
        mode, nam_json = self.mode, None
        if self.mode == "nam":
            nam = core.NamProject.from_json(self.nam.to_json())
            if nam.option not in core.nam_options(self.pedal.id):
                nam.option = "full"
            kind = f"nam_{nam.option}"
            irs = [" ".join(x for x in n if x) for n in nam.names]
            g5 = self.pedal.id == "g5"
            hosts = {nam.host if g5 else 9: (kind, irs)}
            meta = self._nam_check()[0] or {}
            rig = {"nam": Path(nam.capture).stem, "label": nam.label if g5 else "",
                   "meta": {k: str(meta[k]) for k in ("name", "gear_make", "gear_model", "gear_type", "tone_type")
                            if meta.get(k)},
                   "ir_files": {str(nam.host if g5 else 9): [Path(x).name for x in nam.irs]}}
            cabir_irs = list(project.irs) if g5 and nam.with_cabir else None
            if cabir_irs:
                hosts[nam.cabir_host] = ("cabir", [" ".join(x for x in ir.lines if x) for ir in cabir_irs])
                rig["ir_files"][str(nam.cabir_host)] = [ir.file_name() for ir in cabir_irs]
                if 9 not in hosts:
                    hosts[9] = ("vazio", None)
            elif not g5 or nam.host != 9:
                nam.with_cabir = False
            nam_json = nam.to_json()
            task.fn = lambda: core.generate_nam(fw, nam, out, pool=fitpool.get(), cache_dir=fitpool.CACHE_DIR,
                                                log=task.message.emit, cabir_irs=cabir_irs, boost=boost)[0]
        else:
            kind = "cabir" if project.irs else None
            irs = [" ".join(x for x in ir.lines if x) for ir in project.irs]
            hosts = {9: (kind, irs)} if kind else None
            rig = {"ir_files": {"9": [ir.file_name() for ir in project.irs]}} if kind else None
            task.fn = lambda: core.generate(fw, project, out, fits=fits, log=task.message.emit, boost=boost)
        task.message.connect(self.log_write)

        def ok(path):
            self._building = False
            self.built_kind = kind
            self.built_irs = irs
            self.built_hosts = hosts
            self.built_rig = rig
            self.built_ref = (mode, project.to_json(), nam_json)
            self.last_bin = Path(path)
            self.dirty = False
            self.phase = "built"
            self.log_write(t(f"imagem gerada: {path}", f"image built: {path}"))
            self._update_all()
            if then:
                then()

        def bad(e):
            self._building = False
            self.log_write(f"ERRO: {e}")
            self._update_all()
            QMessageBox.critical(self, "PedalForge", t(f"A imagem não foi gerada:\n{e}", f"The image was not built:\n{e}"))
        task.done.connect(ok)
        task.failed.connect(bad)
        self.tasks.append(task)
        task.start()

    def _original_bin(self):
        """The original firmware from the updater, written next to the other images."""
        out = Path(self.win.cfg.get("output") or settings.DIR / "imagens") / "original"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{self.pedal.id}_{self.pedal.firmware}_original.bin"
        if not path.exists() or path.read_bytes() != self.fw.blob:
            path.write_bytes(self.fw.blob)
        return path

    def _flash_original(self):
        if self.flashing:
            return
        if self.fw is None:
            QMessageBox.information(self, "PedalForge", t("Indique o updater oficial em Configurações: o firmware "
                                    "original sai dele.", "Point to the official updater in Settings: the original firmware comes from it."))
            return
        # only prepared: the flash button flashes it, any other change to the image drops it (_changed)
        self.flash_original = True
        self.phase = "built"
        self.log_write(t("próxima gravação: firmware original", "next flash: original firmware"))
        self._update_all()

    def _confirm_replaced(self, pedal):
        """Before flashing a PedalForge image: which pedal effects it replaces or empties, with
        "Não avisar novamente" (Configurações turns it back on). True = go on."""
        lost = replaced_effects(pedal.id, self.built_hosts)
        boost = pedal.id == "g3" and bool(self.win.cfg.get("g3_boost"))
        if not self.win.cfg.get("warn_replaced", True) or not (lost or boost):
            return True
        lines = "\n".join(f"  •  {a}  →  {b}" for a, b in lost)
        text = (t("Esta imagem substitui efeitos da pedaleira:\n\n", "This image replaces pedal effects:\n\n") + lines + "\n\n" +
                t("Os patches que usam esses efeitos passam a tocar o efeito novo no lugar (ou ficam sem ele, onde virar "
                  "\"Vazio\"); os patches em si não são apagados. Para ter os efeitos originais de volta, grave o firmware "
                  "original (página Firmware).",
                  "Patches that use these effects play the new effect in their place (or go without it where it becomes "
                  "\"Empty\"); the patches themselves are not deleted. To get the original effects back, flash the "
                  "original firmware (Firmware page).")) if lost else ""
        if boost:
            text += ("\n\n" if text else "") + t("Processamento liberado (Configurações): a G3 vai rodar a 372 MHz, "
                                                 "com limite de DSP 260.", "Unlocked processing (Settings): the G3 will "
                                                 "run at 372 MHz, with a DSP limit of 260.")
        box = QMessageBox(QMessageBox.Warning, t(f"Antes de gravar na {pedal.name}", f"Before flashing the {pedal.name}"),
                          text, parent=self)
        dont = QCheckBox(t("Não avisar novamente", "Don't warn me again"))
        box.setCheckBox(dont)
        go = box.addButton(t("Continuar", "Continue"), QMessageBox.AcceptRole)
        box.addButton(t("Cancelar", "Cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            return False
        if dont.isChecked():
            self.win.cfg["warn_replaced"] = False
            settings.save(self.win.cfg)
            self.win.settings_page.refresh()
        return True

    def _flash(self):
        if sys.platform not in ("win32", "darwin"):  # flashed over CoreMIDI on a G5 (14/12/2026); ALSA never tried
            QMessageBox.information(self, "PedalForge", t(
                "Gravar o firmware ainda não foi testado neste sistema. Gere a imagem aqui e grave a partir de um "
                "PC com Windows ou de um Mac; o editor de patches funciona normalmente.",
                "Flashing firmware has not been tested on this system yet. Build the image here and flash it from "
                "a Windows PC or a Mac; the patch editor works as usual."))
            return
        if sys.platform == "darwin" and self.win.cfg["flash_method"] == "official":
            QMessageBox.information(self, "PedalForge", t(
                "O updater oficial da Zoom é um programa de Windows. No Mac, escolha gravar pela USB em Configurações.",
                "Zoom's official updater is a Windows program. On a Mac, choose flashing over USB in Settings."))
            return
        original = self.flash_original
        if original:
            image = self._original_bin()
        elif not self.last_bin or not self.last_bin.exists():
            self._build(then=self._flash)
            return
        else:
            image = self.last_bin
        import update as upd
        try:
            firmware, secs, exe, _mode, pedal = upd.prepare(image, self.fw.path)
        except Exception as e:                                       # noqa: BLE001
            QMessageBox.critical(self, "PedalForge", t(f"Imagem recusada:\n{e}", f"Image refused:\n{e}"))
            return
        if self.win.cfg["flash_method"] == "official":
            self._open_official(upd, firmware, exe, pedal, image)
            return
        if not original and not self._confirm_replaced(pedal):
            return
        self.flashed_image = image
        warn = t("\n\nFirmware original: tira o NAM, o CabIR e as trocas de CAB, e os efeitos que eles substituíram "
                 "voltam. Os patches não são apagados; os que usavam o NAM ou o CabIR voltam a tocar o efeito original "
                 "nesse slot.", "\n\nOriginal firmware: it removes NAM, CabIR and the CAB swaps, and the effects they "
                 "replaced come back. Patches are not deleted; the ones that used NAM or CabIR play the original effect "
                 "in that slot again.") if original else "" if self.model().tested else (t("\n\nATENÇÃO: esta versão do CabIR ainda não foi testada num "
                                                           "pedal real. Tenha o backup da flash antes de continuar.", "\n\nWARNING: this CabIR version has not been tested on a real pedal yet. Have the flash backup before going on."))
        box = QMessageBox(QMessageBox.Question, t(f"Gravar na {pedal.name}", f"Flash to the {pedal.name}"),
                          t(f"A pedaleira está no modo de atualização (passo 2)?\n{pedal.update_mode_steps()}\n\n"
                          f"Não desconecte o USB durante a gravação. Se algo der errado, a pedaleira continua no modo "
                          f"de atualização e basta gravar de novo.{warn}", f"Is the pedal in update mode (step 2)?\n{pedal.update_mode_steps()}\n\nDo not unplug the USB while flashing. If something goes wrong, the pedal stays in update mode and you just flash again.{warn}"), parent=self)
        box.setDetailedText(upd.summary(image, firmware, secs, pedal))
        go = box.addButton(t("Gravar", "Flash"), QMessageBox.AcceptRole)
        box.addButton(t("Cancelar", "Cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            return                             # an original flash stays prepared ("Remover..." undoes it)
        self.win.live.disconnect()             # the editor holds the MIDI port: free it for the write
        self.flashing = True
        self.cancel_flag = False
        self.phase = "searching"
        self.win.set_busy(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.btn_cancel.show()
        self.btn_cancel.setEnabled(True)
        self._fill_cards()
        self._fill_cabs()
        self._update_all()
        self.btn_cancel.show()
        self.log_write(t(f"gravando na {pedal.name} pela USB...", f"flashing the {pedal.name} over USB..."))
        self.flash_lines = [time.strftime("%d/%m/%Y %H:%M:%S"), t(f"imagem: {image}", f"image: {image}"),
                            upd.summary(image, firmware, secs, pedal), ""]
        port = self.win.cfg.get("midi_port") or "ZOOM"
        task = Task(None, self)
        task.fn = lambda: zoom_usb.write(firmware, pedal, progress=task.progress.emit, log=task.message.emit,
                                         cancelled=lambda: self.cancel_flag, port_name=port)
        task.message.connect(self._flash_log)
        task.progress.connect(self._flash_progress)
        task.done.connect(lambda _: self._flash_end(None, pedal))
        task.failed.connect(lambda e: self._flash_end(e, pedal))
        self.tasks.append(task)
        task.start()

    def _open_official(self, upd, firmware, exe, pedal, image):
        box = QMessageBox(QMessageBox.Question, t("Updater da Zoom", "Zoom updater"),
                          t(f"O PedalForge vai abrir uma cópia do updater oficial com a sua imagem.\n\n"
                          f"1. Coloque a pedaleira no modo de atualização.\n{pedal.update_mode_steps()}\n\n"
                          f"2. No updater, clique em Execute e espere terminar.", f"PedalForge will open a copy of the official updater with your image.\n\n1. Put the pedal in update mode.\n{pedal.update_mode_steps()}\n\n2. In the updater, click Execute and wait for it to finish."), parent=self)
        go = box.addButton(t("Abrir o updater", "Open the updater"), QMessageBox.AcceptRole)
        box.addButton(t("Cancelar", "Cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            return
        self.win.live.disconnect()             # the updater needs the MIDI port
        dest = upd.open_updater(firmware, exe, pedal)
        self.log_write(t(f"updater aberto: {dest}", f"updater opened: {dest}"))
        self._keep_image(image)
        self.phase = "done"
        self._update_all()
        self.flash_note.setText(t("Updater da Zoom aberto: clique em Execute nele e espere o \"Complete!\".", "Zoom updater open: click Execute in it and wait for \"Complete!\"."))

    def _keep_image(self, image):
        """Configurações > "Guardar cada imagem gravada": a dated copy in <output>/gravadas."""
        if not self.win.cfg["keep_images"] or not self.win.cfg.get("output"):
            return ""
        dest = Path(self.win.cfg["output"]) / t("gravadas", "kept")
        dest.mkdir(parents=True, exist_ok=True)
        what = "original" if self.flash_original else f"{len(self.project.irs)}irs_{len(self.project.cabs)}cabs"
        copy = dest / f"{time.strftime('%Y%m%d-%H%M%S')}_{self.pedal.id}_{what}.bin"
        shutil.copy2(image, copy)
        return str(copy)

    def _save_flash_log(self, result):
        try:
            settings.LOGS.mkdir(parents=True, exist_ok=True)
            (settings.LOGS / "ultima_gravacao.txt").write_text(
                "\n".join(getattr(self, "flash_lines", []) + ["", result]), encoding="utf-8")
        except OSError:
            pass

    def _flash_log(self, text):
        self.log_write(text)
        getattr(self, "flash_lines", []).append(text)
        if "apagando" in text and self.phase == "searching":
            self.phase = "erasing"
            self._refresh_flash()

    def _flash_progress(self, done, total):
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        if done:
            self.phase = "writing"
            self.flash_note.setText(t(f"Bloco {done} de {total} · endereço "
                                    f"0x{self.pedal.flash_image + done * zoom_usb.CHUNK:X}", f"Block {done} of {total} · address 0x{self.pedal.flash_image + done * zoom_usb.CHUNK:X}"))
            self.pct.setText(f"{round(100 * done / total)}%")
            self._refresh_flash()
        elif self.phase == "searching":
            self.phase = "erasing"
            self._refresh_flash()

    def _flash_end(self, error, pedal):
        self.flashing = False
        self.win.set_busy(False)
        self._fill_cabs()
        self._save_flash_log("resultado: ok" if error is None else f"resultado: ERRO {error}")
        if error is None:
            kept = self._keep_image(self.flashed_image)
            self._record_flash(pedal, kept)
            self.log_write(t(f"gravado na {pedal.name}.", f"flashed to the {pedal.name}."))
            self.phase = "done"
            self.progress.setValue(self.progress.maximum())
            self.pct.setText("100%")
            kind = "bomber" if self.flash_original else self.built_kind
            after = {"bomber": t("A pedaleira volta a ter o Bomber.", "The pedal has the Bomber again."), "cabir": t("O CabIR fica no lugar do Bomber.", "CabIR takes the Bomber's place."),
                     "nam_full": t("O NAM (Completa) fica no lugar do Bomber.", "NAM (Full) takes the Bomber's place."),
                     "nam_eco": t("O NAM (Econômica) fica no lugar do Bomber.", "NAM (Economy) takes the Bomber's place."),
                     }.get(kind, t("Os CABs trocados já valem.", "The swapped CABs already apply."))
            if kind and kind.startswith("nam") and self.built_hosts and set(self.built_hosts) != {9}:
                names = dict(HOST_NAMES)
                after = " ".join(t("{what} fica no lugar do {name}.", "{what} takes the {name}'s place.").format(
                    what="NAM" if k.startswith("nam") else ("CabIR" if k == "cabir" else t("\"Vazio\"", "\"Empty\"")),
                    name=names.get(eid, f"ID {eid}")) for eid, (k, _) in sorted(self.built_hosts.items()))
            if self.flash_original:                              # the editor's catalogue and DSP costs follow it
                settings.set_slot9(self.win.cfg, pedal.id, "bomber", [])
            elif self.built_hosts:
                settings.set_hosts(self.win.cfg, pedal.id, {k: (v[0], list(v[1]) if v[1] is not None else None)
                                                             for k, v in self.built_hosts.items()})
                settings.set_rig(self.win.cfg, pedal.id, self.built_rig or {})
            if self.flash_original or self.built_hosts:      # flashed here: what was told by hand no longer holds
                settings.set_rig_manual(self.win.cfg, pedal.id, "", [])
            settings.save(self.win.cfg)
            from .settings_page import apply
            apply(self.win.cfg)                              # the editor's G3 limit follows what was flashed
            ed = getattr(self.win, "editor_page", None)
            if ed is not None and ed.patch is not None:
                ed._refresh_all()
            if self.flash_original or self.built_hosts:
                self.win.settings_page.refresh()
            self._update_all()
            self._fill_cards()
            QMessageBox.information(self, "PedalForge", t("Gravação concluída! Quando o display mostrar \"Complete!\", "
                                    f"desligue e ligue a pedaleira. {after}", f"Flashing done! When the display shows \"Complete!\", turn the pedal off and on. {after}"))
        else:
            nothing = isinstance(error, zoom_usb.FlashError) and "Nada foi gravado" in str(error)
            cancelled = isinstance(error, zoom_usb.Cancelled)
            self.log_write(f"ERRO: {error}")
            self.phase = "stopped" if cancelled else ("built" if nothing and self.last_bin else "error")
            if nothing and self.flash_original:
                self.phase = "built"                     # nothing changed on the pedal: still prepared
            self.flash_note.setText(str(error) if nothing else (t(f"✗ {error}\nA pedaleira continua no modo de "
                                                                "atualização: grave de novo antes de desligar.", f"✗ {error}\nThe pedal is still in update mode: flash again before turning it off.")))
            self._update_all()
            self._fill_cards()
            if nothing:
                QMessageBox.warning(self, "PedalForge", str(error))

    def _ask_cancel(self):
        self.btn_cancel.hide()
        self.confirm.show()

    def _cancel(self):
        self.cancel_flag = True
        self.confirm.hide()
        self.flash_note.setText("cancelando...")
