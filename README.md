# Stepper Synth Player

**Play MIDI files, Ocarina Hero songs and Zelda's ocarina songs on stepper motors.** An Arduino with a CNC shield and stepper drivers turns each note into a motor's speed, and the motors sing. Stepper Synth Player sends the notes straight over USB: no loopMIDI, no Hairless MIDI-Serial.

It is also the **Synth Player** tab in [Link's Tool Box](https://github.com/losava/Links-Toolbox), which uses this repository's code.

![Stepper Synth Player](docs/stepper-synth-player.png)

## Download

Windows: download **Stepper Synth Player.zip** from the [latest release](https://github.com/losava/Stepper-Synth-Player/releases/latest), unzip it anywhere, and double-click **Stepper Synth Player.bat**. Nothing to install: the Python it needs is inside.

## What it does

- **Play on:** your board's USB (COM) port, shown by its name (an Arduino clone shows as *USB-SERIAL CH340 (COM5)*), with the baud its sketch reads MIDI at (115200 by default). A Windows MIDI device (a synth) works too.
- **Play a MIDI file...:** the song as written, with its real pitches and tempo changes, the part you pick or all of them. The file then gets a button under **Your MIDI songs** (never twice). Right-click a button to **Rename...**, **Choose part...** or **Delete** it (the file stays).
- **Song folder:** pick a folder of MIDI files (or your copy of Ocarina Hero) and every song gets a button. **Add all to my songs**, or right-click one for **Add to my songs**.
- **Search and Sort** on both lists: A to Z, Z to A, newest or oldest first.
- **Ocarina Hero songs...:** if you've downloaded [Ocarina Hero](https://github.com/ArielFalcon/ocarina-hero)'s source, point the app at that folder once and search its songs by name. They play from their original melody. The songs are read from your copy; none ship with this app.
- **Play a song...:** Zelda's twelve ocarina songs, and your own ocarina songs from Link's Tool Box when it's installed. **Play my notes** plays notes you type (`D F A B D^`, `A+` / `A-` for a semitone, `A/0.5` for half a beat, `.` for a rest) at the BPM you set.
- **Notes the motors play cleanly:** stepper motors shake on some speeds instead of singing. The app moves each song as a whole to land on the notes your motors play cleanly, and moves any rough note left to a clean octave. (The list is in `midi_out.py`, `STEPPER_CLEAN`: measured on the author's board.)
- **Stop** lets go of every note, even on sketches that ignore MIDI's "all notes off".

## The board

`firmware/StepperSynth/StepperSynth.ino` is the Arduino sketch: an Arduino Uno, a CNC Shield V3 and DRV8825 (or A4988) drivers, up to four motors on MIDI channels 1 to 4. Upload it with the Arduino IDE (it needs the **MIDI Library** from the Library Manager). It has:

- **Stall mode** for the notes your motors shake on: the motor buzzes back and forth instead of turning (in tune: it steps twice as fast, as one back-and-forth takes two steps).
- **MICROSTEPS** to match the drivers' microstep jumpers (half steps usually run smoother).
- High notes start from a lower speed and speed up, so the motor locks in.
- Motors really stop when their note ends, and "all notes off" is obeyed.

See [firmware/README.txt](firmware/README.txt) for uploading, the jumpers and the current limit.

The author's board: an Arduino Uno, an AITRIP CNC Shield V3, DRV8825 drivers and STEPPERONLINE 0.9° NEMA 17 motors (1.5 A).

## Run from source

Python 3.14 with tkinter. `python stepper_synth.pyw` (or `Stepper Synth Player.bat` in a folder next to a `python` folder). Tests: `python test_synth.py`. Build the Windows zip: `python make_zip.py --python "<a Python folder with pythonw.exe and tkinter>"`.

| File | What it is |
|---|---|
| `stepper_synth.pyw` | The app's window |
| `synth_ui.py` | The player page (also Link's Tool Box's Synth Player tab) |
| `songs.py` | Notes, Zelda's songs, MIDI files and Ocarina Hero songs, turned into timed MIDI notes |
| `midi_out.py` | Sends notes to the board's COM port or a MIDI device; fits songs to the motors' clean notes |
| `store.py` | This app's settings (`synth_settings.json`) |
| `theme.py` | The look (Link's Tool Box's) |
| `firmware/` | The Arduino sketch |

## Credits

Stepper Synth Player by **Cum_Dumpster**, released under the [MIT License](LICENSE).

Stepper music on a CNC shield comes from Jonathan Kayne's [Arduino MIDI Stepper Motor Instrument](https://github.com/jzkmath/Arduino-MIDI-Stepper-Motor-Instrument), and stall mode from David Scholten's MIDI Synth. The firmware here is written from scratch. Ocarina Hero is by ArielFalcon; this project is not affiliated with it and ships none of its songs.

Play an audio file turns recordings into MIDI with Spotify's [Basic Pitch](https://github.com/spotify/basic-pitch) model (`basic_pitch/nmp.onnx`, Apache License 2.0, see `basic_pitch/LICENSE`), run with Microsoft's [ONNX Runtime](https://onnxruntime.ai) (MIT).
