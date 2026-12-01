// Stepper Synth firmware: plays MIDI notes on up to four stepper motors (Arduino Uno + CNC Shield V3 + DRV8825 or
// A4988 drivers). Each MIDI channel 1-4 is one motor, playing one note at a time; serial MIDI at 115200 baud, as
// Stepper Synth Player (and Link's Tool Box's Synth Player, or Hairless MIDI-Serial) sends it.
//
// The idea of stepper music on a CNC shield comes from Jonathan Kayne's Arduino MIDI Stepper Motor Instrument, and
// "stall mode" (a motor buzzing back and forth on notes that make it shake) from David Scholten's MIDI Synth. This file
// is written from scratch for Stepper Synth Player. MIT License (see the repository's LICENSE).
//
// Needs the MIDI Library (by Francois Best / FortySevenEffects): Arduino IDE > Library Manager > "MIDI Library".

#include <MIDI.h>
#include <math.h>

// -- settings ------------------------------------------------------------------------------------------------------
#define MICROSTEPS 1          // what the drivers' microstep jumpers are set to: 1 (none), 2 (M0/MS1), 4, 8...
#define BAUD 115200           // serial MIDI speed

// Notes (MIDI numbers) played in stall mode: the motor turns the other way every step, so it buzzes in place
// instead of shaking. Fill in the notes your motors shake on (Stepper Synth Player's scale test finds them).
const byte STALL_NOTES[] = {40, 42, 43, 44, 45, 51, 52, 53, 54, 55, 56};   // (measured on the author's board)

// Above this note a motor speeds up from START_NOTE instead of starting at full speed (it might not start at all).
#define HIGHEST_DIRECT 83     // B5
#define START_NOTE 70         // A#4

// -- pins: CNC Shield V3. Channel 1 = Y, 2 = X, 3 = A, 4 = Z (swap these to move a channel to another motor) ---------
const byte STEP_PIN[5] = {0, 3, 2, 12, 4};
const byte DIR_PIN[5] = {0, 6, 5, 13, 7};
#define ENABLE_PIN 8          // the drivers are off while this is HIGH

// -- each motor's state (index 1-4) -----------------------------------------------------------------------------------
bool on[5];                   // playing a note
byte note[5];                 // the note it plays
bool stall[5];                // in stall mode
bool dirNow[5];               // its direction (stall mode flips it)
unsigned long period[5];      // microseconds between steps now
unsigned long target[5];      // microseconds between steps for its note (period comes down to it)
unsigned long nextStep[5];    // when its next step is due (micros)

MIDI_CREATE_DEFAULT_INSTANCE();

unsigned long periodFor(byte n)
{
  float hz = 440.0 * pow(2.0, (n - 69) / 12.0);
  return (unsigned long)(1000000.0 / hz / MICROSTEPS + 0.5);
}

bool isStall(byte n)
{
  for (byte i = 0; i < sizeof(STALL_NOTES); i++)
    if (STALL_NOTES[i] == n) return true;
  return false;
}

void updateEnable()
{
  bool any = on[1] || on[2] || on[3] || on[4];
  digitalWrite(ENABLE_PIN, any ? LOW : HIGH);
}

void noteOn(byte channel, byte n, byte velocity)
{
  if (channel < 1 || channel > 4) return;
  if (velocity == 0) { noteOff(channel, n, 0); return; }
  stall[channel] = isStall(n);
  // (stall mode: one back-and-forth takes two steps, so it steps twice as fast to sound the right octave)
  target[channel] = periodFor(n) / (stall[channel] ? 2 : 1);
  period[channel] = n > HIGHEST_DIRECT ? periodFor(START_NOTE) : target[channel];
  note[channel] = n;
  on[channel] = true;
  updateEnable();
  delayMicroseconds(2);       // (a driver wants about 1 us after enabling before the first step)
  nextStep[channel] = micros();
}

void noteOff(byte channel, byte n, byte velocity)
{
  if (channel < 1 || channel > 4 || !on[channel] || note[channel] != n) return;   // (an older note's off: ignore)
  on[channel] = false;
  updateEnable();
}

void controlChange(byte channel, byte number, byte value)
{
  if ((number == 120 || number == 123) && channel >= 1 && channel <= 4)   // all sound off / all notes off
  {
    on[channel] = false;
    updateEnable();
  }
}

void setup()
{
  for (byte m = 1; m <= 4; m++)
  {
    pinMode(STEP_PIN[m], OUTPUT);
    pinMode(DIR_PIN[m], OUTPUT);
    digitalWrite(STEP_PIN[m], LOW);
    digitalWrite(DIR_PIN[m], LOW);
  }
  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, HIGH);
  MIDI.begin(MIDI_CHANNEL_OMNI);
  MIDI.setHandleNoteOn(noteOn);
  MIDI.setHandleNoteOff(noteOff);
  MIDI.setHandleControlChange(controlChange);
  Serial.begin(BAUD);
}

void loop()
{
  MIDI.read();
  unsigned long now = micros();
  for (byte m = 1; m <= 4; m++)
  {
    if (!on[m] || (long)(now - nextStep[m]) < 0) continue;
    digitalWrite(STEP_PIN[m], HIGH);
    delayMicroseconds(2);     // (DRV8825: at least 1.9 us)
    digitalWrite(STEP_PIN[m], LOW);
    if (stall[m])
    {
      dirNow[m] = !dirNow[m];
      digitalWrite(DIR_PIN[m], dirNow[m]);
    }
    nextStep[m] += period[m];
    if (period[m] > target[m])                        // speeding up toward a high note
      period[m] -= max((period[m] - target[m]) / 32, 1UL);
  }
}
