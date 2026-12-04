"""Play an audio file: reads an MP3, WAV, M4A, WMA or FLAC file (WAV with Python's own wave module, the rest with
Windows' Media Foundation: nothing to install) and turns it into notes for the motors: the melody, or up to four
voices. Needs numpy (Link's Tool Box's Python and Stepper Synth Player's zip have it)."""
import os
import wave
from pathlib import Path

RATE = 11025                  # what the audio is turned into before listening for notes (B5's overtones fit under half)
LOW, HIGH = 36, 83            # the notes it listens for: C2 to B5, what the motors play
FRAME, HOP = 2048, 256        # samples per look (0.19 s; overtones tell close low notes apart) and between looks
HARMONICS = 5                 # a note's overtones counted with it
MIN_NOTE = 0.1                # shorter notes are dropped (seconds)
SUFFIXES = ('.mp3', '.wav', '.m4a', '.wma', '.flac', '.aac', '.ogg')   # (synth_ui._is_audio too)
MOTORS = 4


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


def salience(x):
    """How strongly each note C2-B5 sounds in each look at x (at RATE): an array [looks, notes], each note's
    loudness with its overtones (log-squashed, so loud drums don't swamp it)."""
    import numpy as np
    if len(x) < FRAME:
        x = np.pad(x, (0, FRAME - len(x)))
    looks = 1 + (len(x) - FRAME) // HOP
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(looks)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * np.hanning(FRAME), n=2 * FRAME, axis=1))
    spec = np.log1p(spec * 100)
    hz = np.fft.rfftfreq(2 * FRAME, 1 / RATE)
    out = np.zeros((looks, HIGH - LOW + 1), dtype=np.float32)
    for j, n in enumerate(range(LOW, HIGH + 1)):
        f0 = 440 * 2 ** ((n - 69) / 12)
        for h in range(1, HARMONICS + 1):
            if h * f0 >= RATE / 2:
                break
            band = (hz >= h * f0 * 2 ** (-0.4 / 12)) & (hz <= h * f0 * 2 ** (0.4 / 12))
            out[:, j] += spec[:, band].max(axis=1) * 0.8 ** (h - 1)
    return out


def notes_from(sal, voices):
    """The notes in sal (salience): per look, the strongest note (and with voices > 1, up to voices notes, not
    overtones of one already taken, at least half as strong), held while they last. [(start, end, note)] in seconds."""
    import numpy as np
    looks = sal.shape[0]
    lean = 1 + 0.01 * np.arange(sal.shape[1])           # (a semitone higher: 1% stronger, so the melody wins ties)
    level = np.percentile(sal.max(axis=1), 90) if looks else 0
    on = np.zeros(sal.shape, dtype=bool)
    for t in range(looks):
        row = (sal[t] - np.median(sal[t])) * lean        # (above the look's own background; the melody leans high)
        top = row.max()
        if top <= 0 or sal[t].max() < 0.55 * level:      # (quiet: no note)
            continue
        for j in np.argsort(row)[::-1][:voices * 3]:
            if row[j] < (1.0 if not on[t].any() else 0.5) * top:
                break
            if any(j - k in (12, 19, 24, 28, 31) and row[j] < 0.85 * row[k] for k in np.flatnonzero(on[t])):
                continue                                 # (an overtone of a note already taken)
            on[t, j] = True
            if on[t].sum() >= voices:
                break
    for j in range(on.shape[1]):                         # (smooth: fill one-look gaps, drop one-look blips)
        col = on[:, j]
        col[1:-1] |= col[:-2] & col[2:]
        col[1:-1] &= col[:-2] | col[2:]
    out, sec = [], HOP / RATE
    for j in range(on.shape[1]):
        col = np.concatenate([[False], on[:, j], [False]]).astype(np.int8)
        starts, ends = np.flatnonzero(np.diff(col) == 1), np.flatnonzero(np.diff(col) == -1)
        for a, b in zip(starts, ends):
            if (b - a) * sec >= MIN_NOTE:
                out.append((a * sec + FRAME / 2 / RATE, b * sec + FRAME / 2 / RATE, LOW + j))
    return sorted(out)


def events(path, voices=1):
    """The file's notes as events [(seconds, status, pitch, velocity)] on channel 1, for midi_out.for_steppers. voices:
    1 for the melody, up to 4. Raises ValueError when it can't be read."""
    x, rate = read(path)
    if not len(x):
        raise ValueError('the file has no sound')
    found = notes_from(salience(resample(x, rate)), voices)
    if not found:
        raise ValueError('no notes found in it')
    out = [(a, 0x90, n, 100) for a, _b, n in found] + [(b, 0x80, n, 0) for _a, b, n in found]
    return sorted(out, key=lambda e: (e[0], e[1] == 0x90))   # (at the same moment: offs before ons)
