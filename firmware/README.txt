Stepper Synth firmware
======================
StepperSynth/StepperSynth.ino plays MIDI notes on up to four stepper motors: an Arduino Uno with a CNC Shield V3 and
DRV8825 (or A4988) drivers. MIDI channel 1 is the Y motor, 2 is X, 3 is A, 4 is Z (change STEP_PIN / DIR_PIN to
move them). Serial MIDI at 115200 baud: Stepper Synth Player talks to it straight over USB.
It is set for half steps (MICROSTEPS 2: the M0 jumper in under each driver).

MUSIC BOX (no computer needed)
  Songs can live on the board: in Stepper Synth Player, pick the board's COM port and press "Put my songs on the
  board...". Pick songs from Your MIDI songs (it starts with a random set that fits, full MIDI songs first; a line
  shows the space they take and whether they fit), and it puts them into songs.h, compiles the
  sketch and uploads it (it needs the Arduino IDE installed, for its compiler and uploader). songs.h holds your own
  songs: it is never shared or put in the repository.
  The button: a push button on the X- endstop pins (D9 and GND). Tap for the next random song (each song plays once
  before any repeats; when one ends, another random one follows), double tap for the previous one, triple tap to
  play on and on, hold for a second to stop. When every song has played, all four motors play a short finale of
  bird-like chirps and it stops; after a triple tap it starts a new round instead, until you hold the button. The reset or E-STOP button just restarts the board, which then stays quiet until the button is pressed.
  Power the Uno on its own (a USB power bank, or 7-12 V into its barrel jack): the shield's motor supply does not
  power it. MIDI from the computer still plays and stops a stored song.
  Plugged into the computer with Stepper Synth Player open, the button plays the app's songs instead.

TUNING WITH THE MIC
  In Stepper Synth Player, "Tune with the mic..." plays C2 to B5 on all four motors while a microphone listens,
  then shows how sharp or flat each note is and which ones sound clean. Keep them, and songs move onto the clean
  notes, and the board gets a correction for each note (kept in its EEPROM, so stored songs play in tune too).

UPLOADING BY HAND
  1. Open StepperSynth.ino in the Arduino IDE. Tools > Board: Arduino Uno. Tools > Port: the board's COM port.
  2. Close Stepper Synth Player (only one program can use the port), then Upload. No libraries needed.

SETTINGS (top of the sketch)
  MICROSTEPS   set it to the drivers' microstep jumpers: 1 = none, 2 = M0 (DRV8825) / MS1 (A4988) on, 4 = the
               second one, 8 = the first two. Half steps usually run smoother; all four drivers must match.
  STALL_NOTES  notes your motors shake on: on those a motor buzzes back and forth instead of turning. Play the
               scale (C2 to B5) and listen, or measure it, then list the rough notes here.

Current limit (DRV8825): current = 2 x Vref. Keep it at or under your motors' rating; a little under (about 1 A for
1.5 A motors) is quieter and cooler.

Ideas from Jonathan Kayne's Arduino MIDI Stepper Motor Instrument and David Scholten's MIDI Synth (stall mode).
This sketch is written from scratch and is MIT licensed, like the rest of this repository.
