#!/usr/bin/env python3
"""
zoom_usb.py - writes a firmware image to a Zoom G3/G5 over USB MIDI, without Zoom's updater.

It speaks the same SysEx protocol as the official updaters (read from the G3 2.10 and G5 1.20
updaters; both use the same code, only the accepted model IDs differ):

  1. PC -> F0 7E 00 06 01 F7                       identity request; the answer
     pedal <- F0 7E .. 06 02 52 <model> ...         gives the model (G3 0x5A; G5 0x5B...)
     The model must be one the pedal's updater accepts ("Illegal device connected").
  2. PC -> F0 52 00 <model> 01 F7                  start: the pedal erases the flash
     pedal <- F0 52 00 <model> 00 <status> F7       0 = go on; 0x0B = not in update mode
     (the updater waits with no time limit here: erasing takes a while)
  3. for each 4 KB from flash 0x25000:
     PC -> F0 52 00 <model> 02 <address 5x7 bits> <size 2x7 bits> <data packed 8->7 bits>
           <CRC32 of the 4096 raw bytes, 5x7 bits> F7
     pedal <- F0 52 00 <model> 00 <status> F7       0 = written; otherwise the chunk is
     sent again (at most 6 retries); 30 s with no answer is an error
  4. PC -> F0 52 00 <model> 04 F7                  end; the pedal answers status 0 ("Complete!")

The last chunk is always 4096 bytes: the image is padded with zeros (the official updater
sends whatever follows the resource in memory). The CRC32 is the usual one (table 0xEDB88320,
start 0xFFFFFFFF) without the final XOR. Packing: in each group of 7 bytes, a first byte
holds the high bits (bit 6 = 1st byte ... bit 0 = 7th), then the 7 bytes without bit 7.

The pedal's bootloader (flash 0x0..0x25000) is never written, so an interrupted write is
fixed by writing again in update mode (proven on the G3, 29/11/2026).

    python zoom_usb.py ports                           list MIDI ports
    python zoom_usb.py identify                        what the pedal answers (model)
    python zoom_usb.py write firmware.bin --pedal g3   writes it (the pedal in update mode)

MIDI: winmm through ctypes on Windows (no extra packages), python-rtmidi on macOS and Linux.
Close Edit&Share and the Zoom updater first.
"""
import ctypes
import queue
import sys
import threading
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pedals                                                 # noqa: E402
from i18n import t                                            # noqa: E402

CHUNK = 0x1000
CHUNK_TIMEOUT = 30.0                    # the updater's WaitForSingleObject(30000) after each chunk
IDENTITY_TIMEOUT = 30.0
IDENTITY_RETRY = 2.0                    # the identity request is sent again this often
OPEN_SETTLE = 0.5                       # wait after opening the ports before the first message
ERASE_TIMEOUT = 600.0                   # the updater waits forever; 10 minutes is plenty
RETRIES = 6
NOT_UPDATE_MODE = 0x0B

# model IDs each official updater accepts (the 4-byte table before its SysEx templates)
MODELS = {"g3": (0x59, 0x5A, 0x51, 0x4E), "g5": (0x55, 0x56, 0x5B)}


class FlashError(Exception):
    pass


class Cancelled(FlashError):
    pass


# ---------------------------------------------------------------- message format
def crc32(data):
    """CRC32 as the updater computes it: the standard one without the final XOR."""
    return zlib.crc32(data) ^ 0xFFFFFFFF


def pack7(data):
    out = bytearray()
    for i in range(0, len(data), 7):
        grp = data[i:i + 7]
        out.append(sum(0x40 >> j for j, b in enumerate(grp) if b & 0x80))
        out += bytes(b & 0x7F for b in grp)
    return bytes(out)


def unpack7(data):
    out = bytearray()
    for i in range(0, len(data), 8):
        hi, grp = data[i], data[i + 1:i + 8]
        out += bytes(b | (0x80 if hi & (0x40 >> j) else 0) for j, b in enumerate(grp))
    return bytes(out)


def bits7(value, n):
    return bytes((value >> (7 * i)) & 0x7F for i in range(n))


def from7(b):
    return sum(x << (7 * i) for i, x in enumerate(b))


def identity_request():
    return bytes([0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7])


def command(model, cmd, *body):
    return bytes([0xF0, 0x52, 0x00, model, cmd, *body, 0xF7])


def chunk_message(model, address, data):
    """Command 02: one chunk of the image at flash `address`."""
    return (bytes([0xF0, 0x52, 0x00, model, 0x02]) + bits7(address, 5) + bits7(len(data), 2)
            + pack7(data) + bits7(crc32(data), 5) + b"\xF7")


def parse_chunk(msg):
    """(address, data) of a chunk message, checking its CRC (used by the tests' fake pedal)."""
    address, size = from7(msg[5:10]), from7(msg[10:12])
    packed = msg[12:-6]
    data = unpack7(packed)[:size]
    if len(data) != size or from7(msg[-6:-1]) != crc32(data):
        raise ValueError("bad chunk")
    return address, data


def chunks(firmware, pedal):
    """(flash address, 4096 bytes) of the whole image, the last one padded with zeros."""
    n = (len(firmware) + CHUNK - 1) // CHUNK * CHUNK
    padded = bytes(firmware) + bytes(n - len(firmware))
    return [(pedal.flash_image + o, padded[o:o + CHUNK]) for o in range(0, n, CHUNK)]


# ---------------------------------------------------------------- Windows MIDI
class WinmmPort:
    """A pair of winmm MIDI ports whose name contains `name`. send(bytes) / recv(timeout)."""

    def __init__(self, name="ZOOM"):
        from ctypes import wintypes
        self.winmm = w = ctypes.WinDLL("winmm")

        class MIDIHDR(ctypes.Structure):
            _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
                        ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t),
                        ("dwFlags", wintypes.DWORD), ("lpNext", ctypes.c_void_p),
                        ("reserved", ctypes.c_size_t), ("dwOffset", wintypes.DWORD),
                        ("dwReserved", ctypes.c_size_t * 8)]
        self.MIDIHDR = MIDIHDR
        ins, outs = winmm_ports()
        try:
            iin = next(i for i, n in enumerate(ins) if name.lower() in n.lower())
            iout = next(i for i, n in enumerate(outs) if name.lower() in n.lower())
        except StopIteration:
            raise FlashError(t("a pedaleira não apareceu na USB (nenhuma porta MIDI \"{name}\"). "
                               "Portas: {ports}", name=name, ports=", ".join(ins) or "-")) from None
        self.name = outs[iout]
        self.q = queue.Queue()
        self.hin = self.hout = None
        hout = ctypes.c_void_p()
        _check(w.midiOutOpen(ctypes.byref(hout), iout, None, None, 0),
               t("não abriu a saída MIDI (o Edit&Share ou o updater da Zoom estão abertos?)"))
        self.hout = hout
        proc = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t,
                                  ctypes.c_size_t, ctypes.c_size_t)
        self._cb = proc(self._on_in)
        hin = ctypes.c_void_p()
        rc = w.midiInOpen(ctypes.byref(hin), iin, self._cb, None, 0x30000)       # CALLBACK_FUNCTION
        if rc:
            self.close()
            _check(rc, t("não abriu a entrada MIDI (o Edit&Share ou o updater da Zoom estão abertos?)"))
        self.hin = hin
        self.bufs = []
        for _ in range(8):
            b = ctypes.create_string_buffer(8192)
            h = MIDIHDR(lpData=ctypes.cast(b, ctypes.c_void_p), dwBufferLength=8192)
            self.bufs.append((b, h))
            self._add(h)
        w.midiInStart(self.hin)
        # a request sent right after opening is lost (seen on the G3 in update mode, 05/12/2026)
        time.sleep(OPEN_SETTLE)

    def _add(self, h):
        h.dwFlags = h.dwBytesRecorded = 0
        self.winmm.midiInPrepareHeader(self.hin, ctypes.byref(h), ctypes.sizeof(h))
        self.winmm.midiInAddBuffer(self.hin, ctypes.byref(h), ctypes.sizeof(h))

    def _on_in(self, h, msg, inst, p1, p2):      # winmm thread: only queue (no winmm calls here)
        if msg == 0x3C4:                          # MIM_LONGDATA
            self.q.put(p1)

    def recv(self, timeout):
        """Next SysEx message (bytes) or None after `timeout` seconds."""
        end = time.monotonic() + timeout
        while True:
            try:
                addr = self.q.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                return None
            for b, h in self.bufs:
                if ctypes.addressof(h) == addr:
                    data = b.raw[:h.dwBytesRecorded]
                    self.winmm.midiInUnprepareHeader(self.hin, ctypes.byref(h), ctypes.sizeof(h))
                    if self.hin:
                        self._add(h)
                    if data:
                        return data

    def send(self, data):
        w, data = self.winmm, bytes(data)
        b = ctypes.create_string_buffer(data, len(data))
        h = self.MIDIHDR(lpData=ctypes.cast(b, ctypes.c_void_p), dwBufferLength=len(data))
        _check(w.midiOutPrepareHeader(self.hout, ctypes.byref(h), ctypes.sizeof(h)), "midiOutPrepareHeader")
        try:
            _check(w.midiOutLongMsg(self.hout, ctypes.byref(h), ctypes.sizeof(h)),
                   t("falha ao enviar pela USB (cabo desconectado?)"))
            end = time.monotonic() + 10
            while not h.dwFlags & 0x1:            # MHDR_DONE
                if time.monotonic() > end:
                    raise FlashError(t("a USB não aceitou a mensagem (cabo desconectado?)"))
                time.sleep(0.001)
        finally:
            w.midiOutUnprepareHeader(self.hout, ctypes.byref(h), ctypes.sizeof(h))

    def close(self):
        w = self.winmm
        if self.hin:
            h, self.hin = self.hin, None
            w.midiInStop(h)
            w.midiInReset(h)
            for _, hd in getattr(self, "bufs", []):
                w.midiInUnprepareHeader(h, ctypes.byref(hd), ctypes.sizeof(hd))
            w.midiInClose(h)
        if self.hout:
            h, self.hout = self.hout, None
            w.midiOutReset(h)
            w.midiOutClose(h)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _check(rc, what):
    if rc:
        raise FlashError(f"{what} (winmm {rc})")


def winmm_ports():
    """(MIDI inputs, MIDI outputs) by name."""
    from ctypes import wintypes
    w = ctypes.WinDLL("winmm")

    class INCAPS(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.UINT),
                    ("szPname", wintypes.WCHAR * 32), ("dwSupport", wintypes.DWORD)]

    class OUTCAPS(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.UINT),
                    ("szPname", wintypes.WCHAR * 32), ("wTechnology", wintypes.WORD),
                    ("wVoices", wintypes.WORD), ("wNotes", wintypes.WORD),
                    ("wChannelMask", wintypes.WORD), ("dwSupport", wintypes.DWORD)]
    ins, outs = [], []
    for i in range(w.midiInGetNumDevs()):
        c = INCAPS()
        w.midiInGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c))
        ins.append(c.szPname)
    for i in range(w.midiOutGetNumDevs()):
        c = OUTCAPS()
        w.midiOutGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c))
        outs.append(c.szPname)
    return ins, outs


# ---------------------------------------------------------------- macOS / Linux MIDI
# ---------------------------------------------------------------- CoreMIDI client (macOS)
COREMIDI_WAIT = 5.0                     # seconds a busy MIDI server gets (e.g. the app reopened at once)
_rtmidi_lock = threading.Lock()
_coremidi_ok = False


def _coremidi_client_status():
    """OSStatus of a test MIDIClientCreate (0 = the MIDI server takes clients); the client is disposed."""
    cm = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI")
    cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    cm.MIDIClientCreate.restype = ctypes.c_int32
    cm.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_uint32)]
    cm.MIDIClientDispose.argtypes = [ctypes.c_uint32]
    name = cf.CFStringCreateWithCString(None, b"PedalForge", 0x08000100)          # kCFStringEncodingUTF8
    client = ctypes.c_uint32()
    try:
        status = cm.MIDIClientCreate(name, None, None, ctypes.byref(client))
        if status == 0:
            cm.MIDIClientDispose(client)
        return status
    finally:
        cf.CFRelease(name)


def _rtmidi_ready(status=None, wait=COREMIDI_WAIT):
    """Before python-rtmidi's first object on macOS: RtMidi creates the process's CoreMIDI client then, and
    when that fails it aborts the whole process (the error is thrown through a throw() function), e.g. when
    the app is reopened while the old one is still letting go of the MIDI server. So a client is tried here
    first, again until `wait` runs out; a server that never takes one raises FlashError instead."""
    global _coremidi_ok
    if _coremidi_ok or sys.platform != "darwin":
        return
    status = status or _coremidi_client_status
    end = time.monotonic() + wait
    while True:
        err = status()
        if err == 0:
            _coremidi_ok = True
            return
        if time.monotonic() >= end:
            raise FlashError(t("a MIDI do macOS não respondeu (erro {err}); feche e abra o PedalForge de novo",
                               err=err))
        time.sleep(0.25)


def _rtmidi_pair():
    """(MidiIn, MidiOut), one thread at a time (RtMidi's CoreMIDI client is a static without a lock)."""
    import rtmidi
    with _rtmidi_lock:
        _rtmidi_ready()
        return rtmidi.MidiIn(), rtmidi.MidiOut()


class RtMidiPort:
    """WinmmPort's counterpart on macOS and Linux, through python-rtmidi (CoreMIDI / ALSA).

    Same interface: send(bytes) / recv(timeout) / close(). recv returns SysEx messages; a subclass
    that sets RECEIVE_SHORT also gets short messages (Program Change...) from recv, and can send
    them with short(*data)."""

    RECEIVE_SHORT = False

    def __init__(self, name="ZOOM"):
        import rtmidi
        self.q = queue.Queue()
        self.midi_in = self.midi_out = None
        try:
            midi_in, midi_out = _rtmidi_pair()
        except rtmidi.RtMidiError as e:
            raise FlashError(f"{t('não abriu a entrada MIDI (o Edit&Share ou o updater da Zoom estão abertos?)')} ({e})") from None
        ins, outs = midi_in.get_ports(), midi_out.get_ports()
        try:
            iin = next(i for i, n in enumerate(ins) if name.lower() in n.lower())
            iout = next(i for i, n in enumerate(outs) if name.lower() in n.lower())
        except StopIteration:
            raise FlashError(t("a pedaleira não apareceu na USB (nenhuma porta MIDI \"{name}\"). "
                               "Portas: {ports}", name=name, ports=", ".join(ins) or "-")) from None
        self.name = outs[iout]
        try:
            midi_out.open_port(iout)
            self.midi_out = midi_out
        except rtmidi.RtMidiError as e:
            raise FlashError(f"{t('não abriu a saída MIDI (o Edit&Share ou o updater da Zoom estão abertos?)')} ({e})") from None
        try:
            midi_in.ignore_types(sysex=False, timing=True, active_sense=True)
            midi_in.set_callback(self._on_in)
            midi_in.open_port(iin)
            self.midi_in = midi_in
        except rtmidi.RtMidiError as e:
            self.close()
            raise FlashError(f"{t('não abriu a entrada MIDI (o Edit&Share ou o updater da Zoom estão abertos?)')} ({e})") from None
        # a request sent right after opening is lost (seen on the G3 in update mode, 05/12/2026)
        time.sleep(OPEN_SETTLE)

    def _on_in(self, event, data=None):           # rtmidi's thread: only queue
        message = bytes(event[0])
        if message and (message[0] == 0xF0 or self.RECEIVE_SHORT):
            self.q.put(message)

    def recv(self, timeout):
        """Next SysEx message (bytes) or None after `timeout` seconds."""
        try:
            return self.q.get(timeout=max(0.0, timeout))
        except queue.Empty:
            return None

    def send(self, data):
        if not self.midi_out:
            raise FlashError(t("falha ao enviar pela USB (cabo desconectado?)"))
        try:
            self.midi_out.send_message(list(bytes(data)))
        except Exception as e:                    # noqa: BLE001  (rtmidi raises several types)
            raise FlashError(f"{t('falha ao enviar pela USB (cabo desconectado?)')} ({e})") from None

    def short(self, *data):
        self.send(bytes(data))

    def close(self):
        for attr in ("midi_in", "midi_out"):
            port = getattr(self, attr, None)
            if port is not None:
                setattr(self, attr, None)
                port.close_port()
                port.delete()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def rtmidi_ports():
    """(MIDI inputs, MIDI outputs) by name, through python-rtmidi."""
    midi_in, midi_out = _rtmidi_pair()
    try:
        return midi_in.get_ports(), midi_out.get_ports()
    finally:
        midi_in.delete()
        midi_out.delete()


if sys.platform == "win32":
    MidiPort, ports = WinmmPort, winmm_ports
else:
    MidiPort, ports = RtMidiPort, rtmidi_ports


# ---------------------------------------------------------------- the transfer
class Writer:
    """Runs the updater's protocol over `port` (anything with send(bytes) and recv(timeout)).

    progress(done, total) is called after each chunk; log(text) gets the steps;
    cancelled() returning True stops between chunks (the pedal stays in update mode)."""

    def __init__(self, port, pedal, progress=None, log=None, cancelled=None):
        self.port, self.pedal = port, pedal
        self.progress = progress or (lambda done, total: None)
        self.log = log or (lambda text: None)
        self.cancelled = cancelled or (lambda: False)
        self.model = None

    def _wait(self, timeout, what):
        """Status of the pedal's next answer (the updater's event): 0 = OK. Answers the
        messages the updater answers on the way, ignores the rest."""
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise FlashError(t("a pedaleira não respondeu ({what})", what=what))
            m = self.port.recv(min(left, 0.5))
            if m is None:
                if self.cancelled() and what != "erase":
                    raise Cancelled(t("gravação cancelada"))
                continue
            if len(m) < 5 or m[0] != 0xF0:
                continue
            if m[1] == 0x7E and m[3] == 0x06:
                if m[4] == 0x02 and len(m) > 6:                   # identity answer
                    return 0, m
                if m[4] == 0x01:                                  # the pedal asks who we are
                    self.port.send(bytes([0xF0, 0x7E, 0x00, 0x06, 0x02, 0x52, self.model or 0, 0, 0, 0,
                                          0x31, 0x30, 0x30, 0x30, 0xF7]))
                continue
            if m[1] != 0x52 or self.model is None or m[3] != self.model:
                continue
            cmd = m[4]
            if cmd == 0x00:                                       # status
                return (m[5] if len(m) > 6 else 0), m
            if cmd == 0x02:
                return 0, m
            if cmd == 0x03 and len(m) >= 13:                      # the pedal asks for a chunk
                self._send_requested(from7(m[5:10]), from7(m[10:12]))
            elif cmd in (0x01, 0x04, 0x05):
                self.port.send(command(self.model, 0x00, 0x00))   # ack, as the updater does
            elif cmd > 0x05:
                self.port.send(command(self.model, 0x00, 0x01))

    def _send_requested(self, address, size):
        off = address - self.pedal.flash_image
        data = (self.image + bytes(CHUNK))[off:off + size] if 0 <= off <= len(self.image) else bytes(size)
        self.port.send(chunk_message(self.model, address, data))

    def identify(self):
        """Model ID of the connected pedal; the request is repeated until it answers."""
        end = time.monotonic() + IDENTITY_TIMEOUT
        while True:
            self.port.send(identity_request())
            try:
                _, m = self._wait(max(0.1, min(IDENTITY_RETRY, end - time.monotonic())), t("identificação"))
                break
            except Cancelled:
                raise
            except FlashError:
                if time.monotonic() >= end:
                    raise
        self.identity = m
        model = m[6]
        known = MODELS[self.pedal.id]
        if model not in known:
            other = next((p for p, ids in MODELS.items() if model in ids), None)
            hint = t(" (é uma {other})", other=other.upper()) if other else ""
            raise FlashError(t("a pedaleira conectada não é uma {pedal}: modelo {model}{hint}. Nada foi gravado.",
                               pedal=self.pedal.name, model=f"0x{model:02X}", hint=hint))
        self.model = model
        return model

    def write(self, firmware):
        self.image = bytes(firmware)
        parts = chunks(firmware, self.pedal)
        self.log(t("procurando a pedaleira..."))
        model = self.identify()
        self.log(t("{pedal} encontrada (modelo 0x{model:02X}).", pedal=self.pedal.name, model=model))
        if self.cancelled():
            raise Cancelled(t("gravação cancelada"))
        self.port.send(command(model, 0x01))
        self.log(t("apagando a flash..."))
        self.progress(0, len(parts))
        status, _ = self._wait(ERASE_TIMEOUT, "erase")
        if status == NOT_UPDATE_MODE:
            raise FlashError(t("a pedaleira não está no modo de atualização. Nada foi gravado."))
        if status:
            raise FlashError(t("a pedaleira recusou o início (status {status}). Nada foi gravado.", status=status))
        self.log(t("gravando {n} blocos de 4 KB...", n=len(parts)))
        for k, (address, data) in enumerate(parts):
            msg = chunk_message(model, address, data)
            for attempt in range(RETRIES + 1):
                if self.cancelled():
                    raise Cancelled(t("gravação cancelada"))
                self.port.send(msg)
                status, _ = self._wait(CHUNK_TIMEOUT, t("bloco {k}", k=k))
                time.sleep(0.01)
                if status == 0:
                    break
                self.log(t("bloco {k}: a pedaleira pediu de novo (status {status})", k=k, status=status))
            else:
                raise FlashError(t("erro de transferência no bloco {k} de {n}", k=k, n=len(parts)))
            self.progress(k + 1, len(parts))
        self.port.send(command(model, 0x04))
        status, _ = self._wait(CHUNK_TIMEOUT, t("fim"))
        if status:
            raise FlashError(t("a pedaleira não confirmou o fim da gravação (status {status})", status=status))
        self.log(t("gravação concluída."))


def write(firmware, pedal, progress=None, log=None, cancelled=None, port_name="ZOOM"):
    """Writes `firmware` (an AIS stream already validated) to the pedal connected by USB."""
    with MidiPort(port_name) as port:
        Writer(port, pedal, progress, log, cancelled).write(firmware)


def main():
    import argparse
    import i18n
    i18n.define(i18n.system_language())
    ap = argparse.ArgumentParser(description="Writes a firmware image to a Zoom G3/G5 over USB.")
    ap.add_argument("action", choices=["ports", "identify", "write"])
    ap.add_argument("firmware", nargs="?", type=Path)
    ap.add_argument("--pedal", choices=["g3", "g5"], default="g3")
    ap.add_argument("--port", default="ZOOM", help="part of the MIDI port name (default ZOOM)")
    a = ap.parse_args()
    if a.action == "ports":
        ins, outs = ports()
        print("in: ", ins, "\nout:", outs)
        return
    pedal = pedals.by_id(a.pedal)
    try:
        if a.action == "identify":
            with MidiPort(a.port) as port:
                w = Writer(port, pedal)
                model = w.identify()
                m = w.identity
                print(" ".join(f"{b:02X}" for b in m))
                version = bytes(m[10:14]).decode("ascii", "replace") if len(m) >= 15 else "?"
                print(f"{pedal.name}: model 0x{model:02X}, version {version}")
            return
        if not a.firmware:
            ap.error("write needs the firmware .bin")
        import update
        firmware = a.firmware.read_bytes()
        update.validate_ais(firmware, pedal)

        def bar(done, total):
            print(f"\r{done}/{total}", end="", flush=True)
        write(firmware, pedal, progress=bar, log=print, port_name=a.port)
        print()
    except FlashError as e:
        sys.exit(f"\n{e}")


if __name__ == "__main__":
    main()
