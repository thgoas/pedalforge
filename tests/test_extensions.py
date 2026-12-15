"""Add-on loading (app/extensions.py): an installed add-on registers its hooks, a missing one is skipped, a
broken one is logged and left out, and the window and Configurações show the add-ons' pages and cards."""
import os
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from app import editor, extensions, i18n, live, settings, start  # noqa: E402


def fake_addon(name, register):
    mod = types.ModuleType(name)
    mod.register = register
    sys.modules[name] = mod
    return mod


class LoadTest(unittest.TestCase):
    def tearDown(self):
        extensions.reset()
        for n in ("pf_test_ok", "pf_test_broken"):
            sys.modules.pop(n, None)

    def test_registers_once(self):
        seen = []
        fake_addon("pf_test_ok", lambda ext: (seen.append(ext), ext.add_page("Extra", QLabel)))
        self.assertEqual(extensions.load(("pf_test_ok",)), ["pf_test_ok"])
        self.assertEqual(extensions.load(("pf_test_ok",)), ["pf_test_ok"])
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0], extensions)
        self.assertEqual([t for t, _ in extensions.pages], ["Extra"])

    def test_missing_and_broken(self):
        def boom(ext):
            raise RuntimeError("boom")
        fake_addon("pf_test_broken", boom)
        with self.assertLogs("app.extensions", "ERROR"):
            self.assertEqual(extensions.load(("pf_test_not_installed", "pf_test_broken")), [])

    def test_default_addons(self):
        self.assertEqual(extensions.load(), ["pedalforge_bridge"])   # this fork ships its local API, off by default


class WindowTest(unittest.TestCase):
    def test_pages_and_cards(self):
        saved = (settings.save, live.Live.connect, start.StartScreen.detect, editor.EditorPage.connect_pedal)
        settings.save = lambda cfg: None
        live.Live.connect = lambda self: None
        start.StartScreen.detect = lambda self: None
        editor.EditorPage.connect_pedal = lambda self: None
        try:
            QApplication.instance() or QApplication(sys.argv)
            i18n.set_lang("pt")
            extensions.add_page("Captura", lambda win: QLabel("captura"))
            extensions.add_settings_card("Licença", lambda page: QLabel("licença"))
            from app.window import MainWindow
            win = MainWindow()
            self.assertEqual([b.text() for b in win.nav.buttons()][-1], "Captura")
            win._go(3)
            self.assertIs(win.pages.currentWidget(), win.extra_pages[0])
            sp = win.settings_page
            self.assertEqual(len(sp.nav.buttons()), len(sp.cards))
            self.assertEqual(sp.nav.button(len(sp.cards) - 2).text(), "Licença")
            self.assertEqual(sp.cards[-2].text(), "licença")
            win.set_busy(True)
            self.assertFalse(win.nav.button(3).isEnabled())
            self.assertTrue(win.nav.button(1).isEnabled())
            win.set_busy(False)
        finally:
            extensions.reset()
            (settings.save, live.Live.connect, start.StartScreen.detect, editor.EditorPage.connect_pedal) = saved


if __name__ == "__main__":
    unittest.main()
