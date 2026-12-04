"""Tune with the mic: records the motors through a microphone (Windows' waveIn: nothing to install) and measures each
note: how sharp or flat it plays (in cents) and whether it sounds clean (most of its sound in the note and its
overtones) or rough (rattling, buzzing, or not starting)."""
import math
import os
import time
from array import array

RATE = 22050                  # samples a second (B5's third overtone, about 3 kHz, is well under half of it)
LOW, HIGH = 36, 83            # the notes measured: C2 to B5, as the motors play them
STEP, HOLD = 0.8, 0.6         # each note starts STEP seconds after the last and sounds for HOLD seconds
WINDOW = (0.25, 0.55)         # the part of each note measured (past the start, before the end), in seconds
CLEAN = 0.3                   # the share of a note's sound in its note and overtones for it to count as clean
LOUD = 3.0                    # a note must be this many times louder than the room to count (else: it didn't play)
NAMES = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')


def name(n):
    return f'{NAMES[n % 12]}{n // 12 - 1}'


def devices():
    """The microphones' names, in Windows' order (their index records from them). [] off Windows."""
    if os.name != 'nt':
        return []
    import ctypes
    from ctypes import wintypes

    class Caps(ctypes.Structure):
        _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                    ('szPname', wintypes.WCHAR * 32), ('dwFormats', wintypes.DWORD), ('wChannels', wintypes.WORD),
                    ('wReserved1', wintypes.WORD)]
    winmm, out = ctypes.windll.winmm, []
    for i in range(winmm.waveInGetNumDevs()):
        caps = Caps()
        if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            out.append(caps.szPname)
    return out


def record(seconds, device, started=None):
    """seconds of sound from microphone device (an index of devices()), mono 16-bit at RATE, as an array of ints.
    started(): called the moment recording begins. Raises OSError when the microphone won't open."""
    import ctypes
    from ctypes import wintypes

    class Format(ctypes.Structure):
        _fields_ = [('wFormatTag', wintypes.WORD), ('nChannels', wintypes.WORD), ('nSamplesPerSec', wintypes.DWORD),
                    ('nAvgBytesPerSec', wintypes.DWORD), ('nBlockAlign', wintypes.WORD),
                    ('wBitsPerSample', wintypes.WORD), ('cbSize', wintypes.WORD)]

    class Header(ctypes.Structure):
        _fields_ = [('lpData', ctypes.c_void_p), ('dwBufferLength', wintypes.DWORD),
                    ('dwBytesRecorded', wintypes.DWORD), ('dwUser', ctypes.c_void_p), ('dwFlags', wintypes.DWORD),
                    ('dwLoops', wintypes.DWORD), ('lpNext', ctypes.c_void_p), ('reserved', ctypes.c_void_p)]
    winmm = ctypes.windll.winmm
    fmt = Format(1, 1, RATE, RATE * 2, 2, 16, 0)
    handle = ctypes.c_void_p()
    err = winmm.waveInOpen(ctypes.byref(handle), int(device), ctypes.byref(fmt), None, None, 0)
    if err:
        raise OSError(f'the microphone could not be opened (Windows error {err}); is it plugged in?')
    size = int(seconds * RATE) * 2
    buf = ctypes.create_string_buffer(size)
    head = Header(ctypes.cast(buf, ctypes.c_void_p), size, 0, None, 0, 0, None, None)
    try:
        winmm.waveInPrepareHeader(handle, ctypes.byref(head), ctypes.sizeof(head))
        winmm.waveInAddBuffer(handle, ctypes.byref(head), ctypes.sizeof(head))
        winmm.waveInStart(handle)
        if started:
            started()
        end = time.perf_counter() + seconds + 3
        while not head.dwFlags & 1 and time.perf_counter() < end:        # (WHDR_DONE: the buffer is full)
            time.sleep(0.05)
        winmm.waveInReset(handle)
        winmm.waveInUnprepareHeader(handle, ctypes.byref(head), ctypes.sizeof(head))
        got = array('h')
        got.frombytes(buf.raw[:head.dwBytesRecorded])
        return got
    finally:
        winmm.waveInClose(handle)


def scale_events():
    """The notes measured, on all four motors at once: [(seconds, status, pitch, velocity)] for midi_out.play."""
    events = []
    for k, n in enumerate(range(LOW, HIGH + 1)):
        events += [(k * STEP, 0x90 | m, n, 100) for m in range(4)]
        events += [(k * STEP + HOLD, 0x80 | m, n, 0) for m in range(4)]
    return events


def scale_seconds():
    return (HIGH - LOW) * STEP + HOLD


def _power(x, f):
    """Goertzel: the power of frequency f (Hz) in samples x."""
    c = 2 * math.cos(2 * math.pi * f / RATE)
    s1 = s2 = 0.0
    for v in x:
        s1, s2 = v + c * s1 - s2, s1
    return s1 * s1 + s2 * s2 - c * s1 * s2


def _peak(x, f):
    """The strongest frequency within 60 cents of f in x (Hann-windowed): (its frequency, its power)."""
    step = RATE / len(x)                                   # (one bin; a Hann peak is 4 bins wide, so 2-bin steps find it)
    lo, hi = f * 2 ** (-0.05), f * 2 ** 0.05
    count = max(2, int((hi - lo) / (2 * step)))
    grid = [lo + i * (hi - lo) / count for i in range(count + 1)]
    best = max(grid, key=lambda g: _power(x, g))
    fine = [best + (i - 8) * step / 4 for i in range(17)]
    p = [_power(x, g) for g in fine]
    i = max(range(1, 16), key=lambda i: p[i])
    a, b, c = (math.log(max(v, 1e-12)) for v in p[i - 1:i + 2])
    shift = 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c < 0 else 0.0       # (parabola through the top three)
    return fine[i] + shift * step / 4, p[i]


def measure(samples, n, quiet):
    """One note in samples (the measured part of it): (cents sharp or flat, the share of its sound in the note and its
    overtones, clean). quiet: the room's loudness (RMS)."""
    x = [float(v) for v in samples]
    mean = sum(x) / len(x)
    w = [0.5 - 0.5 * math.cos(2 * math.pi * i / (len(x) - 1)) for i in range(len(x))]
    x = [(v - mean) * k for v, k in zip(x, w)]
    energy = sum(v * v for v in x)
    rms = math.sqrt(energy / (0.375 * len(x)))            # (a Hann window keeps 3/8 of the power)
    if not energy or rms < LOUD * quiet:
        return 0.0, 0.0, False
    f0 = 440 * 2 ** ((n - 69) / 12)
    found = [(_peak(x, k * f0), k) for k in (1, 2, 3) if k * f0 < RATE / 3]
    share = sum(p for (_f, p), _k in found) * 3 / (len(x) * energy)      # (a pure tone gives 1)
    (f, _p), k = max(found, key=lambda t: t[0][1])
    cents = 1200 * math.log2(f / (k * f0))
    return cents, share, share >= CLEAN and abs(cents) <= 40


def analyse(samples, offset):
    """The scale (scale_events) in samples, which began offset seconds into them: {note: (cents, share, clean)}."""
    quiet_part = samples[:max(1, int(min(offset, 1.0) * RATE * 0.8))]
    quiet = math.sqrt(sum(v * v for v in quiet_part) / len(quiet_part)) or 1.0
    out = {}
    for k, n in enumerate(range(LOW, HIGH + 1)):
        a = int((offset + k * STEP + WINDOW[0]) * RATE)
        b = int((offset + k * STEP + WINDOW[1]) * RATE)
        out[n] = measure(samples[a:b], n, quiet) if b <= len(samples) else (0.0, 0.0, False)
    return out


def corrections(results, old):
    """The new correction per note (cents, -64 to 63): the old one less what was measured, for clean notes; rough
    notes keep theirs."""
    new = dict(old)
    for n, (cents, _share, clean) in results.items():
        if clean:
            new[n] = max(-64, min(63, round(old.get(n, 0) - cents)))
    return new
