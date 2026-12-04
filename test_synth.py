"""Stepper Synth Player's tests: songs (notes, MIDI files, Ocarina Hero songs), fitting songs to the motors, the
player, and the settings file. No board, no sound: fakes stand in. Run: python test_synth.py"""
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import midi_out  # noqa: E402
import songs     # noqa: E402
import store     # noqa: E402
import board     # noqa: E402


def var(n):
    out = [n & 0x7F]
    while n > 127:
        n >>= 7
        out.insert(0, (n & 0x7F) | 0x80)
    return bytes(out)


def track(events):
    return b'MTrk' + struct.pack('>I', len(events)) + events


def test_notes():
    assert songs.parse_notes('a+ F- D++ b-- A# . d^ d5') == ['A+', 'F-', 'D++', 'B--', 'A+', '.', 'D^', 'D^']
    assert songs.parse_notes('A/0.5 f++/1.5 ./2 D/1') == ['A/0.5', 'F++/1.5', './2', 'D']
    assert songs.parse_notes('A, Y + D-pad down, X + Stick up') == ['A', 'B-', 'D^++']
    for bad in ('Q', 'A+++', 'A/0', '.'):
        try:
            songs.parse_notes(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    assert songs.notes_events(songs.parse_notes('A B+/0.5'), 60) == [(0.0, 0x90, 69, 100), (0.9, 0x80, 69, 0),
                                                                     (1.0, 0x90, 72, 100), (1.45, 0x80, 72, 0)]
    assert len(songs.SONGS) == 12 and all(songs.parse_notes(n) for _name, n in songs.SONGS)
    print('ok notes')


def test_midi():
    tempo = var(0) + bytes([0xFF, 0x51, 3]) + (500_000).to_bytes(3, 'big')
    melody = var(0) + bytes([0xFF, 0x03, 6]) + b'MELODY' + var(0) + bytes([0x92, 69, 90]) + var(240) \
        + bytes([0x82, 69, 0]) + var(0) + bytes([0x92, 71, 90]) + var(480) + bytes([0x82, 71, 0])
    bass = tempo + var(0) + bytes([0x91, 40, 90]) + var(480) + bytes([0x81, 40, 0]) + var(0) + bytes([0x99, 36, 9])
    mid = b'MThd' + struct.pack('>IHHH', 6, 1, 2, 480) + track(bass) + track(melody)
    assert [label for _p, label in songs.midi_parts(mid)] == ['MELODY (channel 3): 2 notes', 'Track 1 (channel 2): 1 notes']
    assert songs.midi_song(mid, (1, 2)) == ('A/0.5 B', 120)
    assert songs.midi_events(mid, (1, 2)) == [(0.0, 0x92, 69, 100), (0.25, 0x82, 69, 0), (0.25, 0x92, 71, 100),
                                              (0.75, 0x82, 71, 0)]
    try:
        songs.midi_song(b'nope')
    except ValueError:
        pass
    else:
        raise AssertionError('not MIDI')
    print('ok midi')


def test_ocarina_hero_folder():
    root = Path(tempfile.mkdtemp())
    folder = root / 'src' / 'core' / 'songs'
    (folder / 'catalogue').mkdir(parents=True)
    (folder / 'catalogue-index.ts').write_text('export const X = ' + json.dumps(
        [{'id': 'catalogue-tune', 'title': 'Zelda: Tune', 'subtitle': 'Opening', 'tempoBpm': 139.9}]) + ';', 'utf-8')
    (folder / 'catalogue' / 'catalogue-tune.json').write_text(json.dumps({
        'melody': [{'midi': 81, 'startBeat': 0, 'durationBeats': 0.5}],
        'fixedNotes': [{'pitch': 'A4', 'bend': 0, 'startBeat': 0}, {'pitch': 'B4', 'bend': 1, 'startBeat': 0.5}]}),
        'utf-8')
    listed = songs.ocarina_hero_list(root)
    assert [(s['title'], s['bpm']) for s in listed] == [('Zelda: Tune', 140)]
    assert songs.search_songs(listed, 'tune zelda') == listed and songs.search_songs(listed, 'nope') == []
    assert songs.ocarina_hero_file(listed[0]['path']) == ('A/0.5 B+', [(81, 0.0, 0.5)])
    shutil.rmtree(root)
    print('ok ocarina hero folder')


def test_steppers():
    storms = songs.notes_events(songs.parse_notes('D F D^ D F D^'), 150)
    played = [p for _t, st, p, _v in midi_out.for_steppers(storms) if st & 0xF0 == 0x90]
    assert all(p in midi_out.STEPPER_CLEAN for p in played)
    assert played[1] - played[0] == 3 and played[2] - played[0] == 12          # (moved as a whole: the tune kept)
    late = midi_out.for_steppers([(0, 0x90, 60, 100), (0.5, 0x90, 62, 100), (0.6, 0x80, 60, 0), (1, 0x80, 62, 0)],
                                 motors=1, clean=None)
    assert [(t, st) for t, st, _p, _v in late] == [(0, 0x90), (0.5, 0x90), (1, 0x80)]
    print('ok steppers')


def test_player_stop():
    class Port:
        def __init__(self):
            self.sent, self.silenced = [], 0

        def send(self, status, a, b=0):
            self.sent.append((status, a))

        def silence(self):
            self.silenced += 1
    now, stop = [0.0], threading.Event()
    port = Port()
    midi_out.play(port, [(0, 0x91, 60, 100), (1.0, 0x81, 60, 0)], stop, clock=lambda: now[0],
                  sleep=lambda w: now.__setitem__(0, now[0] + w))
    assert port.sent == [(0x91, 60), (0x81, 60)] and port.silenced == 1
    port = Port()
    now[0] = 0.0
    midi_out.play(port, [(0, 0x91, 60, 100), (2.0, 0x81, 60, 0)], stop, clock=lambda: now[0],
                  sleep=lambda w: (now.__setitem__(0, now[0] + w), now[0] >= 0.5 and stop.set()))
    assert port.sent == [(0x91, 60), (0x81, 60)] and port.silenced == 1        # (stopped: its note let go)
    print('ok player stop')


def test_board_link():
    """midi_out.Link: pings the board, passes its button letters on (and nothing else), None when it is unplugged."""
    class Fake:
        READY = 0
        def __init__(self, *_a):
            self.pings, self.replies = 0, [b'', b'xN', b'S']

        def ping(self):
            self.pings += 1

        def read(self):
            if not self.replies:
                raise OSError('gone')
            return self.replies.pop(0)

        def close(self):
            pass
    got, done = [], threading.Event()
    real, midi_out.SerialPort = midi_out.SerialPort, Fake
    try:
        link = midi_out.Link('COM9', 115200, lambda b: (got.append(b), b is None and done.set()))
        assert done.wait(3) and link.closed.is_set()
    finally:
        midi_out.SerialPort = real
    assert got == ['N', 'S', None] and link.port.pings == 4, (got, link.port.pings)
    print('ok board link')


def test_tune():
    """Tune with the mic: a made-up recording of the scale (notes off by known cents, two rough) measured, and the
    corrections and the SysEx messages that carry them."""
    import math
    import random
    import mic
    rng, rate = random.Random(5), mic.RATE
    off = {n: (n % 7) * 4 - 12 for n in range(mic.LOW, mic.HIGH + 1)}          # (-12 to +12 cents)
    rough = {45, 71}
    offset = 1.0
    x = [int(rng.gauss(0, 30)) for _ in range(int((offset + mic.scale_seconds() + 1) * rate))]
    for k, n in enumerate(range(mic.LOW, mic.HIGH + 1)):
        f = 440 * 2 ** ((n - 69 + off[n] / 100) / 12)
        a = int((offset + k * mic.STEP) * rate)
        for i in range(int(mic.HOLD * rate)):
            x[a + i] += int(rng.gauss(0, 3000)) if n in rough else int(
                2000 * math.sin(2 * math.pi * f * i / rate) + 900 * math.sin(4 * math.pi * f * i / rate))
    got = mic.analyse(x, offset)
    assert {n for n, r in got.items() if not r[2]} == rough, [n for n, r in got.items() if not r[2]]
    assert all(abs(got[n][0] - off[n]) < 1 for n in got if n not in rough)
    tune = mic.corrections(got, {45: 5, 60: 3})
    assert tune[45] == 5 and tune[60] == round(3 - got[60][0]) and tune[36] == round(-got[36][0])
    msgs = midi_out.tune_messages({36: -12, 37: 70})
    assert len(msgs) == 48 and msgs[0] == bytes([0xF0, 0x7D, 0x54, 36, 52, 0xF7]) and msgs[1][4] == 127
    assert msgs[2][4] == 64                                                  # (no correction: 0 cents)
    print('ok tune')


def test_audio():
    """Play an audio file: a made-up WAV (a melody over a bass line) turned into MIDI with Basic Pitch: the Melody
    part has the melody note for note, the Rest part the bass; Windows' own decoder reads a WAV like the wave module."""
    import wave
    import numpy as np
    import audio
    rate = 44100
    melody = [(0.0, 0.5, 60), (0.5, 1.0, 62), (1.0, 1.5, 64), (1.5, 2.5, 67), (2.5, 3.0, 65), (3.0, 4.0, 60)]
    x = np.zeros(int(4.5 * rate))
    for notes, amp in ((melody, 0.3), ([(0.0, 2.0, 48), (2.0, 4.0, 43)], 0.2)):
        for a, b, n in notes:
            t = np.arange(int((b - a) * rate)) / rate
            f = 440 * 2 ** ((n - 69) / 12)
            env = np.minimum(1, t * 50) * np.exp(-t * 1.5)
            x[int(a * rate):int(a * rate) + len(t)] += amp * env * sum(0.7 ** h * np.sin(2 * np.pi * f * (h + 1) * t)
                                                                       for h in range(5))
    x += np.random.default_rng(1).normal(0, 0.01, len(x))
    with tempfile.TemporaryDirectory() as tmp:
        path, mid = Path(tmp) / 'song.wav', Path(tmp) / 'out' / 'song.mid'
        with wave.open(str(path), 'wb') as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.repeat(np.clip(x, -1, 1), 2) * 32767).astype('<i2').tobytes())
        assert audio.convert(path, mid) >= 8
        data = mid.read_bytes()
        parts = songs.midi_parts(data)
        assert [label.split(' ')[0] for _p, label in parts] == ['Melody', 'Rest'], parts
        ons = lambda part: [(round(e[0], 1), e[2]) for e in songs.midi_events(data, part) if e[1] & 0xF0 == 0x90]
        got = [(t, n) for t, n in ons(parts[0][0]) if n < 70]          # (a blip on a high overtone is let go)
        assert [n for _t, n in got] == [n for _a, _b, n in melody], got
        assert all(abs(t - a) <= 0.1 for (t, _n), (a, _b, _m) in zip(got, melody)), got
        assert {48, 43} <= {n for _t, n in ons(parts[1][0])}, ons(parts[1][0])
        if os.name == 'nt':
            data, r, ch = audio._read_windows(path)
            assert (r, ch) == (rate, 2) and len(data) == len(x) * 4
    print('ok audio')


def test_store():
    folder = Path(tempfile.mkdtemp())
    old = store.SETTINGS, store.TOOLBOX
    store.SETTINGS, store.TOOLBOX = folder / 'synth_settings.json', folder / 'toolbox_settings.json'
    try:
        assert store.load_settings() == {}
        store.TOOLBOX.write_text(json.dumps({'ocarina_songs': [{'name': 'Tune', 'notes': 'A'}]}), 'utf-8')
        doc = store.load_settings()
        assert doc['ocarina_songs'][0]['name'] == 'Tune'
        store.save_settings({**doc, 'stepper_baud': 115200})                   # (the toolbox's songs not copied)
        assert json.loads(store.SETTINGS.read_text('utf-8')) == {'stepper_baud': 115200}
        assert json.loads(store.TOOLBOX.read_text('utf-8'))['ocarina_songs'][0]['name'] == 'Tune'
    finally:
        store.SETTINGS, store.TOOLBOX = old
        shutil.rmtree(folder)
    print('ok store')


def read_song(data):
    """The sketch's reading of song_bytes (StepperSynth.ino readDelay / playSong), in Python."""
    out, pos, ms = [], 0, 0
    while pos < len(data):
        d = 0
        while True:
            b = data[pos]
            pos += 1
            d = d << 7 | b & 0x7F
            if not b & 0x80:
                break
        ms += d
        e = data[pos]
        pos += 1
        out.append((ms, e >> 6, None if e & 0x3F == board.OFF else 36 + (e & 0x3F)))
    return out


def test_music_box():
    events = [(0, 0x90, 36, 100), (0, 0x91, 83, 90), (0.2, 0x80, 36, 0), (20.0005, 0x91, 83, 0), (21, 0x93, 60, 1)]
    data = board.song_bytes(events)
    assert read_song(data) == [(0, 0, 36), (0, 1, 83), (200, 0, None), (20000, 1, None), (21000, 3, 60)]
    assert len(data) == 1 + 1 + 1 + 1 + 2 + 1 + 3 + 1 + 2 + 1     # (19800 ms takes 3 bytes, 1000 ms 2)
    # a whole song through the player's fitting: every note the board can play, motors 0-3
    song = board.song_bytes(midi_out.for_steppers(songs.notes_events(songs.parse_notes('D F A B D^ A F D'))))
    got = read_song(song)
    assert {m for _t, m, _n in got} <= {0, 1, 2, 3} and all(n in midi_out.STEPPER_CLEAN for _t, _m, n in got if n)
    # packing: a random set that fits, all when they fit
    many = [(f's{i}', bytes(100)) for i in range(30)] + [('empty', b'')]
    picked = board.pack(many, room=1000, rng=__import__('random').Random(1))
    assert len(picked) == 9 and sum(len(d) + 4 for _n, d in picked) + 2 <= 1000
    assert len(board.pack(many, room=10 ** 6)) == 30                    # (the empty song left out)
    big = [('big', bytes(500))]
    picked = board.pack(many, room=1000, first=big)                       # (the full song first, short ones after)
    assert picked[0][0] == 'big' and len(picked) == 5
    assert board.cost(picked) == 2 + 504 + 4 * 104
    three = board.pack([('a', bytes(10), False)], first=[('b', bytes(10), True)])   # (extra fields kept)
    assert sorted(three) == [('a', bytes(10), False), ('b', bytes(10), True)]
    fin = read_song(board.FINALE)                                       # (the finale: all four motors, clean notes)
    assert {m for _t, m, _n in fin} == {0, 1, 2, 3} and all(n in midi_out.STEPPER_CLEAN for _t, _m, n in fin if n)
    assert fin[-1][2] is None and 2000 < fin[-1][0] < 4000              # (ends with notes off, under 4 seconds)
    h = board.header([('One', b''), ('Two', b'')])
    assert '#define SONG_COUNT 2' in h and '{0, 2, 3}' in h and '1, 2, 3,' in h and 'FINALE_DATA' in h
    try:
        board.tools()
    except FileNotFoundError:
        print('ok music box (no Arduino tools here: not compiled)')
        return
    folder = Path(tempfile.mkdtemp())
    try:
        shutil.copy(board.SKETCH / 'StepperSynth.ino', folder)
        _hex, empty = board.build(folder, folder / 'build')
        board.write_songs([('One', song), ('Two', song)], folder)
        _hex, full = board.build(folder, folder / 'build')
        assert full > empty, (empty, full)
        code = full - 2 * len(song) - 6                                   # (the sketch with songs, less them)
        assert code <= 32256 - board.ROOM - 100, f'the sketch grew to {code} bytes: lower board.ROOM'
    finally:
        shutil.rmtree(folder)
    print('ok music box (compiled)')


if __name__ == '__main__':
    test_notes()
    test_midi()
    test_ocarina_hero_folder()
    test_steppers()
    test_player_stop()
    test_board_link()
    test_tune()
    test_audio()
    test_store()
    test_music_box()
    print('all stepper synth tests passed')
