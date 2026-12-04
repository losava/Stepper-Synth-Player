"""Play an audio file: reads an MP3, WAV, M4A, WMA or FLAC file (WAV with Python's own wave module, the rest with
Windows' Media Foundation) and turns it into a MIDI file with Spotify's Basic Pitch (its model, basic_pitch/nmp.onnx,
run with onnxruntime; Apache-2.0, see basic_pitch/LICENSE). The MIDI file has two parts: the melody (the highest
notes) and the rest. Needs numpy and onnxruntime (Stepper Synth Player's zip has both)."""
import os
import struct
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = next((d / 'basic_pitch' / 'nmp.onnx' for d in (HERE, HERE.parent) if (d / 'basic_pitch').is_dir()),
             HERE / 'basic_pitch' / 'nmp.onnx')
SUFFIXES = ('.mp3', '.wav', '.m4a', '.wma', '.flac', '.aac', '.ogg')   # (synth_ui._is_audio too)
RATE = 22050                  # Basic Pitch listens at this rate,
HOP = 256                     # one look every 256 samples (86 a second),
WINDOW = 43844                # 2 seconds at a time (172 looks), the windows overlapping by
OVERLAP = 30                  # 30 looks (half cut off each side when they are joined)
ONSET, FRAME = 0.5, 0.3       # how sure a note's start, and its sounding, must be
MIN_LOOKS = 11                # the shortest note: 11 looks (0.13 s)
ENERGY_TOL = 11               # a note ends after this many quiet looks
LOWEST = 21                   # Basic Pitch's 88 notes start at A0


def read(path):
    """The file's sound as (mono samples, -1 to 1, as a numpy float32 array, its sample rate). Raises ValueError when
    it can't be read."""
    import numpy as np
    path = Path(path)
    if path.suffix.lower() == '.wav':
        try:
            return _read_wav(path)
        except (wave.Error, EOFError):
            pass                               # (a WAV the wave module can't read, like a float one: Windows reads it)
    if os.name != 'nt':
        raise ValueError('only WAV files can be read here (MP3 needs Windows)')
    data, rate, channels = _read_windows(path)
    x = np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768
    if channels > 1:
        x = x[:len(x) // channels * channels].reshape(-1, channels).mean(axis=1)
    return x, rate


def _read_wav(path):
    import numpy as np
    with wave.open(str(path), 'rb') as w:
        channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        x = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16) << 8 >> 8).astype(np.float32) / 8388608
    elif width == 4:
        x = np.frombuffer(raw, dtype='<i4').astype(np.float32) / 2147483648
    else:
        raise wave.Error(f'{width * 8}-bit samples')
    if channels > 1:
        x = x[:len(x) // channels * channels].reshape(-1, channels).mean(axis=1)
    return x, rate


def _read_windows(path):
    """Media Foundation's Source Reader, decoding to 16-bit PCM: (bytes, rate, channels)."""
    import ctypes
    import uuid
    from ctypes import POINTER, byref, c_long, c_uint32, c_void_p

    class GUID(ctypes.Structure):
        _fields_ = [('b', ctypes.c_ubyte * 16)]

    def guid(text):
        return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)

    def call(obj, index, *args):
        """COM: the method at index in obj's table (0-2 are IUnknown's); a failure raises ValueError."""
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
        fn = ctypes.WINFUNCTYPE(c_long, c_void_p, *[type(a) if not hasattr(a, '_obj') else c_void_p for a in args])
        hr = fn(table[index])(obj, *args)
        if hr < 0:
            raise ValueError(f'Windows could not read the file (error {hr & 0xFFFFFFFF:#x})')
        return hr

    def release(obj):
        if obj:
            table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
            ctypes.WINFUNCTYPE(c_long, c_void_p)(table[2])(obj)
    major, audio = guid('48eba18e-f8c9-4687-bf11-0a74c9f96a8f'), guid('73647561-0000-0010-8000-00aa00389b71')
    subtype, pcm = guid('f7e34c9a-42e8-4714-b74b-cb29d72c35e5'), guid('00000001-0000-0010-8000-00aa00389b71')
    bits = guid('f2deb57f-40fa-4764-aa33-ed4f2d1ff669')
    channels_key, rate_key = guid('37e48bf5-645e-4c5b-89de-ada9e29b696a'), guid('5faeeae7-0290-4c31-9e8a-c534f68d9dba')
    first_audio, all_streams = c_uint32(0xFFFFFFFD), c_uint32(0xFFFFFFFE)
    ctypes.windll.ole32.CoInitializeEx(None, 0)
    mfplat = ctypes.windll.mfplat
    if mfplat.MFStartup(0x20070, 0) < 0:
        raise ValueError('Windows Media Foundation is not available')
    reader, media = c_void_p(), c_void_p()
    try:
        if ctypes.windll.mfreadwrite.MFCreateSourceReaderFromURL(ctypes.c_wchar_p(str(path)), None,
                                                                 byref(reader)) < 0:
            raise ValueError('Windows could not open that file (is it a sound file?)')
        call(reader, 4, all_streams, ctypes.c_int(0))            # SetStreamSelection: only the first audio stream
        call(reader, 4, first_audio, ctypes.c_int(1))
        if mfplat.MFCreateMediaType(byref(media)) < 0:
            raise ValueError('Windows Media Foundation is not available')
        call(media, 24, byref(major), byref(audio))              # SetGUID
        call(media, 24, byref(subtype), byref(pcm))
        call(media, 21, byref(bits), c_uint32(16))               # SetUINT32
        call(reader, 7, first_audio, c_void_p(), media)          # SetCurrentMediaType
        release(media)
        media = c_void_p()
        call(reader, 6, first_audio, byref(media))               # GetCurrentMediaType
        rate, channels = c_uint32(), c_uint32()
        call(media, 7, byref(rate_key), byref(rate))             # GetUINT32
        call(media, 7, byref(channels_key), byref(channels))
        chunks = []
        while True:
            index, flags, stamp, sample = c_uint32(), c_uint32(), ctypes.c_longlong(), c_void_p()
            call(reader, 9, first_audio, c_uint32(0), byref(index), byref(flags), byref(stamp), byref(sample))
            if sample:
                buf, ptr, size = c_void_p(), c_void_p(), c_uint32()
                try:
                    call(sample, 41, byref(buf))                 # ConvertToContiguousBuffer
                    call(buf, 3, byref(ptr), c_void_p(), byref(size))   # Lock
                    chunks.append(ctypes.string_at(ptr, size.value))
                    call(buf, 4)                                 # Unlock
                finally:
                    release(buf)
                    release(sample)
            if flags.value & 2:                                  # (the end of the file)
                break
        return b''.join(chunks), rate.value, channels.value
    finally:
        release(media)
        release(reader)
        mfplat.MFShutdown()


def resample(x, rate, to=RATE):
    """x at rate as to samples a second (averaged first, so higher sounds don't fold down)."""
    import numpy as np
    if rate == to:
        return x
    k = max(1, int(rate // (2 * to)))
    if k > 1:
        x = x[:len(x) // k * k].reshape(-1, k).mean(axis=1)
        rate /= k
    t = np.arange(0, len(x) / rate, 1 / to)
    return np.interp(t, np.arange(len(x)) / rate, x).astype(np.float32)


def listen(x):
    """Basic Pitch on x (mono, at RATE): (note, onset), each [looks, 88]: how sure it is each note sounds, and
    starts, at each look."""
    import numpy as np
    import onnxruntime
    session = onnxruntime.InferenceSession(str(MODEL), providers=['CPUExecutionProvider'])
    olap = OVERLAP * HOP
    hop = WINDOW - olap
    padded = np.concatenate([np.zeros(olap // 2, np.float32), x.astype(np.float32)])
    starts = range(0, max(1, len(padded)), hop)
    wins = np.zeros((len(starts), WINDOW, 1), np.float32)
    for i, a in enumerate(starts):
        part = padded[a:a + WINDOW]
        wins[i, :len(part), 0] = part
    note, onset = [], []
    for i in range(0, len(wins), 16):                   # (16 windows at a time)
        got = session.run(['StatefulPartitionedCall:1', 'StatefulPartitionedCall:2'],
                          {'serving_default_input_2:0': wins[i:i + 16]})
        note.append(got[0])
        onset.append(got[1])
    cut = OVERLAP // 2
    looks = len(x) // HOP
    join = lambda parts: np.concatenate(parts)[:, cut:-cut, :].reshape(-1, 88)[:looks]
    return join(note), join(onset)


def look_seconds(looks):
    """Each look's time in seconds (as Basic Pitch times them: a small shift back each 2-second window)."""
    import numpy as np
    i = np.arange(looks)
    shift = HOP / RATE * (172 - WINDOW / HOP) + 0.0018
    return i * HOP / RATE - shift * (i // 172)


def notes_from(note, onset):
    """The notes Basic Pitch heard: [(start look, end look, pitch, loudness 0-1)]. Its own way: starts at the peaks
    of onset (and where a note grows), each held while it sounds; then whatever still sounds strongly, from its
    loudest look outwards (the "melodia trick")."""
    import numpy as np
    looks, top = note.shape[0], 87
    if not looks:
        return []
    diffs = [np.concatenate([np.zeros((n, 88)), note])[n:] - np.concatenate([np.zeros((n, 88)), note])[:-n]
             for n in (1, 2)]
    grow = np.clip(np.min(diffs, axis=0), 0, None)
    grow[:2] = 0
    if grow.max() > 0:
        onset = np.maximum(onset, onset.max() * grow / grow.max())
    peak = np.zeros_like(onset, dtype=bool)
    peak[1:-1] = (onset[1:-1] > onset[:-2]) & (onset[1:-1] > onset[2:]) & (onset[1:-1] >= ONSET)
    left, out = note.copy(), []

    def clear(a, b, f):
        left[a:b, max(0, f - 1):min(top, f + 1) + 1] = 0
    for t, f in sorted(zip(*np.nonzero(peak)), reverse=True):
        if t >= looks - 1:
            continue
        i, quiet = t + 1, 0
        while i < looks - 1 and quiet < ENERGY_TOL:
            quiet = quiet + 1 if left[i, f] < FRAME else 0
            i += 1
        i -= quiet
        if i - t <= MIN_LOOKS:
            continue
        clear(t, i, f)
        out.append((int(t), int(i), int(f) + LOWEST, float(note[t:i, f].mean())))
    while left.max() > FRAME:
        mid, f = np.unravel_index(np.argmax(left), left.shape)
        left[mid, f] = 0
        i, quiet = mid + 1, 0
        while i < looks - 1 and quiet < ENERGY_TOL:
            quiet = quiet + 1 if left[i, f] < FRAME else 0
            clear(i, i + 1, f)
            i += 1
        end = i - 1 - quiet
        i, quiet = mid - 1, 0
        while i > 0 and quiet < ENERGY_TOL:
            quiet = quiet + 1 if left[i, f] < FRAME else 0
            clear(i, i + 1, f)
            i -= 1
        start = i + 1 + quiet
        if end - start > MIN_LOOKS:
            out.append((int(start), int(end), int(f) + LOWEST, float(note[start:end, f].mean())))
    return sorted(out)


def melody_flags(found):
    """For each note: is it the melody (the highest note sounding for most of its length)?"""
    import numpy as np
    if not found:
        return []
    looks = max(b for _a, b, _n, _v in found) + 1
    high = np.full(looks, -1)
    for a, b, n, _v in found:
        high[a:b] = np.maximum(high[a:b], n)
    return [bool((high[a:b] == n).mean() >= 0.5) for a, b, n, _v in found]


def write_midi(found, seconds):
    """A Standard MIDI File (two tracks, Melody and Rest, 120 bpm) of found [(start look, end look, pitch,
    loudness)], seconds: each look's time."""
    per_sec = 960                                          # (480 ticks a beat at 120 bpm)

    def number(v):
        out = [v & 0x7F]
        while v > 127:
            v >>= 7
            out.insert(0, v & 0x7F | 0x80)
        return bytes(out)

    def track(name, notes, channel):
        ev = []
        for a, b, n, v in notes:
            ev.append((round(seconds[a] * per_sec), 1, 0x90 | channel, n, max(1, min(127, round(v * 127)))))
            ev.append((round(seconds[min(b, len(seconds) - 1)] * per_sec), 0, 0x80 | channel, n, 0))
        body, last = b'\x00\xff\x03' + number(len(name)) + name.encode(), 0
        for tick, _on, st, n, v in sorted(ev):
            body += number(max(0, tick - last)) + bytes([st, n, v])
            last = max(last, tick)
        body += b'\x00\xff\x2f\x00'
        return b'MTrk' + struct.pack('>I', len(body)) + body
    flags = melody_flags(found)
    tempo = b'MTrk' + struct.pack('>I', 11) + b'\x00\xff\x51\x03\x07\xa1\x20\x00\xff\x2f\x00'   # (120 bpm)
    return (b'MThd' + struct.pack('>IHHH', 6, 1, 3, 480) + tempo
            + track('Melody', [f for f, m in zip(found, flags) if m], 0)
            + track('Rest', [f for f, m in zip(found, flags) if not m], 1))


def convert(path, out):
    """The audio file at path as a MIDI file written to out (made with Basic Pitch). Returns how many notes it
    heard. Raises ValueError when it can't be read or has no notes."""
    x, rate = read(path)
    if not len(x):
        raise ValueError('the file has no sound')
    note, onset = listen(resample(x, rate))
    found = notes_from(note, onset)
    if not found:
        raise ValueError('no notes found in it')
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_bytes(write_midi(found, look_seconds(note.shape[0] + 1)))
    return len(found)
