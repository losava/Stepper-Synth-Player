// Stepper Synth firmware: plays MIDI notes on up to four stepper motors (Arduino Uno + CNC Shield V3 + DRV8825 or
// A4988 drivers). Each MIDI channel 1-4 is one motor, playing one note at a time; serial MIDI at 115200 baud, as
// Stepper Synth Player (and Link's Tool Box's Synth Player, or Hairless MIDI-Serial) sends it.
//
// Music box: songs stored on the board (songs.h, written by Stepper Synth Player's "Put my songs on the board") play
// with no computer. A button from BUTTON_PIN to GND: tap for the next random song, double tap for the previous one,
// triple tap to play on and on, hold for a second to stop. Each song plays once before any repeats, and when one ends
// the next random one follows. When every song has played, all four motors play a short finale of bird-like chirps
// (FINALE_DATA, written by the app like the songs) and it stops, unless a triple tap set it playing on and on (then
// a new round starts; holding or a restart ends that). A restart (power on, the reset or E-STOP button) stays quiet
// until the button is pressed. MIDI from the computer stops a stored song and takes over.
//
// With the computer here (Stepper Synth Player open with the board picked: it sends a byte at least every second),
// the button plays the app's songs instead: each press is sent back as one letter, N (tap: a random song), P (double
// tap: the previous one), L (triple tap: on and on) or S (hold: stop), and the app plays the song.
//
// Tuning: the app's "Tune with the mic" measures how sharp or flat each note plays and sends a correction per note
// (SysEx F0 7D 54 note cents+64 F7, -64 to +63 cents), kept in EEPROM, so stored songs play in tune too.
//
// The idea of stepper music on a CNC shield comes from Jonathan Kayne's Arduino MIDI Stepper Motor Instrument, and
// "stall mode" (a motor buzzing back and forth on notes that make it shake) from David Scholten's MIDI Synth. This file
// is written from scratch for Stepper Synth Player. MIT License (see the repository's LICENSE). No libraries needed.

#include <avr/eeprom.h>
#include <avr/pgmspace.h>

// -- settings ------------------------------------------------------------------------------------------------------
#define MICROSTEPS 2          // what the drivers' microstep jumpers are set to: 1 (none), 2 (M0/MS1), 4, 8...
#define BAUD 115200           // serial MIDI speed
#define BUTTON_PIN 9          // the music box button, to GND (CNC Shield V3: the X- endstop pin)
#define HOLD_MS 1000          // holding the button this long stops the song
#define DOUBLE_MS 350         // a second tap within this long: the previous song
#define GAP_MS 1500           // the pause between two stored songs

// Notes (MIDI numbers) played in stall mode: the motor turns the other way every step, so it buzzes in place
// instead of shaking. Fill in the notes your motors shake on (Stepper Synth Player's scale test finds them).
const byte STALL_NOTES[] = {40, 42, 43, 44, 45, 51, 52, 53, 54, 55, 56, 61, 62, 63, 64};   // (the author's board)

// Above this note a motor speeds up from START_NOTE instead of starting at full speed (it might not start at all).
#define HIGHEST_DIRECT 83     // B5
#define START_NOTE 70         // A#4

// -- pins: CNC Shield V3. Channel 1 = Y, 2 = X, 3 = A, 4 = Z (swap these to move a channel to another motor) ---------
const byte STEP_PIN[5] = {0, 3, 2, 12, 4};
const byte DIR_PIN[5] = {0, 6, 5, 13, 7};
#define ENABLE_PIN 8          // the drivers are off while this is HIGH

// -- the stored songs: SONG_COUNT, SONG_START[SONG_COUNT + 1] (where each starts in SONG_DATA) and SONG_DATA. Each
// event: the time since the last one in ms (7 bits a byte, high bit set: more bytes follow), then one byte:
// motor (0-3) << 6 | note - 36 (0-47), or | 63 for "that motor stops".
#if __has_include("songs.h")
#include "songs.h"
#else
#define SONG_COUNT 0
const byte SONG_DATA[] PROGMEM = {0};
const unsigned int SONG_START[] PROGMEM = {0};
#endif
#ifndef FINALE_LEN
#define FINALE_LEN 0
const byte FINALE_DATA[] PROGMEM = {0};
#endif

// -- each motor's state (index 1-4) -----------------------------------------------------------------------------------
bool on[5];                   // playing a note
byte note[5];                 // the note it plays
bool stall[5];                // in stall mode
bool dirNow[5];               // its direction (stall mode flips it)
unsigned long period[5];      // microseconds between steps now
unsigned long target[5];      // microseconds between steps for its note (period comes down to it)
unsigned long nextStep[5];    // when its next step is due (micros)

void noteOff(byte channel, byte n);

#define EE_TUNE 16            // EEPROM: each note's correction in cents (signed), notes 36-83 at EE_TUNE + n - 36

// Microseconds per full step for C2 to B2 (equal temperament, A4 = 440 Hz); each octave up halves them.
const unsigned int BASE_US[12] PROGMEM = {15289, 14431, 13621, 12856, 12135, 11454, 10811, 10204, 9631, 9091, 8581, 8099};

unsigned long periodFor(byte n)
{
  int8_t cents = n >= 36 && n <= 83 ? (int8_t)eeprom_read_byte((uint8_t *)(EE_TUNE + n - 36)) : 0;
  if (cents < -64) cents = 0;                         // (never set: 0xFF reads as -1, close enough; others: none)
  unsigned long us = pgm_read_word(&BASE_US[n % 12]);
  int oct = n / 12 - 3;                               // (octave 0: notes 36-47)
  if (oct < 0) us <<= -oct;
  unsigned long d = (unsigned long)MICROSTEPS << (oct > 0 ? oct : 0);
  us = (us + d / 2) / d;
  return us - (long)us * cents / 1731;                // (a cent sharper: about 1/1731 shorter steps)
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
  if (velocity == 0) { noteOff(channel, n); return; }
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

void noteOff(byte channel, byte n)
{
  if (channel < 1 || channel > 4 || !on[channel] || note[channel] != n) return;   // (an older note's off: ignore)
  on[channel] = false;
  updateEnable();
}

void allOff()
{
  for (byte m = 1; m <= 4; m++) on[m] = false;
  updateEnable();
}

// -- serial MIDI in (note on, note off, all notes off; running status; everything else skipped) ----------------------
byte midiStatus, midiData1;
bool midiHalf;                // the first data byte came, waiting for the second

byte sysex[4], sysexLen;       // a SysEx message coming in (only the app's tuning one is used)
bool inSysex;

void midiByte(byte b)
{
  if (b >= 0xF8) return;                              // (clock and other real-time bytes may come anywhere)
  if (b == 0xF0) { inSysex = true; sysexLen = 0; return; }
  if (inSysex && !(b & 0x80)) { if (sysexLen < 4) sysex[sysexLen] = b; sysexLen++; return; }
  if (inSysex && b == 0xF7 && sysexLen == 4 && sysex[0] == 0x7D && sysex[1] == 0x54 && sysex[2] >= 36 &&
      sysex[2] <= 83)
    eeprom_update_byte((uint8_t *)(EE_TUNE + sysex[2] - 36), (byte)(int8_t)(sysex[3] - 64));   // (a note's tuning)
  inSysex = false;
  if (b & 0x80) { midiStatus = b < 0xF0 ? b : 0; midiHalf = false; return; }
  byte type = midiStatus & 0xF0;
  if (!midiStatus || type == 0xC0 || type == 0xD0) return;   // (unknown, or one data byte: not used)
  if (!midiHalf) { midiData1 = b; midiHalf = true; return; }
  midiHalf = false;
  byte channel = (midiStatus & 0x0F) + 1;
  if (type == 0x90) noteOn(channel, midiData1, b);
  else if (type == 0x80) noteOff(channel, midiData1);
  else if (type == 0xB0 && (midiData1 == 120 || midiData1 == 123) && channel <= 4)   // all sound / notes off
  {
    on[channel] = false;
    updateEnable();
  }
}

// -- the music box ---------------------------------------------------------------------------------------------------
#define FINALE -2
int song = -1;                // the stored song playing, -1: none, FINALE: the finale
const byte *data = SONG_DATA; // what is playing: SONG_DATA or FINALE_DATA
unsigned int pos, songEnd;    // where it is in data
bool onAndOn;                 // a triple tap: new rounds instead of the finale
unsigned long heard;          // when the computer last sent a byte (millis)
bool heardOnce;               // the computer has sent something since the restart
unsigned long due;            // when its next event is due (millis)
// The shuffle lives in EEPROM, so it carries on across restarts and power-offs: each round
// shuffles the songs with that round's seed, and every song plays once before any repeats.
#define EE_MAGIC 0            // 0xA7 once set up
#define EE_COUNT 1            // the number of songs the shuffle was made for (new songs: a new shuffle)
#define EE_NEXT 2             // the next place in this round
#define EE_ROUND 3            // (2 bytes) this round's seed
#if SONG_COUNT > 0
byte bag[SONG_COUNT];
#else
byte bag[1];
#endif

void readDelay()
{
  unsigned long ms = 0;
  byte b;
  do { b = pgm_read_byte(&data[pos++]); ms = (ms << 7) | (b & 0x7F); } while (b & 0x80);
  due += ms;
}

void startSong(int s, unsigned long wait)
{
  allOff();
  song = s;
  data = SONG_DATA;
  pos = pgm_read_word(&SONG_START[s]);
  songEnd = pgm_read_word(&SONG_START[s + 1]);
  due = millis() + wait;
  readDelay();
}

void shuffle(unsigned int seed)
{
  randomSeed(seed + 1);
  for (unsigned int i = 0; i < SONG_COUNT; i++) bag[i] = i;
  for (unsigned int i = SONG_COUNT - 1; i > 0; i--)
  {
    unsigned int j = random(i + 1);
    byte t = bag[i]; bag[i] = bag[j]; bag[j] = t;
  }
}

void randomSong(unsigned long wait)
{
  if (SONG_COUNT == 0) return;
  unsigned int round = eeprom_read_word((uint16_t *)EE_ROUND);
  byte next = eeprom_read_byte((uint8_t *)EE_NEXT);
  if (eeprom_read_byte((uint8_t *)EE_MAGIC) != 0xA7 || eeprom_read_byte((uint8_t *)EE_COUNT) != (byte)SONG_COUNT)
  {
    round = analogRead(A5) * 31 + micros();           // (a fresh start: a random first round)
    next = SONG_COUNT;
    eeprom_update_byte((uint8_t *)EE_MAGIC, 0xA7);
    eeprom_update_byte((uint8_t *)EE_COUNT, (byte)SONG_COUNT);
  }
  if (next >= SONG_COUNT)                             // (a new round, never starting with the song just played)
  {
    shuffle(round);
    byte last = bag[SONG_COUNT - 1];
    round++;
    shuffle(round);
    if (SONG_COUNT > 1 && bag[0] == last) round++;
    next = 0;
    eeprom_update_word((uint16_t *)EE_ROUND, round);
  }
  shuffle(round);
  eeprom_update_byte((uint8_t *)EE_NEXT, next + 1);
  startSong(bag[next], wait);
}

void stopSong()
{
  song = -1;
  allOff();
}

void startFinale(unsigned long wait)
{
  allOff();
  song = FINALE;
  data = FINALE_DATA;
  pos = 0;
  songEnd = FINALE_LEN;
  due = millis() + wait;
  readDelay();
}

void playSong()
{
  while (song != -1 && (long)(millis() - due) >= 0)
  {
    if (pos >= songEnd)
    {
      bool allPlayed = eeprom_read_byte((uint8_t *)EE_NEXT) >= SONG_COUNT;
      if (song == FINALE) stopSong();                 // (then quiet until the next tap: a new round)
      else if (allPlayed && FINALE_LEN && !onAndOn) startFinale(GAP_MS);
      else randomSong(GAP_MS);
      return;
    }
    byte e = pgm_read_byte(&data[pos++]);
    byte m = (e >> 6) + 1, code = e & 0x3F;
    if (code == 63) { on[m] = false; updateEnable(); }
    else noteOn(m, 36 + code, 100);
    if (pos < songEnd) readDelay();
  }
}

// The previous song: the one before it in this round's shuffle (the first of a round plays again).
void previousSong()
{
  if (SONG_COUNT == 0 || eeprom_read_byte((uint8_t *)EE_MAGIC) != 0xA7) return;
  byte next = eeprom_read_byte((uint8_t *)EE_NEXT);   // (the song playing is bag[next - 1])
  if (next >= 2) next--;
  if (next < 1 || next > SONG_COUNT) return;
  shuffle(eeprom_read_word((uint16_t *)EE_ROUND));
  eeprom_update_byte((uint8_t *)EE_NEXT, next);
  startSong(bag[next - 1], 0);
}

bool down;                    // the button, debounced
bool held;                    // this press already stopped the song
byte taps;                    // quick presses so far (1: next song, 2: previous song, 3: on and on)
unsigned long changed, pressed, released;

// The computer is here: it sent something in the last 3 seconds (the app sends a byte every 0.1 to 1 seconds).
bool computerHere()
{
  return heardOnce && millis() - heard < 3000;
}

void readButton()
{
  bool now = digitalRead(BUTTON_PIN) == LOW;
  unsigned long t = millis();
  if (now == down) { changed = t; }
  else if (t - changed > 30)                          // (30 ms steady: a real press or release, not contact bounce)
  {
    down = now;
    if (down) { pressed = t; held = false; }
    else if (!held) { taps++; released = t; }
  }
  if (down && !held && t - pressed >= HOLD_MS)
  {
    held = true; taps = 0; onAndOn = false;
    if (computerHere()) Serial.write('S'); else stopSong();
  }
  if (taps && !down && t - released > DOUBLE_MS)      // (no second tap came: act on what came)
  {
    if (computerHere()) Serial.write(taps >= 3 ? 'L' : taps == 2 ? 'P' : 'N');   // (the app plays its own songs)
    else if (taps >= 3) { onAndOn = true; randomSong(0); }
    else if (taps == 2) previousSong();
    else randomSong(0);
    taps = 0;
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
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Serial.begin(BAUD);
}

void loop()
{
  while (Serial.available())
  {
    heard = millis();
    heardOnce = true;
    if (song != -1) stopSong();                       // (the computer takes over)
    midiByte(Serial.read());
  }
  readButton();
  playSong();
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
