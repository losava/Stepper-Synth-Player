"""The music box: songs stored on the board. song_bytes turns a song (for_steppers' events) into the sketch's format,
pack fits as many songs as the board holds, write_songs writes firmware/StepperSynth/songs.h, and build / upload
compile the sketch and put it on the board with the Arduino tools already installed (Arduino IDE's AVR core:
avr-gcc and avrdude in %LOCALAPPDATA%\\Arduino15). songs.h is the player's own songs: it never ships."""
import os
import random
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKETCH = next((d / 'firmware' / 'StepperSynth' for d in (HERE, HERE.parent) if (d / 'firmware').is_dir()),
              HERE / 'firmware' / 'StepperSynth')       # (the repository, or the zip: app/ and firmware/ side by side)
ROOM = 32256 - 7900           # (an Uno's flash less its bootloader, less the sketch: about 7550 bytes with songs)
MAX_SONGS = 255               # (the sketch shuffles them in a byte each)
OFF = 63                      # (the event code for "that motor stops")
ARDUINO = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Arduino15' / 'packages' / 'arduino'
MCU = ['-mmcu=atmega328p', '-DF_CPU=16000000L', '-DARDUINO=10819', '-DARDUINO_AVR_UNO', '-DARDUINO_ARCH_AVR']
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def song_bytes(events):
    """events [(seconds, status, pitch, velocity)] from midi_out.for_steppers (motors on channels 0-3, pitches 36-83)
    as the sketch reads them: per event the ms since the last one (7 bits a byte, high bit: more follow), then
    motor << 6 | pitch - 36 (or OFF)."""
    out, last = bytearray(), 0
    for at, status, pitch, velocity in events:
        ms = max(last, round(at * 1000))
        d, groups = ms - last, []
        last = ms
        while True:
            groups.insert(0, d & 0x7F)
            d >>= 7
            if not d:
                break
        out += bytes([g | 0x80 for g in groups[:-1]] + groups[-1:])
        start = status & 0xF0 == 0x90 and velocity
        assert 0 <= status & 0x0F < 4 and (not start or 36 <= pitch <= 83), (status, pitch)
        out.append((status & 0x03) << 6 | (pitch - 36 if start else OFF))
    return bytes(out)


def cost(songs):
    """The board space songs [(name, bytes)] take: each its bytes and 4 (2 for where it starts, and a little code)."""
    return 2 + sum(len(d) + 4 for _n, d in songs)


def pack(songs, room=ROOM, rng=random, first=()):
    """songs [(name, bytes)]: a random set of them that fits the board (all when they fit). first: songs that go on
    before them (the full MIDI songs), also in a random order; songs fill the room they leave. Each song costs its
    bytes and 4 (2 for where it starts, and a little code). (The board shuffles them itself.)"""
    order, rest = [s for s in first if s[1]], [s for s in songs if s[1]]
    rng.shuffle(order)
    rng.shuffle(rest)
    order += rest
    picked, used = [], 2
    for song in order:                       # (song: (name, bytes, ...): returned as given)
        if len(picked) < MAX_SONGS and used + len(song[1]) + 4 <= room:
            picked.append(song)
            used += len(song[1]) + 4
    return picked


def finale_events():
    """The finale when every song on the board has played: all four motors chirping like birds (three quick bursts of
    trills, each motor between two notes a tone apart), then a closing chord. Clean notes only."""
    trills = ((79, 81), (74, 76), (67, 69), (60, 62))            # (motor 0-3: the two notes it trills between)
    events, t = [], 0.0
    for burst in range(3):
        for k in range(10):
            for m, (a, b) in enumerate(trills):
                events.append((t, 0x90 | m, b if k % 2 else a, 100))
            t += 0.045
        events += [(t, 0x80 | m, 0, 0) for m in range(4)]
        t += 0.16 if burst < 2 else 0.25
    events += [(t, 0x90 | m, n, 100) for m, n in enumerate((79, 74, 67, 60))]
    t += 0.9
    events += [(t, 0x80 | m, 0, 0) for m in range(4)]
    return events


FINALE = song_bytes(finale_events())
ROOM -= len(FINALE) + 4                  # (the finale is stored next to the songs)


def header(songs):
    """songs.h for the sketch: SONG_COUNT, SONG_START, SONG_DATA and the finale, FINALE_DATA (in flash)."""
    starts, at = [], 0
    for _name, data in songs:
        starts.append(at)
        at += len(data)
    starts.append(at)
    blob = b''.join(d for _n, d in songs)
    lines = [f'// Written by Stepper Synth Player: {len(songs)} songs, {len(blob)} bytes. Not shared: your own songs.']
    lines += [f'//   {i}: {name}' for i, (name, _d) in enumerate(songs)]
    lines += [f'#define SONG_COUNT {len(songs)}',
              'const unsigned int SONG_START[] PROGMEM = {' + ', '.join(map(str, starts)) + '};',
              'const byte SONG_DATA[] PROGMEM = {']
    lines += ['  ' + ', '.join(map(str, blob[i:i + 24])) + ',' for i in range(0, len(blob), 24)]
    lines += ['};', f'#define FINALE_LEN {len(FINALE)}', 'const byte FINALE_DATA[] PROGMEM = {']
    lines += ['  ' + ', '.join(map(str, FINALE[i:i + 24])) + ',' for i in range(0, len(FINALE), 24)]
    lines += ['};', '']
    return '\n'.join(lines)


def write_songs(songs, sketch=SKETCH):
    (sketch / 'songs.h').write_text(header(songs), encoding='utf-8')


# -- compiling and uploading -------------------------------------------------------------------------------------------
def _newest(pattern):
    found = sorted(ARDUINO.glob(pattern))
    return found[-1] if found else None


def tools():
    """{'gcc': avr-gcc's bin folder, 'avrdude': avrdude.exe, 'conf': avrdude.conf, 'core': the Arduino core,
    'variant': the Uno's pins}; raises FileNotFoundError naming what is missing."""
    gcc = _newest('tools/avr-gcc/*/bin')
    dude = _newest('tools/avrdude/*/bin/avrdude.exe') or _newest('tools/avrdude/*/bin/avrdude')
    core = _newest('hardware/avr/*/cores/arduino')
    if not (gcc and dude and core):
        raise FileNotFoundError('The Arduino tools were not found. Install the Arduino IDE (it brings them), open it '
                                'once, then try again.')
    return {'gcc': gcc, 'avrdude': dude, 'conf': dude.parent.parent / 'etc' / 'avrdude.conf', 'core': core,
            'variant': core.parent.parent / 'variants' / 'standard'}


def _run(cmd):
    got = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, creationflags=NO_WINDOW)
    if got.returncode:
        raise RuntimeError((got.stderr or got.stdout).strip()[-1500:] or f'{Path(cmd[0]).name} failed')
    return got.stdout


def build(sketch=SKETCH, out=None):
    """Compiles the sketch (and the Arduino core, kept between builds). Returns (the .hex file, its flash bytes)."""
    t = tools()
    out = Path(out or Path(tempfile.gettempdir()) / 'stepper-synth-build')
    (out / 'core').mkdir(parents=True, exist_ok=True)
    gcc, gxx = t['gcc'] / 'avr-gcc', t['gcc'] / 'avr-g++'
    inc = [f'-I{t["core"]}', f'-I{t["variant"]}', f'-I{sketch}']
    common = ['-c', '-g', '-Os', '-w', '-ffunction-sections', '-fdata-sections', '-flto', *MCU, *inc]
    objs = []
    for src in sorted(t['core'].iterdir()):
        obj = out / 'core' / (src.name + '.o')
        if src.suffix == '.c':
            flags = [gcc, *common, '-std=gnu11', '-fno-fat-lto-objects']
        elif src.suffix == '.cpp':
            flags = [gxx, *common, '-std=gnu++11', '-fpermissive', '-fno-exceptions', '-fno-threadsafe-statics']
        elif src.suffix == '.S':
            flags = [gcc, '-c', '-g', '-x', 'assembler-with-cpp', '-flto', *MCU, *inc]
        else:
            continue
        if not obj.exists():
            _run([*flags, str(src), '-o', obj])
        objs.append(obj)
    ino = next(sketch.glob('*.ino'))
    cpp = out / 'sketch.cpp'
    cpp.write_text(f'#include <Arduino.h>\n#line 1 "{ino.as_posix()}"\n' + ino.read_text(encoding='utf-8'),
                   encoding='utf-8')
    _run([gxx, *common, '-std=gnu++11', '-fpermissive', '-fno-exceptions', '-fno-threadsafe-statics', cpp,
          '-o', out / 'sketch.o'])
    elf, hexf = out / 'StepperSynth.elf', out / 'StepperSynth.hex'
    _run([gcc, '-w', '-Os', '-g', '-flto', '-fuse-linker-plugin', '-Wl,--gc-sections', '-mmcu=atmega328p',
          '-o', elf, out / 'sketch.o', *objs, '-lm'])
    _run([t['gcc'] / 'avr-objcopy', '-O', 'ihex', '-R', '.eeprom', elf, hexf])
    size = sum(int(x) for x in _run([t['gcc'] / 'avr-size', elf]).splitlines()[1].split()[:2])   # (text + data)
    if size > 32256:
        raise RuntimeError(f'The sketch and songs need {size} bytes; an Uno holds 32256.')
    return hexf, size


def upload(hexf, port):
    """Puts the .hex on an Uno (optiboot, 115200) at port, e.g. 'COM5'. Nothing else may have the port open."""
    t = tools()
    _run([t['avrdude'], f'-C{t["conf"]}', '-patmega328p', '-carduino', f'-P{port}', '-b115200', '-D',
          f'-Uflash:w:{hexf}:i'])
