"""Stepper Synth Player: play MIDI files, Ocarina Hero songs and Zelda's ocarina songs on stepper motors (an Arduino
board on a USB COM port) or a MIDI device. The same player is the Synth Player tab in Link's Tool Box."""
import sys
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theme       # noqa: E402
import synth_ui    # noqa: E402

TITLE = 'Stepper Synth Player'
VERSION = '1.0.0'


def main():
    root = tk.Tk()
    root.title(TITLE)
    theme.apply(root)
    root.configure(background=theme.BG)
    root.geometry('1150x860')
    root.minsize(760, 520)
    page = synth_ui.Page(root)
    page.pack(fill='both', expand=True)
    if '--selftest' in sys.argv:          # (opens, draws, closes: for the tests)
        def done():
            print('selftest:', root.title(), '| devices:', list(page.device_box.cget('values')),
                  '| songs:', len(page.song_btns), '| folder:', len(page.folder_btns))
            for job in root.tk.splitlist(root.tk.call('after', 'info')):
                root.tk.call('after', 'cancel', job)
            root.destroy()
        root.after(1500, done)
    root.mainloop()


if __name__ == '__main__':
    main()
