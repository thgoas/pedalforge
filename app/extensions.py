"""Extension points for optional add-ons.

An add-on is a Python package that the app finds on its path and that has a register(ext) function: the app
calls it once at start, before the main window is built, with this module as ext. With no add-on the app
works exactly as before; an add-on that fails to load is logged and left out.

What an add-on can do:
- ext.set_tone_sender(sender): deliver the tone assistant's messages to an AI some other way than copy and
  paste (see ai_panel.PasteSender for the methods a sender has);
- ext.add_page(title, factory): one more page in the header, after the app's own (factory(win) -> QWidget);
- ext.add_settings_card(title, factory): one more card in Configurações, before Dados locais
  (factory(settings_page) -> QWidget).
"""
import importlib
import logging
import sys

ADDONS = ("pedalforge_pro", "pedalforge_bridge")   # pedalforge_bridge: this fork's local API

log = logging.getLogger(__name__)

tone_sender = None      # None: the assistant copies and pastes
pages = []              # [(title, factory)]
settings_cards = []     # [(title, factory)]
loaded = []             # names of the add-ons registered


def set_tone_sender(sender):
    global tone_sender
    tone_sender = sender


def add_page(title, factory):
    pages.append((title, factory))


def add_settings_card(title, factory):
    settings_cards.append((title, factory))


def load(names=ADDONS):
    """Registers each add-on that is installed (once). Returns the names registered."""
    for name in names:
        if name in loaded:
            continue
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as e:
            if e.name != name:                   # installed, but something it needs is missing
                log.exception("add-on %s could not be loaded", name)
            continue
        except Exception:
            log.exception("add-on %s could not be loaded", name)
            continue
        try:
            mod.register(sys.modules[__name__])
        except Exception:
            log.exception("add-on %s failed to register", name)
            continue
        loaded.append(name)
    return list(loaded)


def reset():
    """Forgets every add-on (tests)."""
    global tone_sender
    tone_sender = None
    pages.clear()
    settings_cards.clear()
    loaded.clear()
