"""Tests for zoom_usb.RtMidiPort (macOS / Linux) against a fake python-rtmidi module.

    python tests/test_rtmidi_port.py
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loader"))
import zoom_usb    # noqa: E402

PORTS = ["IAC Driver Bus 1", "ZOOM G Series"]


class RtMidiError(Exception):
    pass


class FakeMidiIn:
    def __init__(self):
        self.opened = self.callback = self.ignored = None
        self.deleted = False

    def get_ports(self):
        return list(PORTS)

    def ignore_types(self, **kw):
        self.ignored = kw

    def set_callback(self, callback):
        self.callback = callback

    def open_port(self, index):
        self.opened = index

    def close_port(self):
        self.opened = None

    def delete(self):
        self.deleted = True

    def feed(self, message):
        self.callback((list(message), 0.0))


class FakeMidiOut(FakeMidiIn):
    def __init__(self):
        super().__init__()
        self.sent = []

    def send_message(self, message):
        assert isinstance(message, list), type(message)
        self.sent.append(bytes(message))


def fake_rtmidi():
    module = types.ModuleType("rtmidi")
    module.RtMidiError = RtMidiError
    module.created = []

    def make(cls):
        def factory():
            port = cls()
            module.created.append(port)
            return port
        return factory
    module.MidiIn, module.MidiOut = make(FakeMidiIn), make(FakeMidiOut)
    return module


class RtMidiPortTest(unittest.TestCase):
    def setUp(self):
        self.rtmidi = fake_rtmidi()
        self.saved = sys.modules.get("rtmidi")
        sys.modules["rtmidi"] = self.rtmidi
        self.sleep, zoom_usb.time.sleep = zoom_usb.time.sleep, lambda s: None
        self.ok, zoom_usb._coremidi_ok = zoom_usb._coremidi_ok, True     # no real CoreMIDI in these tests

    def tearDown(self):
        zoom_usb.time.sleep = self.sleep
        zoom_usb._coremidi_ok = self.ok
        if self.saved is None:
            sys.modules.pop("rtmidi", None)
        else:
            sys.modules["rtmidi"] = self.saved

    def open(self, cls=zoom_usb.RtMidiPort):
        port = cls("ZOOM")
        midi_in, midi_out = self.rtmidi.created[:2]
        return port, midi_in, midi_out

    def test_opens_the_ports_named_like_the_pedal(self):
        port, midi_in, midi_out = self.open()
        self.assertEqual((midi_in.opened, midi_out.opened), (1, 1))
        self.assertEqual(port.name, "ZOOM G Series")
        self.assertFalse(midi_in.ignored["sysex"])

    def test_no_pedal_port_is_a_flash_error(self):
        with self.assertRaises(zoom_usb.FlashError):
            zoom_usb.RtMidiPort("NOT THERE")

    def test_recv_returns_sysex_and_drops_short_messages(self):
        port, midi_in, _ = self.open()
        midi_in.feed([0xC0, 0x02])
        midi_in.feed([0xF0, 0x52, 0x00, 0x5B, 0x00, 0x00, 0xF7])
        self.assertEqual(port.recv(0.1), bytes([0xF0, 0x52, 0x00, 0x5B, 0x00, 0x00, 0xF7]))
        self.assertIsNone(port.recv(0))

    def test_receive_short_gets_program_changes_too(self):
        class LivePort(zoom_usb.RtMidiPort):
            RECEIVE_SHORT = True
        port, midi_in, _ = self.open(LivePort)
        midi_in.feed([0xC0, 0x02])
        self.assertEqual(port.recv(0.1), bytes([0xC0, 0x02]))

    def test_send_and_short_go_out_whole(self):
        port, _, midi_out = self.open()
        port.send(bytes([0xF0, 0x52, 0x00, 0x5B, 0x29, 0xF7]))
        port.short(0xB0, 0x00, 0x00)
        self.assertEqual(midi_out.sent, [bytes([0xF0, 0x52, 0x00, 0x5B, 0x29, 0xF7]), bytes([0xB0, 0x00, 0x00])])

    def test_close_frees_both_ports_once(self):
        port, midi_in, midi_out = self.open()
        with port:
            pass
        port.close()
        self.assertTrue(midi_in.deleted and midi_out.deleted)
        with self.assertRaises(zoom_usb.FlashError):
            port.send(b"\xF0\xF7")

    @unittest.skipIf(sys.platform == "win32", "Windows uses winmm")
    def test_platform_picks_rtmidi_off_windows(self):
        self.assertIs(zoom_usb.MidiPort, zoom_usb.RtMidiPort)
        self.assertEqual(zoom_usb.ports(), (PORTS, PORTS))



@unittest.skipUnless(sys.platform == "darwin", "the CoreMIDI check runs on macOS only")
class CoreMidiReadyTest(unittest.TestCase):
    """RtMidi aborts the process when CoreMIDI refuses its client: a client is tried first, again while the
    MIDI server is busy, and a server that never answers is a FlashError."""

    def setUp(self):
        self.ok, zoom_usb._coremidi_ok = zoom_usb._coremidi_ok, False
        self.sleep, zoom_usb.time.sleep = zoom_usb.time.sleep, lambda s: None

    def tearDown(self):
        zoom_usb._coremidi_ok = self.ok
        zoom_usb.time.sleep = self.sleep

    def test_busy_then_ready(self):
        answers = iter([-10844, -10844, 0])
        calls = []
        zoom_usb._rtmidi_ready(lambda: calls.append(1) or next(answers))
        self.assertEqual(len(calls), 3)
        zoom_usb._rtmidi_ready(lambda: self.fail("checked again"))      # once per process

    def test_never_ready(self):
        with self.assertRaises(zoom_usb.FlashError) as e:
            zoom_usb._rtmidi_ready(lambda: -10844, wait=0)
        self.assertIn("-10844", str(e.exception))
        self.assertFalse(zoom_usb._coremidi_ok)

    def test_real_coremidi(self):
        self.assertEqual(zoom_usb._coremidi_client_status(), 0)


if __name__ == "__main__":
    unittest.main()
