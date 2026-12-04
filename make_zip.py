"""Builds the Windows download: share/Stepper Synth Player.zip.

    Stepper Synth Player/
        Stepper Synth Player.bat   double-click to open
        app/                       the program
        firmware/StepperSynth/     the Arduino sketch for the board
        python/                    the Python it runs with (nothing to install)

Usage: python make_zip.py [--python "<a Python 3.14 folder with pythonw.exe and tkinter>"]
(default: the python folder next to this one, as in Link's Tool Box's own folder)."""
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = HERE.parent / 'python'
OUT = HERE / 'share' / 'Stepper Synth Player.zip'
APP = ('stepper_synth.pyw', 'synth_ui.py', 'songs.py', 'midi_out.py', 'store.py', 'theme.py', 'board.py', 'mic.py',
       'audio.py', 'icon.png', 'icon.ico')
SKIP_PY = ('Lib', '__pycache__')        # (Lib holds only site-packages; of those, numpy and onnxruntime go: audio.py)
BAT = '''@echo off
rem Opens Stepper Synth Player with the Python in this folder.
start "" "%~dp0python\\pythonw.exe" "%~dp0app\\stepper_synth.pyw"
'''
README = '''Stepper Synth Player
====================
Play MIDI files, Ocarina Hero songs and Zelda's ocarina songs on stepper motors (an Arduino board) or a MIDI device.

Start:     unzip this folder anywhere, then double-click "Stepper Synth Player.bat". Nothing to install.
The board: upload firmware/StepperSynth/StepperSynth.ino with the Arduino IDE (see firmware/README.txt), plug the
           board in by USB, pick its COM port in "Play on", and press Play a MIDI file...
More:      https://github.com/losava/Stepper-Synth-Player
'''


def main():
    global PYTHON
    if '--python' in sys.argv:
        PYTHON = Path(sys.argv[sys.argv.index('--python') + 1])
    if not (PYTHON / 'pythonw.exe').is_file():
        sys.exit(f'No Python at {PYTHON}: pass --python "<a Python 3.14 folder with pythonw.exe and tkinter>"')
    OUT.parent.mkdir(exist_ok=True)
    tmp = OUT.with_suffix('.zip.part')
    root = 'Stepper Synth Player/'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr(root + 'Stepper Synth Player.bat', BAT.replace('\n', '\r\n'))
        z.writestr(root + 'README.txt', README.replace('\n', '\r\n'))
        z.write(HERE / 'LICENSE', root + 'LICENSE.txt')
        for name in APP:
            z.write(HERE / name, root + 'app/' + name)
        for name in ('nmp.onnx', 'LICENSE'):                  # (Basic Pitch: Play an audio file)
            z.write(HERE / 'basic_pitch' / name, root + 'app/basic_pitch/' + name)
        for p in sorted((HERE / 'firmware').rglob('*')):
            if p.is_file() and p.name != 'songs.h':          # (songs.h: the player's own songs, never shared)
                z.write(p, root + 'firmware/' + p.relative_to(HERE / 'firmware').as_posix())
        n = 0
        for p in sorted(PYTHON.rglob('*')):
            rel = p.relative_to(PYTHON)
            numpy = rel.parts[:2] == ('Lib', 'site-packages') and rel.parts[2:3] and rel.parts[2].startswith(
                ('numpy', 'onnxruntime'))
            if p.is_dir() or (rel.parts[0] in SKIP_PY and not numpy) or '__pycache__' in rel.parts:
                continue
            z.write(p, root + 'python/' + rel.as_posix())
            n += 1
    tmp.replace(OUT)
    print(f'{OUT}  {OUT.stat().st_size / 1e6:.1f} MB  ({len(APP)} scripts, {n} Python files)')


if __name__ == '__main__':
    main()
