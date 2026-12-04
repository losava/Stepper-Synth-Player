"""Plays notes for stepper motors or any synth (Windows): straight to a board's USB COM port as MIDI bytes (an
Arduino stepper sketch; no loopMIDI or Hairless needed), or to a MIDI output device. Only note on/off and
all-notes-off are sent."""
import os
import threading
import time


def devices():
    """The MIDI output devices' names, in Windows' order (their index opens them). [] where there is no winmm."""
    if os.name != 'nt':
        return []                     # shortcut: Windows only; ALSA/rtmidi would be the Linux route if asked for
    import ctypes
    from ctypes import wintypes

    class Caps(ctypes.Structure):
        _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                    ('szPname', wintypes.WCHAR * 32), ('wTechnology', wintypes.WORD), ('wVoices', wintypes.WORD),
                    ('wNotes', wintypes.WORD), ('wChannelMask', wintypes.WORD), ('dwSupport', wintypes.DWORD)]
    winmm = ctypes.windll.winmm
    out = []
    for i in range(winmm.midiOutGetNumDevs()):
        caps = Caps()
        if winmm.midiOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            out.append(caps.szPname)
    return out


class Port:
    """One open MIDI output device."""

    def __init__(self, index):
        import ctypes
        self._winmm = ctypes.windll.winmm
        self._handle = ctypes.c_void_p()
        err = self._winmm.midiOutOpen(ctypes.byref(self._handle), int(index), None, None, 0)
        if err:
            raise OSError(f'the MIDI device could not be opened (Windows error {err}); is another program using it?')

    def send(self, status, a, b=0):
        self._winmm.midiOutShortMsg(self._handle, status | (a << 8) | (b << 16))

    def silence(self):
        for channel in range(16):
            self.send(0xB0 | channel, 123, 0)        # (all notes off)

    def close(self):
        if self._handle:
            self.silence()
            self._winmm.midiOutReset(self._handle)
            self._winmm.midiOutClose(self._handle)
            self._handle = None


def serial_ports():
    """The COM ports Windows has now, as (name, kind): ('COM3', 'USBSER000'). [] off Windows."""
    if os.name != 'nt':
        return []
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DEVICEMAP\SERIALCOMM') as key:
            i = 0
            while True:
                try:
                    device, port, _type = winreg.EnumValue(key, i)
                except OSError:
                    break
                out.append((str(port), device.rsplit('\\', 1)[-1]))
                i += 1
    except OSError:
        pass
    names = usb_names()
    return sorted(((p, names.get(p, kind)) for p, kind in out), key=lambda p: (len(p[0]), p[0]))


def usb_names():
    """{'COM5': 'Arduino Uno (COM5)'}: the names Windows gives USB serial boards (Device Manager's)."""
    import winreg
    out = {}
    for bus in ('USB', 'FTDIBUS'):
        try:
            root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf'SYSTEM\CurrentControlSet\Enum\{bus}')
        except OSError:
            continue
        with root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                dev = winreg.EnumKey(root, i)
                try:
                    with winreg.OpenKey(root, dev) as d:
                        for j in range(winreg.QueryInfoKey(d)[0]):
                            inst = winreg.EnumKey(d, j)
                            try:
                                with winreg.OpenKey(d, inst + r'\Device Parameters') as p:
                                    port = winreg.QueryValueEx(p, 'PortName')[0]
                                with winreg.OpenKey(d, inst) as k:
                                    out[port] = winreg.QueryValueEx(k, 'FriendlyName')[0]
                            except OSError:
                                continue
                except OSError:
                    continue
    return out


class SerialPort:
    """A COM port sending MIDI bytes straight to a board (an Arduino stepper sketch reading MIDI at baud), as
    Hairless MIDI-Serial would. Opening it restarts most Arduinos, so the caller waits READY seconds first."""
    READY = 2.0

    def __init__(self, name, baud=115200):
        import ctypes
        from ctypes import wintypes
        self._k = ctypes.windll.kernel32
        self._k.CreateFileW.restype = wintypes.HANDLE
        handle = self._k.CreateFileW('\\\\.\\' + str(name), 0xC0000000, 0, None, 3, 0, None)   # (read, write, open existing)
        if handle in (None, wintypes.HANDLE(-1).value):
            raise OSError(f'{name} could not be opened; is the board plugged in, or is another program '
                          '(Hairless, the Arduino IDE) using it?')
        self._handle = handle
        dcb = (ctypes.c_ubyte * 28)()                 # (a DCB; BuildCommDCB fills its bit fields)
        ctypes.c_uint32.from_buffer(dcb).value = 28
        if not (self._k.GetCommState(handle, dcb)
                and self._k.BuildCommDCBW(f'baud={int(baud)} parity=N data=8 stop=1', dcb)
                and self._k.SetCommState(handle, dcb)):
            self.close()
            raise OSError(f'{name} would not take {baud} baud')
        timeouts = (ctypes.c_uint32 * 5)(0xFFFFFFFF, 0, 0, 0, 0)    # (reads return at once with what has come)
        self._k.SetCommTimeouts(handle, timeouts)

    def send(self, status, a, b=0):
        import ctypes
        data = bytes([status, a]) if status & 0xF0 in (0xC0, 0xD0) else bytes([status, a, b])
        done = ctypes.c_ulong()
        self._k.WriteFile(self._handle, data, len(data), ctypes.byref(done), None)

    def read(self):
        """The bytes the board has sent since the last read (b'' when none); raises OSError when the port is gone."""
        import ctypes
        buf, got = ctypes.create_string_buffer(64), ctypes.c_ulong()
        if not self._k.ReadFile(self._handle, buf, 64, ctypes.byref(got), None):
            raise OSError('the board was unplugged')
        return buf.raw[:got.value]

    def ping(self):
        """One "active sensing" byte: the board's sketch ignores it, but it tells the music box firmware a computer
        is here, so it doesn't start a stored song after the restart that opening the port causes."""
        import ctypes
        done = ctypes.c_ulong()
        if not self._k.WriteFile(self._handle, bytes([0xFE]), 1, ctypes.byref(done), None):
            raise OSError('the board was unplugged')

    def write(self, data):
        import ctypes
        done = ctypes.c_ulong()
        if not self._k.WriteFile(self._handle, bytes(data), len(data), ctypes.byref(done), None):
            raise OSError('the board was unplugged')

    def silence(self):
        for channel in range(16):
            self.send(0xB0 | channel, 123, 0)

    def close(self):
        if self._handle:
            try:
                self.silence()
            finally:
                self._k.CloseHandle(self._handle)
                self._handle = None


def open_output(target):
    """target: ('midi', device index) or ('serial', 'COM3', baud). Returns (port, seconds to wait before playing)."""
    if target[0] == 'serial':
        return SerialPort(target[1], target[2]), SerialPort.READY
    return Port(target[1]), 0.0


# A stepper board (MidiSynth-style sketches) has one motor per MIDI channel 1-4, each playing one note: a second note
# on a channel replaces the first, any note-off on it stops the motor, and notes above B5 may not start (the motor binds).
MOTORS = 4
STEPPER_LOW, STEPPER_HIGH = 36, 83          # C2 to B5: what the sketch plays without stalling
# The notes the owner's motors play cleanly, measured by microphone on a C2-B5 scale (2026-12-03, in the assembled
# box; the improved MidiSynth sketch at MICROSTEPS 2 with the M0 jumpers in: half steps): all but D2 D#2 F2 A2 D#3 B4
# A#5 B5 (rough in at least one of two runs).
# shortcut: one board's measurement in code; make it a setting (with a scale test button) if other boards need it.
STEPPER_CLEAN = frozenset(range(36, 84)) - {38, 39, 41, 45, 51, 71, 82, 83}


def song_shift(pitches, clean=STEPPER_CLEAN):
    """The whole-song move, in semitones (-24 to 24), that puts the most of pitches on clean notes; the smallest move
    wins a tie, so a song that already fits stays where it is."""
    return max(range(-24, 25), key=lambda k: (sum(p + k in clean for p in pitches), -abs(k), k))


def fit_pitch(pitch, low, high, clean=None):
    """pitch moved by octaves into low..high, and onto the nearest clean octave of it when there is one."""
    while pitch < low:
        pitch += 12
    while pitch > high:
        pitch -= 12
    if clean and pitch not in clean:
        octaves = [p for p in range(pitch % 12, high + 1, 12) if p >= low and p in clean]
        if octaves:
            pitch = min(octaves, key=lambda p: abs(p - pitch))
    return pitch


def for_steppers(events, motors=MOTORS, low=STEPPER_LOW, high=STEPPER_HIGH, clean=STEPPER_CLEAN):
    """events [(seconds, status, pitch, velocity)] (in time order) remade for a stepper board: the song moved as a whole
    onto the motors' clean notes (song_shift), each note then moved by octaves into low..high (and off a rough note when
    an octave of it is clean), each note on a free motor (channels 1 to motors; when all are busy, the one playing
    longest is taken over), and its note-off only to the motor still playing it. clean=None: octaves into range only."""
    shift = song_shift([p for _t, st, p, v in events if st & 0xF0 == 0x90 and v], clean) if clean else 0
    playing = [None] * motors                # per motor: (the note's own channel and pitch, its start, pitch played)
    out = []
    for at, status, pitch, velocity in events:
        key = (status & 0x0F, pitch)
        if status & 0xF0 == 0x90 and velocity:
            pitch = fit_pitch(pitch + shift, low, high, clean)
            free = [m for m in range(motors) if playing[m] is None]
            motor = free[0] if free else min(range(motors), key=lambda m: playing[m][1])
            playing[motor] = (key, at, pitch)
            out.append((at, 0x90 | motor, pitch, velocity))
        elif status & 0xF0 in (0x80, 0x90):
            for motor in range(motors):
                if playing[motor] and playing[motor][0] == key:
                    out.append((at, 0x80 | motor, playing[motor][2], 0))
                    playing[motor] = None
                    break
    return out


def play(port, events, stop, clock=time.perf_counter, sleep=time.sleep):
    """Sends events [(seconds, status, a, b)], in time order, until done or stop (a threading.Event) is set; then
    lets go of every note: a note-off for each one still sounding (stepper sketches often ignore "all notes off"),
    then all notes off."""
    start = clock()
    sounding = set()
    try:
        for at, status, a, b in events:
            while not stop.is_set():
                wait = start + at - clock()
                if wait <= 0:
                    break
                sleep(min(wait, 0.05))
            if stop.is_set():
                break
            port.send(status, a, b)
            if status & 0xF0 == 0x90 and b:
                sounding.add((status & 0x0F, a))
            elif status & 0xF0 in (0x80, 0x90):
                sounding.discard((status & 0x0F, a))
    finally:
        for channel, pitch in sorted(sounding):
            port.send(0x80 | channel, pitch, 0)
        port.silence()


class Link:
    """A board's COM port kept open while the app runs: songs start at once (no restart each time), a ping every 0.1 s
    tells the music box firmware the computer is here, and its button comes back: on_button(letter) on the link's
    thread, N (tap), P (double tap), L (triple tap) or S (hold); on_button(None) when the board was unplugged."""
    BUTTONS = 'NPLS'

    def __init__(self, name, baud, on_button):
        self.name, self.baud = name, baud
        self.port = SerialPort(name, baud)
        self.ready_at = time.perf_counter() + SerialPort.READY      # (opening it restarted the board)
        self.closed = threading.Event()
        self._on_button = on_button
        self._tune = None                 # corrections waiting to go to the board (send_tune)
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while not self.closed.is_set():
            try:
                tune = self._tune
                if tune is not None and time.perf_counter() >= self.ready_at:
                    self._tune = None
                    for message in tune_messages(tune):
                        self.port.write(message)
                        self.closed.wait(0.005)              # (the board writes each to EEPROM: about 3.3 ms)
                self.port.ping()
                for b in self.port.read():
                    if chr(b) in self.BUTTONS:
                        self._on_button(chr(b))
            except OSError:
                if not self.closed.is_set():
                    self.close()
                    self._on_button(None)
                return
            self.closed.wait(0.1)

    def send_tune(self, tune):
        """Sends tune {note: cents} (Tune with the mic's corrections) to the board, once it is ready."""
        self._tune = dict(tune)

    def close(self):
        if not self.closed.is_set():
            self.closed.set()
            self.port.close()


def tune_messages(tune):
    """The SysEx messages that set the board's correction for each note 36-83 (tune {note: cents}, others 0):
    F0 7D 54 note cents+64 F7 (7D: for non-commercial use)."""
    return [bytes([0xF0, 0x7D, 0x54, n, max(0, min(127, round(tune.get(n, 0)) + 64)), 0xF7])
            for n in range(STEPPER_LOW, STEPPER_HIGH + 1)]


def play_in_background(target, events, done=None, link=None):
    """Opens target (see open_output) and plays events on a thread; link: an open Link to play on instead (it stays
    open). Returns the stop Event (set it to stop). done(error or None) is called on that thread at the end."""
    stop = threading.Event()

    def work():
        error = None
        try:
            if link:
                stop.wait(max(0.0, link.ready_at - time.perf_counter()))
                if not stop.is_set():
                    play(link.port, events, stop)
                if link.closed.is_set() and not stop.is_set():
                    raise OSError('the board was unplugged')
                if done:
                    done(None)
                return
            port, ready = open_output(target)
            try:
                end = time.perf_counter() + ready
                while ready and not stop.is_set() and time.perf_counter() < end:
                    port.ping()                                   # (the board restarting: tell it we're here)
                    stop.wait(0.1)
                if not stop.is_set():
                    play(port, events, stop)
            finally:
                port.close()
        except OSError as err:
            error = err
        if done:
            done(error)
    threading.Thread(target=work, daemon=True).start()
    return stop
