"""The Synth Player page: songs on stepper motors (a board on a USB COM port) or a MIDI device, with no game needed.
MIDI files you play get a button; a song folder lists its MIDI files as buttons too. It is Stepper Synth Player's
window, and a tab in Link's Tool Box (which uses its settings and dialogs)."""
import os
import queue
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import midi_out
import songs as music        # (the songs module; "songs" is a list in places)
import theme
try:
    import nxsave as prefs        # (inside Link's Tool Box: its settings file)
except ImportError:
    import store as prefs         # (Stepper Synth Player on its own: its own settings file)

MIDI_TYPES = ('.mid', '.midi')
FOLDER_MAX = 500                 # buttons shown for one folder


def ask_ocarina_hero(parent, actions):
    """A window to search Ocarina Hero's songs in the player's own copy of it (its folder kept in the settings, asked
    for the first time). Several can be picked (Ctrl or Shift, or Select all). actions: the buttons, [(label, key)].
    Returns (key, [songs picked]) or None when closed."""
    from tkinter import filedialog
    settings = prefs.load_settings()
    folder = settings.get('ocarina_hero_folder')
    songs = None
    while songs is None:
        if not folder:
            folder = filedialog.askdirectory(parent=parent, title='The ocarina-hero folder you downloaded')
            if not folder:
                return None
        try:
            songs = music.ocarina_hero_list(folder)
        except ValueError as err:
            from tkinter import messagebox
            messagebox.showerror('Ocarina Hero songs', str(err), parent=parent)
            folder = None
    if settings.get('ocarina_hero_folder') != str(folder):
        prefs.save_settings({**prefs.load_settings(), 'ocarina_hero_folder': str(folder)})

    win = tk.Toplevel(parent)
    win.title('Ocarina Hero songs')
    win.transient(parent.winfo_toplevel())
    win.configure(background=theme.BG)
    frm = ttk.Frame(win, padding=(16, 14))
    frm.pack(fill='both', expand=True)
    ttk.Label(frm, text='Search').pack(anchor='w')
    text = tk.StringVar()
    entry = ttk.Entry(frm, textvariable=text, width=60)
    entry.pack(fill='x', pady=(4, 8))
    count = ttk.Label(frm, text='', foreground=theme.MUTED)
    count.pack(anchor='w')
    box = tk.Listbox(frm, height=18, width=70, activestyle='none', exportselection=False, selectmode='extended',
                     background=theme.PANEL,
                     foreground=theme.TEXT, selectbackground=theme.SELECT, selectforeground=theme.TEXT,
                     highlightthickness=0, borderwidth=0, font=theme.FONT)
    box.pack(fill='both', expand=True, pady=(4, 8))
    shown = []

    def refresh(*_):
        shown[:] = music.search_songs(songs, text.get())
        box.delete(0, 'end')
        for s in shown:
            box.insert('end', f'{s["title"]}  ·  {s["bpm"]} BPM' + (f'  ·  {s["subtitle"]}' if s['subtitle'] else ''))
        if shown:
            box.selection_set(0)
        counted()

    def counted(*_):
        picked = len(box.curselection())
        count.configure(text=f'{len(shown)} of {len(songs)} songs' + (f', {picked} picked' if picked > 1 else '')
                        + '  (Ctrl or Shift picks several)')
    text.trace_add('write', refresh)
    box.bind('<<ListboxSelect>>', counted)
    out = {}

    def choose(key):
        sel = box.curselection()
        if sel:
            out['v'] = (key, [shown[i] for i in sel])
            win.destroy()

    def pick_all():
        box.selection_set(0, 'end')
        counted()
    row = ttk.Frame(frm)
    row.pack(fill='x')
    ttk.Button(row, text='Close', command=win.destroy).pack(side='right')
    for label, key in reversed(actions):
        ttk.Button(row, text=label, command=lambda k=key: choose(k)).pack(side='right', padx=(0, 6))
    ttk.Button(row, text='Select all', command=pick_all).pack(side='right', padx=(0, 6))
    ttk.Label(row, text='Songs from your copy of Ocarina Hero (ocarinahero.app)', foreground=theme.MUTED).pack(side='left')
    box.bind('<Double-Button-1>', lambda _e: choose(actions[0][1]))
    win.bind('<Return>', lambda _e: choose(actions[0][1]))
    win.bind('<Escape>', lambda _e: win.destroy())
    refresh()
    theme.center(win, parent.winfo_toplevel())
    entry.focus_set()
    win.grab_set()
    parent.wait_window(win)
    return out.get('v')


SIZE_SORTS = ('List order', 'Smallest first', 'Largest first', 'A to Z')
KINDS = ('All songs', 'Full songs (all channels)', 'Short songs')


def pick_board_songs(parent, songs, room, chosen, random_set):
    """A window to pick the songs for the board. songs [(name, bytes, full)]: click a song to pick it or take it off;
    the line under the list shows the space they take of room and whether they fit, and greys out songs too big for
    the space left. Show: all, full or short songs (the list and both buttons use only those). Sort by size or name;
    "Smallest first" picks the most songs that fit. chosen: the indexes picked at first; random_set(indexes) gives a
    random set of those.
    Returns the picked indexes, or None when closed."""
    import board
    win = tk.Toplevel(parent)
    win.title('Put songs on the board')
    win.transient(parent.winfo_toplevel())
    win.configure(background=theme.BG)
    frm = ttk.Frame(win, padding=(16, 14))
    frm.pack(fill='both', expand=True)
    ttk.Label(frm, text='Click songs to put them on the board (click again to take one off). Full = a whole MIDI '
              'file, all its channels; short = a melody or one part. Show picks which ones the list and the buttons '
              'use.', foreground=theme.MUTED).pack(anchor='w')
    top = ttk.Frame(frm)
    top.pack(fill='x', pady=(8, 8))
    ttk.Label(top, text='Search').pack(side='left')
    text = tk.StringVar()
    entry = ttk.Entry(top, textvariable=text, width=40)
    entry.pack(side='left', fill='x', expand=True, padx=(6, 12))
    ttk.Label(top, text='Show').pack(side='left')
    kind = tk.StringVar(value=KINDS[0])
    kind_box = ttk.Combobox(top, textvariable=kind, values=KINDS, state='readonly', width=24)
    kind_box.pack(side='left', padx=(6, 12))
    ttk.Label(top, text='Sort').pack(side='left')
    order = tk.StringVar(value=SIZE_SORTS[0])
    sort_box = ttk.Combobox(top, textvariable=order, values=SIZE_SORTS, state='readonly', width=16)
    sort_box.pack(side='left', padx=(6, 0))
    box = tk.Listbox(frm, height=18, width=70, activestyle='none', exportselection=False, selectmode='multiple',
                     background=theme.PANEL, foreground=theme.TEXT, selectbackground=theme.SELECT,
                     selectforeground=theme.TEXT, highlightthickness=0, borderwidth=0, font=theme.FONT)
    box.pack(fill='both', expand=True, pady=(4, 8))
    meter = ttk.Label(frm, text='', font=(theme.FAMILY, 10, 'bold'))
    meter.pack(anchor='w')
    hint = ttk.Label(frm, text='', foreground=theme.MUTED)
    hint.pack(anchor='w', pady=(2, 8))
    picked, shown = set(chosen), []
    kb = lambda n: f'{n / 1024:.1f} KB'
    size = lambda n: f'{n} bytes' if n < 1024 else kb(n)

    def measure(*_):
        used = board.cost([songs[i][:2] for i in picked])
        left = room - used
        n_full = sum(songs[i][2] for i in picked)
        if left >= 0:
            meter.configure(text=f'{len(picked)} songs ({n_full} full, {len(picked) - n_full} short): {kb(used)} of '
                            f'{kb(room)}. Fits, {kb(left)} left.', foreground=theme.GOLD)
        else:
            meter.configure(text=f'{len(picked)} songs: {kb(used)} of {kb(room)}. Too big: take off {kb(-left)}.',
                            foreground=theme.ERROR)
        for k, i in enumerate(shown):                 # (grey: a song that would not fit in the space left)
            too_big = i not in picked and len(songs[i][1]) + 4 > left
            box.itemconfigure(k, foreground=theme.DIM if too_big else theme.TEXT)
        hint.configure(text=f'Showing {len(shown)} of {len(songs)} songs. Grey ones are too big for the space left.'
                       + (f' At most {board.MAX_SONGS} songs.' if len(picked) > board.MAX_SONGS else ''))
        go.configure(state='normal' if picked and left >= 0 and len(picked) <= board.MAX_SONGS else 'disabled')

    def in_kind():
        k = KINDS.index(kind.get())
        return [i for i, s in enumerate(songs) if k == 0 or bool(s[2]) == (k == 1)]

    def refresh(*_):
        words = text.get().lower().split()
        shown[:] = [i for i in in_kind() if all(w in songs[i][0].lower() for w in words)]
        how = order.get()
        if how == 'Smallest first':
            shown.sort(key=lambda i: len(songs[i][1]))
        elif how == 'Largest first':
            shown.sort(key=lambda i: -len(songs[i][1]))
        elif how == 'A to Z':
            shown.sort(key=lambda i: songs[i][0].lower())
        box.delete(0, 'end')
        for k, i in enumerate(shown):
            name, data, full = songs[i]
            box.insert('end', f'{name}  ·  {size(len(data) + 4)}  ·  {"full" if full else "short"}')
            if i in picked:
                box.selection_set(k)
        measure()

    def clicked(_e=None):
        sel = {shown[k] for k in box.curselection()}
        picked.difference_update(set(shown) - sel)
        picked.update(sel)
        measure()

    def again(new):
        picked.clear()
        picked.update(new)
        refresh()
    out = {}
    row = ttk.Frame(frm)
    row.pack(fill='x')
    ttk.Button(row, text='Cancel', command=win.destroy).pack(side='right')
    go = ttk.Button(row, text='Put on the board', command=lambda: (out.setdefault('v', sorted(picked)), win.destroy()))
    go.pack(side='right', padx=(0, 6))
    ttk.Button(row, text='Clear', command=lambda: again(())).pack(side='left')
    ttk.Button(row, text='Random set (full songs first)', command=lambda: again(random_set(in_kind()))).pack(
        side='left', padx=(6, 0))
    ttk.Button(row, text='Smallest first (the most songs)', command=lambda: again(smallest_first())).pack(
        side='left', padx=(6, 0))
    ttk.Button(row, text='Fill the rest', command=lambda: again(fill_rest())).pack(side='left', padx=(6, 0))

    def fill_rest():
        """The songs picked, and random others (of the ones Show shows, full songs first) in the space left."""
        import random
        rest = [i for i in in_kind() if i not in picked]
        random.shuffle(rest)
        rest.sort(key=lambda i: not songs[i][2])            # (full songs first, each kind in a random order)
        out_, used = sorted(picked), board.cost([songs[i][:2] for i in picked])
        for i in rest:
            if songs[i][1] and len(out_) < board.MAX_SONGS and used + len(songs[i][1]) + 4 <= room:
                out_.append(i)
                used += len(songs[i][1]) + 4
        return out_

    def smallest_first():
        """As many songs as fit (of the ones Show shows): the smallest ones, so the most songs."""
        out_, used = [], 2
        for i in sorted(in_kind(), key=lambda i: len(songs[i][1])):
            if songs[i][1] and len(out_) < board.MAX_SONGS and used + len(songs[i][1]) + 4 <= room:
                out_.append(i)
                used += len(songs[i][1]) + 4
        return out_
    text.trace_add('write', refresh)
    sort_box.bind('<<ComboboxSelected>>', refresh)
    kind_box.bind('<<ComboboxSelected>>', refresh)
    box.bind('<<ListboxSelect>>', clicked)
    win.bind('<Escape>', lambda _e: win.destroy())
    refresh()
    theme.center(win, parent.winfo_toplevel())
    entry.focus_set()
    win.grab_set()
    parent.wait_window(win)
    return out.get('v')


def _is_audio(path):
    return Path(path).suffix.lower() in ('.mp3', '.wav', '.m4a', '.wma', '.flac', '.aac', '.ogg')   # (audio.SUFFIXES)


def _keep_setting(key, value):
    settings = prefs.load_settings()
    if settings.get(key) != value:
        prefs.save_settings({**settings, key: value})


def _date(path):
    """A file's date (its last change), for sorting by newest; 0 when it can't be read."""
    try:
        return Path(path).stat().st_mtime
    except OSError:
        return 0


def _tool(name):
    """A small dialog (ask_text, pick_one): Link's Tool Box's when it is loaded, else this file's own."""
    return getattr(sys.modules.get('mod_loader'), name, None) or globals()['_' + name]


def _ask_text(parent, title, prompt, initial=''):
    """A line of text; None when closed or empty."""
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent.winfo_toplevel())
    win.resizable(False, False)
    frm = ttk.Frame(win, padding=(16, 14))
    frm.pack(fill='both', expand=True)
    ttk.Label(frm, text=prompt, wraplength=460, justify='left').pack(anchor='w')
    var = tk.StringVar(value=initial)
    entry = ttk.Entry(frm, textvariable=var, width=64)
    entry.pack(fill='x', pady=(8, 12))
    out = {}
    row = ttk.Frame(frm)
    row.pack(fill='x')
    ok = lambda *_: (out.setdefault('v', var.get().strip()), win.destroy())
    ttk.Button(row, text='Cancel', command=win.destroy).pack(side='right')
    ttk.Button(row, text='OK', command=ok).pack(side='right', padx=(0, 6))
    win.bind('<Return>', ok)
    win.bind('<Escape>', lambda _e: win.destroy())
    theme.center(win, parent.winfo_toplevel())
    entry.focus_set()
    entry.select_range(0, 'end')
    win.grab_set()
    parent.wait_window(win)
    return out.get('v') or None


def _pick_one(parent, title, labels, items):
    """A small list to pick one of; None when closed."""
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent.winfo_toplevel())
    win.configure(background=theme.BG)
    box = tk.Listbox(win, height=min(len(labels), 12), width=max(40, min(90, max(map(len, labels)) + 2)),
                     activestyle='none', exportselection=False, background=theme.PANEL, foreground=theme.TEXT,
                     selectbackground=theme.SELECT, selectforeground=theme.TEXT, highlightthickness=0,
                     borderwidth=0, font=theme.FONT)
    for t in labels:
        box.insert('end', t)
    box.selection_set(0)
    box.pack(padx=12, pady=(12, 6), fill='both', expand=True)
    out = {}
    row = ttk.Frame(win)
    row.pack(padx=12, pady=(0, 12), fill='x')
    ok = lambda *_: (out.setdefault('i', box.curselection()[0] if box.curselection() else 0), win.destroy())
    ttk.Button(row, text='Cancel', command=win.destroy).pack(side='right')
    ttk.Button(row, text='OK', command=ok).pack(side='right', padx=(0, 6))
    box.bind('<Double-1>', ok)
    theme.center(win, parent.winfo_toplevel())
    win.grab_set()
    parent.wait_window(win)
    return items[out['i']] if 'i' in out else None


class Page(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        outer, page = theme.scroll_frame(self)
        outer.pack(fill='both', expand=True)
        self._inbox = queue.Queue()
        self._stepper = None              # the playing song's stop Event
        self._link = None                 # the board's COM port, kept open (midi_out.Link): its button plays songs here
        self._played = []                 # the songs played (paths), for Previous
        self._on_and_on = False           # a triple tap: another random song when one ends

        box, body = theme.section(page, 'Play on')
        box.pack(fill='x')
        self.hint = ttk.Label(body, text='Play songs on stepper motors: pick your board\'s USB (COM) port and the baud '
                              'its sketch reads MIDI at (close Hairless or the Arduino IDE first), or a MIDI device for '
                              'a synth. No game needed.', style='CardMuted.TLabel', justify='left')
        self.hint.pack(anchor='w')
        row = ttk.Frame(body, style='Card.TFrame')
        row.pack(fill='x', pady=(6, 0))
        ttk.Label(row, text='Play on', style='Card.TLabel').pack(side='left')
        self.device = tk.StringVar()
        self.device_box = ttk.Combobox(row, textvariable=self.device, width=36, state='readonly')
        self.device_box.pack(side='left', padx=(8, 0))
        self.device_box.bind('<<ComboboxSelected>>', lambda _e: self.connect())
        ttk.Button(row, text='Refresh', command=self.refresh_devices).pack(side='left', padx=(6, 0))
        ttk.Label(row, text='Baud (USB)', style='Card.TLabel').pack(side='left', padx=(14, 0))
        self.baud = tk.StringVar(value=str(prefs.load_settings().get('stepper_baud') or 115200))
        ttk.Combobox(row, textvariable=self.baud, values=('115200', '57600', '38400', '31250', '9600'),
                     width=8).pack(side='left', padx=(6, 0))
        self.all_parts = tk.BooleanVar(value=prefs.load_settings().get('synth_all_parts', True))
        ttk.Checkbutton(row, text="Always play all parts (don't ask)", variable=self.all_parts,
                        style='Card.TCheckbutton',
                        command=lambda: _keep_setting('synth_all_parts', self.all_parts.get())).pack(
            side='left', padx=(14, 0))
        notes_row = ttk.Frame(body, style='Card.TFrame')
        notes_row.pack(fill='x', pady=(6, 0))
        ttk.Label(notes_row, text='Notes', style='Card.TLabel').pack(side='left')
        self.own_notes = tk.StringVar(value='D F A B D^')
        ttk.Entry(notes_row, textvariable=self.own_notes, width=34).pack(side='left', padx=(8, 0))
        ttk.Label(notes_row, text='BPM', style='Card.TLabel').pack(side='left', padx=(14, 0))
        self.bpm = tk.StringVar(value=str(music.BPM))
        ttk.Spinbox(notes_row, textvariable=self.bpm, from_=20, to=400, increment=5, width=6).pack(side='left',
                                                                                              padx=(6, 0))
        acts = theme.FlowBar(body, style='Card.TFrame')
        acts.pack(fill='x', pady=(6, 0))
        theme.pill(acts, 'Play a MIDI file...', command=self.play_file, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Play an audio file...', command=self.play_audio, kind=1, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Play a song...', command=self.play_song, kind=2, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Ocarina Hero songs...', command=self.play_ocarina_hero, kind=1, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Play my notes', command=self.play_own, kind=2, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Previous', command=lambda: self.button('P'), kind=2, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Stop', command=self.stop_all, kind=3, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Next', command=lambda: self.button('N'), kind=2, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Put my songs on the board...', command=self.to_board, kind=1, canvas_bg=theme.PANEL)
        theme.pill(acts, 'Tune with the mic...', command=self.tune_with_mic, kind=2, canvas_bg=theme.PANEL)
        self.now = ttk.Label(body, text='Now playing: nothing', style='CardTitle.TLabel')
        self.now.pack(anchor='w', pady=(8, 0))
        self.on_board = ttk.Label(body, text='', style='CardMuted.TLabel', justify='left')
        self.on_board.pack(anchor='w', pady=(2, 0))
        ttk.Button(body, text='Songs on the board...', command=self.see_board_songs).pack(anchor='w', pady=(4, 0))
        self.note = ttk.Label(body, text='', style='CardMuted.TLabel', justify='left')
        self.note.pack(anchor='w', pady=(6, 0))

        box, body = theme.section(page, 'Your MIDI songs')
        box.pack(fill='x', pady=(12, 0))
        self.songs_hint = ttk.Label(body, text='Every MIDI file or Ocarina Hero song you play gets a button here. '
                                    'Right-click one to rename it, choose its part, or delete the button (the file '
                                    'stays).',
                                    style='CardMuted.TLabel', justify='left')
        self.songs_hint.pack(anchor='w')
        self.songs_bar = theme.FlowBar(body, style='Card.TFrame')
        self.songs_tools = theme.ListTools(body, self.songs_bar,
                                           sort=prefs.load_settings().get('sort_synth_songs') or 'A to Z',
                                           on_sort=lambda v: _keep_setting('sort_synth_songs', v))
        self.songs_tools.pack(anchor='w', pady=(6, 0))
        self.songs_bar.pack(fill='x', pady=(6, 0))
        self.song_btns = []

        box, body = theme.section(page, 'Song folder')
        box.pack(fill='x', pady=(12, 0))
        row = ttk.Frame(body, style='Card.TFrame')
        row.pack(fill='x')
        self.folder_label = ttk.Label(row, text='', style='Card.TLabel')
        self.folder_label.pack(side='left')
        ttk.Button(row, text='Choose folder...', command=self.choose_folder).pack(side='left', padx=(10, 0))
        ttk.Button(row, text='Rescan', command=self.show_folder).pack(side='left', padx=(6, 0))
        self.add_all_btn = ttk.Button(row, text='Add all to my songs', command=self.add_folder)
        self.add_all_btn.pack(side='left', padx=(6, 0))
        self.folder_hint = ttk.Label(body, text='', style='CardMuted.TLabel', justify='left')
        self.folder_hint.pack(anchor='w', pady=(6, 0))
        self.folder_bar = theme.FlowBar(body, style='Card.TFrame')
        self.folder_find = theme.ListTools(body, self.folder_bar,
                                           sort=prefs.load_settings().get('sort_synth_folder') or 'A to Z',
                                           on_sort=lambda v: _keep_setting('sort_synth_folder', v))
        self._folder_rows = []                # (each folder button's song: {name, path, bpm?})
        self.folder_bar.pack(fill='x', pady=(6, 0))
        self.folder_btns = []

        theme.watch_wrap(self, [self.hint, self.note, self.songs_hint, self.folder_hint, self.on_board])
        self.show_board_songs()
        self.refresh_devices()
        self.show_songs()
        self.show_folder()
        self.after(200, self._drain)
        self.bind('<Destroy>', lambda e: e.widget is self and self._link and self._link.close())
        if '--selftest' not in sys.argv:                  # (the tests don't restart a board that is plugged in)
            self.after(300, self.connect)

    # -- where to play
    def refresh_devices(self):
        """The list: each USB (COM) port first, then the MIDI output devices."""
        self._targets = {(kind if port in kind else f'{port} ({kind})'): ('serial', port)
                         for port, kind in midi_out.serial_ports()}
        self._targets.update({f'MIDI: {name}': ('midi', i) for i, name in enumerate(midi_out.devices())})
        names = list(self._targets)
        self.device_box.configure(values=names)
        saved = prefs.load_settings().get('stepper_device')
        if self.device.get() not in names:
            self.device.set(saved if saved in names else (names[0] if names else ''))
        if not names:
            self.note.configure(text='Nothing to play on: plug in your board, then press Refresh.'
                                if os.name == 'nt' else 'Stepper motors are for Windows for now.')

    def connect(self):
        """Keeps the picked board's COM port open (and lets go of any other), so its button plays Your MIDI songs.
        Returns the midi_out.Link, or None (a MIDI device, or the port would not open: the note says why)."""
        target = self._targets.get(self.device.get())
        try:
            baud = int(self.baud.get())
        except ValueError:
            baud = 0
        link = self._link
        if link and not link.closed.is_set() and target == ('serial', link.name) and baud == link.baud:
            return link
        if link:
            link.close()
            self._link = None
        if not target or target[0] != 'serial' or not baud:
            return None
        try:
            self._link = midi_out.Link(target[1], baud, lambda b: self._inbox.put(('button', b)))
        except OSError as err:
            self.note.configure(text=f'Could not open the board: {err}')
            return None
        if self._tune():
            self._link.send_tune(self._tune())          # (the board keeps them too; a new board gets them here)
        self.note.configure(text=f'Connected to {target[1]}: the board\'s button plays Your MIDI songs (tap: a random '
                            'one, double tap: the one before, triple tap: on and on, hold: stop).')
        return self._link

    @staticmethod
    def _clean():
        """The notes the motors play cleanly: Tune with the mic's, else the ones measured on the author's box."""
        got = prefs.load_settings().get('stepper_clean')
        return frozenset(got) if isinstance(got, list) and len(got) >= 12 else midi_out.STEPPER_CLEAN

    @staticmethod
    def _tune():
        """Tune with the mic's corrections: {note: cents}."""
        got = prefs.load_settings().get('stepper_tune')
        return {int(k): v for k, v in got.items()} if isinstance(got, dict) else {}

    def tune_with_mic(self):
        """Tune with the mic...: plays C2 to B5 on all four motors, listens, and shows each note's pitch and whether it
        sounds clean; keeping them moves songs onto the clean notes and corrects each note's pitch on the board."""
        import mic
        import threading
        link = self.connect()
        if not link:
            self.note.configure(text='Pick your board\'s USB (COM) port under Play on first.')
            return
        mics = mic.devices()
        if not mics:
            self.note.configure(text='No microphone found: plug one in, then try again.')
            return
        win = tk.Toplevel(self)
        win.title('Tune with the mic')
        win.transient(self.winfo_toplevel())
        win.configure(background=theme.BG)
        frm = ttk.Frame(win, padding=(16, 14))
        frm.pack(fill='both', expand=True)
        ttk.Label(frm, text='Put the microphone near the motors and keep the room quiet. The motors play every note '
                  'from C2 to B5 (about 40 seconds) while the mic listens; then you see how sharp or flat each note '
                  'is, and which ones sound clean.', foreground=theme.MUTED, wraplength=560,
                  justify='left').pack(anchor='w')
        row = ttk.Frame(frm)
        row.pack(fill='x', pady=(10, 6))
        ttk.Label(row, text='Microphone').pack(side='left')
        which = tk.StringVar(value=mics[0])
        ttk.Combobox(row, textvariable=which, values=mics, state='readonly', width=40).pack(side='left', padx=(6, 0))
        status = ttk.Label(frm, text='', font=(theme.FAMILY, 10, 'bold'))
        status.pack(anchor='w', pady=(4, 6))
        box = tk.Listbox(frm, height=16, width=48, activestyle='none', background=theme.PANEL, foreground=theme.TEXT,
                         highlightthickness=0, borderwidth=0, font=('Consolas', 10))
        box.pack(fill='both', expand=True)
        bar = ttk.Frame(frm)
        bar.pack(fill='x', pady=(10, 0))
        stop, inbox, got = threading.Event(), queue.Queue(), {}

        def run(device):
            try:
                link.closed.wait(max(0.0, link.ready_at - time.perf_counter()))
                began, samples = {}, {}
                rec = threading.Thread(target=lambda: samples.setdefault('x', mic.record(
                    mic.scale_seconds() + 2.0, device, lambda: began.setdefault('t', time.perf_counter()))),
                    daemon=True)
                rec.start()
                while 't' not in began and rec.is_alive():
                    time.sleep(0.01)
                stop.wait(1.0)                             # (a second of the room first: how quiet it is)
                played = time.perf_counter()
                midi_out.play(link.port, mic.scale_events(), stop)
                rec.join()
                if stop.is_set():
                    return
                if 'x' not in samples:
                    raise OSError('the microphone recorded nothing')
                inbox.put(('done', mic.analyse(samples['x'], played - began['t'])))
            except OSError as err:
                inbox.put(('error', str(err)))

        def start():
            self.stop_all()
            go.configure(state='disabled')
            keep.configure(state='disabled')
            box.delete(0, 'end')
            status.configure(text='Playing the scale and listening... (about 40 seconds)', foreground=theme.TEXT)
            threading.Thread(target=run, args=(mics.index(which.get()),), daemon=True).start()

        def poll():
            try:
                kind, value = inbox.get_nowait()
            except queue.Empty:
                if win.winfo_exists():
                    win.after(150, poll)
                return
            go.configure(state='normal', text='Again')
            if kind == 'error':
                status.configure(text=f'Could not tune: {value}', foreground=theme.ERROR)
            else:
                got['r'] = value
                for n, (cents, share, clean) in value.items():
                    box.insert('end', f'{mic.name(n):4} {cents:+6.1f} cents  {"clean" if clean else "rough"}'
                                      f'  ({share:.0%} in tune)')
                    box.itemconfigure('end', foreground=theme.TEXT if clean else theme.DIM)
                n_clean = sum(c for _x, _s, c in value.values())
                ok = n_clean >= 12
                status.configure(text=f'{n_clean} of {len(value)} notes clean.' + (
                    ' Keep these: songs use the clean notes, and the board plays each one corrected.' if ok else
                    ' Too few to keep: move the mic closer, or turn it up, and try again.'),
                    foreground=theme.GOLD if ok else theme.ERROR)
                keep.configure(state='normal' if ok else 'disabled')
            win.after(150, poll)

        def keep_them():
            results = got['r']
            self._set_tune([n for n, r in results.items() if r[2]], mic.corrections(results, self._tune()))
            self.note.configure(text='Tuned: songs now use the clean notes the mic found, and the board plays each '
                                'note corrected. (Songs already on the board keep their notes until you put them on '
                                'again.)')
            close()

        def close():
            stop.set()
            win.destroy()
        ttk.Button(bar, text='Close', command=close).pack(side='right')
        ttk.Button(bar, text='Back up current tune...', command=lambda: self.backup_tune(win)).pack(side='left',
                                                                                                 padx=(6, 0))
        ttk.Button(bar, text='Restore a backup...', command=lambda: self.restore_tune(win)).pack(side='left',
                                                                                              padx=(6, 0))
        keep = ttk.Button(bar, text='Keep these', command=keep_them, state='disabled')
        keep.pack(side='right', padx=(0, 6))
        go = ttk.Button(bar, text='Start', command=start)
        go.pack(side='left')
        win.protocol('WM_DELETE_WINDOW', close)
        win.bind('<Escape>', lambda _e: close())
        theme.center(win, self.winfo_toplevel())
        poll()

    @staticmethod
    def board_songs():
        """The names of the songs last put on the board from here (from the settings, else the firmware's songs.h)."""
        got = prefs.load_settings().get('board_songs')
        if isinstance(got, list):
            return got
        try:
            import board
            text = (board.SKETCH / 'songs.h').read_text(encoding='utf-8')
        except (ImportError, OSError):
            return []
        import re
        return re.findall(r'^//   \d+: (.*)$', text, re.M)

    def show_board_songs(self):
        names = self.board_songs()
        if not names:
            self.on_board.configure(text='On the board: no songs yet (Put my songs on the board...).')
            return
        shown = ', '.join(names[:6]) + (f', and {len(names) - 6} more' if len(names) > 6 else '')
        self.on_board.configure(text=f'On the board: {len(names)} song{"s" if len(names) != 1 else ""}: {shown}.')

    def see_board_songs(self):
        """Songs on the board...: a list of them all."""
        names = self.board_songs()
        win = tk.Toplevel(self)
        win.title('Songs on the board')
        win.transient(self.winfo_toplevel())
        win.configure(background=theme.BG)
        frm = ttk.Frame(win, padding=(16, 14))
        frm.pack(fill='both', expand=True)
        ttk.Label(frm, text=f'{len(names)} songs on the board (as last put on it from this computer).',
                  foreground=theme.MUTED).pack(anchor='w')
        box = tk.Listbox(frm, height=min(20, max(3, len(names))), width=60, activestyle='none',
                         background=theme.PANEL, foreground=theme.TEXT, highlightthickness=0, borderwidth=0,
                         font=theme.FONT)
        box.pack(fill='both', expand=True, pady=(8, 8))
        for i, n in enumerate(names, 1):
            box.insert('end', f'{i}. {n}')
        ttk.Button(frm, text='Close', command=win.destroy).pack(anchor='e')
        win.bind('<Escape>', lambda _e: win.destroy())
        theme.center(win, self.winfo_toplevel())

    def _set_tune(self, clean, tune):
        """Keeps the clean notes and corrections ({note: cents}) and sends the corrections to the board."""
        settings = prefs.load_settings()
        prefs.save_settings({**settings, 'stepper_clean': sorted(clean),
                             'stepper_tune': {str(n): c for n, c in sorted(tune.items())}})
        if self._link:
            self._link.send_tune(tune)

    def backup_tune(self, parent):
        """Back up current tune...: the clean notes and corrections in use, saved to a file."""
        import json
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=parent, title='Back up the tune', defaultextension='.json',
                                            initialfile='stepper tune.json', filetypes=[('Tune backups', '*.json')])
        if not path:
            return
        data = {'stepper_clean': sorted(self._clean()), 'stepper_tune': {str(n): c for n, c in
                                                                         sorted(self._tune().items())}}
        try:
            Path(path).write_text(json.dumps(data, indent=1), encoding='utf-8')
        except OSError as err:
            self.note.configure(text=f'Could not back up the tune: {err}')
            return
        self.note.configure(text=f'Tune backed up to {path}.')

    def restore_tune(self, parent):
        """Restore a backup...: a tune backed up before, put back in use (and on the board)."""
        import json
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=parent, title='Restore a tune backup',
                                          filetypes=[('Tune backups', '*.json'), ('All files', '*.*')])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8'))
            clean = [int(n) for n in data['stepper_clean'] if 36 <= int(n) <= 83]
            tune = {int(n): max(-64, min(63, int(c))) for n, c in data['stepper_tune'].items() if 36 <= int(n) <= 83}
            if len(clean) < 12:
                raise ValueError('it has too few clean notes')
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            self.note.configure(text=f'That is not a tune backup: {err}')
            return
        self._set_tune(clean, tune)
        self.note.configure(text=f'Tune restored from {Path(path).name}: {len(clean)} clean notes'
                            + (', and the board has its corrections.' if self._link else '.'))

    def button(self, b):
        """A press of the board's button (midi_out.Link): N a random song, P the one before, L on and on, S stop;
        None: the board was unplugged."""
        if b is None:
            self._link = None
            self.stop_all()
            self.note.configure(text='The board was unplugged. Plug it back in and pick it under Play on.')
        elif b == 'S':
            self.stop_all()
            self.note.configure(text='Stopped (the board\'s button).')
        elif b == 'P' and len(self._played) > 1:
            self._played.pop()
            self.play_path(self._played[-1], keep=False)
        elif b == 'P' and self._played:
            self.play_path(self._played[-1], keep=False)
        else:
            self._on_and_on = self._on_and_on or b == 'L'
            self.play_random()

    def play_random(self):
        """A random song from Your MIDI songs (not the one just played)."""
        import random
        paths = [r['path'] for r in self.songs()]
        if len(paths) > 1 and self._played:
            paths = [p for p in paths if p != self._played[-1]] or paths
        if not paths:
            self.note.configure(text='No songs to play: add some under Your MIDI songs first.')
            return
        self.play_path(random.choice(paths))

    def stop_all(self):
        """Stop: the song, and on and on."""
        self._on_and_on = False
        self.stop()

    def _play(self, events, what):
        target = self._targets.get(self.device.get())
        if not target:
            self.note.configure(text='Pick where to play first (plug in your board, then press Refresh).')
            return False
        if target[0] == 'serial':
            try:
                baud = int(self.baud.get())
            except ValueError:
                self.note.configure(text='Baud is a number, like 115200.')
                return False
            target = (*target, baud)
            events = midi_out.for_steppers(events, clean=self._clean())   # (motors on channels 1-4, clean notes)
        self.stop()
        settings = prefs.load_settings()
        keep = {'stepper_device': self.device.get(), 'stepper_baud': target[2] if target[0] == 'serial' else
                settings.get('stepper_baud')}
        if any(settings.get(k) != v for k, v in keep.items()):
            prefs.save_settings({**settings, **keep})
        link = self.connect() if target[0] == 'serial' else None
        if target[0] == 'serial' and not link:
            return False
        me = {}
        self._stepper = me['s'] = midi_out.play_in_background(target, events,
                                                              lambda err: self._inbox.put(('done', me.get('s'), err)),
                                                              link=link)
        waiting = link and link.ready_at > time.perf_counter()
        self.now.configure(text=f'Now playing: {what}' + ('  (on and on)' if self._on_and_on else ''))
        self.note.configure(text=f'Playing {what} on {self.device.get()}'
                            + (' (starting in 2 seconds while the board restarts).' if waiting else '.'))
        return True

    def stop(self):
        if self._stepper:
            self._stepper.set()
            self._stepper = None
        self.now.configure(text='Now playing: nothing')

    # -- the music box: Your MIDI songs stored on the board, played with its button and no computer
    def song_events(self, row):
        """A song under Your MIDI songs as events (an Ocarina Hero song's melody, or a MIDI file's kept part; all
        parts when none was picked). Raises OSError / ValueError when it can't be read."""
        path = Path(row['path'])
        if path.suffix.lower() == '.json':
            _notes, melody = music.ocarina_hero_file(path)
            return music.melody_events(melody, row.get('bpm') or music.BPM)
        if _is_audio(path):
            path = self._converted(path) or self._convert(path)   # (an audio song: its MIDI file)
        kept = self._parts().get(str(path))
        return music.midi_events(path.read_bytes(), None if kept in (None, 'all') else tuple(kept))

    @staticmethod
    def _midi_for(path):
        """Where an audio file's MIDI file (made by Basic Pitch) is kept: converted/ next to the settings."""
        import hashlib
        tag = hashlib.sha1(os.path.normcase(str(Path(path).resolve())).encode()).hexdigest()[:6]
        folder = Path(getattr(prefs, 'SETTINGS', __file__)).parent / 'converted'
        return folder / f'{Path(path).stem[:60]}-{tag}.mid'

    def _converted(self, path):
        """The audio file's MIDI file when it is made and newer than the file, else None."""
        mid = self._midi_for(path)
        try:
            return mid if mid.stat().st_mtime >= Path(path).stat().st_mtime else None
        except OSError:
            return None

    def _convert(self, path):
        """Makes the audio file's MIDI file with Basic Pitch (raises OSError / ValueError / ImportError)."""
        import audio
        mid = self._midi_for(path)
        audio.convert(path, mid)
        return mid

    def _convert_then(self, path, then):
        """Makes the audio file's MIDI file on a thread (a few seconds a minute of sound), then then(its path)."""
        import threading
        self.note.configure(text=f'Turning {Path(path).name} into MIDI with Basic Pitch... (a few seconds a minute)')

        def work():
            try:
                self._inbox.put(('call', then, self._convert(path)))
            except (OSError, ValueError, ImportError) as err:
                self._inbox.put(('note', f'Could not turn {Path(path).name} into MIDI: {err}'))
        threading.Thread(target=work, daemon=True).start()

    def play_audio(self, path=None):
        """Play an audio file...: an MP3 (or WAV, M4A...) turned into a MIDI file with Basic Pitch (the melody and the
        rest as two parts) and played; the MIDI file gets a button under Your MIDI songs."""
        from tkinter import filedialog
        import audio
        settings = prefs.load_settings()
        path = path or filedialog.askopenfilename(
            parent=self, title='Play an audio file', initialdir=settings.get('audio_folder') or None,
            filetypes=[('Audio files', ' '.join('*' + x for x in audio.SUFFIXES)), ('All files', '*.*')])
        if not path:
            return
        path = str(Path(path))
        if settings.get('audio_folder') != str(Path(path).parent):
            prefs.save_settings({**settings, 'audio_folder': str(Path(path).parent)})
        name = Path(path).stem[:40]

        def play(mid):
            self.add_songs([{'name': name, 'path': str(mid)}])
            self.play_path(str(mid))
        mid = self._converted(path)
        if mid:
            play(mid)
        else:
            self._convert_then(path, play)

    def to_board(self):
        """Put my songs on the board...: pick songs from Your MIDI songs (a random set that fits to start with, full
        MIDI songs first) with the space they take shown; they are written into the firmware, which is compiled and
        uploaded to the board's COM port."""
        from tkinter import messagebox
        try:
            import board
        except ImportError:
            board = None
        target = self._targets.get(self.device.get())
        if not target or target[0] != 'serial':
            self.note.configure(text='Pick your board\'s USB (COM) port under Play on first.')
            return
        if board is None or not board.SKETCH.is_dir():
            self.note.configure(text='The firmware folder is not here: use Stepper Synth Player (it comes with it).')
            return
        songs, bad = [], 0         # (name, bytes, full: a MIDI file with all its parts, which a random set puts on first)
        parts = self._parts()
        for row in self.songs():
            try:
                path = Path(row['path'])
                songs.append((row['name'], board.song_bytes(midi_out.for_steppers(self.song_events(row), clean=self._clean())),
                              path.suffix.lower() != '.json' and parts.get(str(path)) in (None, 'all')))
            except (OSError, ValueError, KeyError, ImportError):
                bad += 1
        if not songs:
            self.note.configure(text='No songs to put on the board: add some under Your MIDI songs first.')
            return

        def random_set(only=range(len(songs))):
            full = [(i, *songs[i][1:2]) for i in only if songs[i][2]]       # (index first: pack returns them)
            short = [(i, *songs[i][1:2]) for i in only if not songs[i][2]]
            return [s[0] for s in board.pack(short, first=full)]
        chosen = pick_board_songs(self, songs, board.ROOM, random_set(), random_set)
        if not chosen:
            return
        picked = [songs[i][:2] for i in chosen]
        if not messagebox.askyesno('Put songs on the board', f'Put these {len(picked)} songs on the board at '
                                   f'{target[1]}?\n\nThis replaces the sketch on the board with Stepper Synth Player\'s '
                                   'firmware and these songs. The button on the X- pins (D9): tap for the next random '
                                   'song, double tap for the previous one, triple tap to play on and on, hold to stop. '
                                   'After every song, a finale, then it stops. A restart (the reset or '
                                   'E-STOP button) stays quiet. MIDI from this app still plays too.',
                                   parent=self):
            return
        self.stop_all()
        if self._link:
            self._link.close()                            # (the upload needs the port)
            self._link = None
        self.note.configure(text=f'Putting {len(picked)} songs on the board at {target[1]}... (about half a minute)')
        port = target[1]

        def work():
            try:
                board.write_songs(picked)
                hexf, size = board.build()
                board.upload(hexf, port)
                msg = (f'Done: {len(picked)} songs on the board ({size} of 32256 bytes). Unplugged from the computer, '
                       'its button plays them; plugged in with this app open, it plays Your MIDI songs.'
                       + (f' ({bad} could not be read.)' if bad else ''))
                self._inbox.put(('board', [name for name, _d in picked]))
            except (OSError, RuntimeError) as err:
                msg = f'Could not put the songs on the board: {err}'
            self._inbox.put(('note', msg))
            self._inbox.put(('connect',))
        import threading
        threading.Thread(target=work, daemon=True).start()

    def _drain(self):
        try:
            while True:
                msg = self._inbox.get_nowait()
                if msg[0] == 'note':
                    self.note.configure(text=msg[1])
                elif msg[0] == 'connect':
                    self.connect()
                elif msg[0] == 'call':
                    msg[1](msg[2])
                elif msg[0] == 'board':
                    _keep_setting('board_songs', msg[1])
                    self.show_board_songs()
                elif msg[0] == 'button':
                    self.button(msg[1])
                elif msg[0] == 'done':
                    _done, stop, err = msg
                    if stop is not self._stepper and self._stepper:
                        continue                          # (a song stopped for the next one)
                    self.note.configure(text=f'Could not play: {err}' if err else 'Finished.')
                    self.now.configure(text='Now playing: nothing')
                    if not err and self._on_and_on and stop is self._stepper and not stop.is_set():
                        self.play_random()                # (on and on: the song ended by itself)
        except queue.Empty:
            pass
        try:
            self.after(200, self._drain)
        except tk.TclError:
            pass

    # -- MIDI files
    @staticmethod
    def _parts():
        parts = prefs.load_settings().get('synth_parts')
        return parts if isinstance(parts, dict) else {}

    def _part(self, path, data, ask=False):
        """The part to play: the one kept for this file, else picked when the file has several (kept then).
        Returns (part or None for all of them, chosen) or None when the picker was closed."""
        kept = self._parts().get(str(path))
        if kept is not None and not ask:
            return (None if kept == 'all' else tuple(kept)), True
        if self.all_parts.get() and not ask:              # (the box on top: all parts, no question)
            return None, False
        parts = music.midi_parts(data)
        pick = _tool('pick_one')
        if len(parts) < 2 or pick is None:
            return None, False
        choice = pick(self, 'Which part should play?', ['All parts'] + [label for _p, label in parts],
                      ['all'] + [list(p) for p, _l in parts])
        if choice is None:
            return None
        settings = prefs.load_settings()
        prefs.save_settings({**settings, 'synth_parts': {**self._parts(), str(path): choice}})
        return (None if choice == 'all' else tuple(choice)), True

    def play_path(self, path, ask_part=False, keep=True):
        """Plays a MIDI file as written (its part kept or picked), or an Ocarina Hero song file. True when it started.
        keep: remember it for Previous (False: Previous itself)."""
        if keep:
            self._played = (self._played + [str(path)])[-50:]
        path = Path(path)
        if path.suffix.lower() == '.json':
            row = next((r for r in self.songs() if r['path'] == str(path)), {})
            return self.play_hero_song({'path': str(path), 'title': row.get('name') or path.stem,
                                        'bpm': row.get('bpm') or music.BPM})
        if _is_audio(path):                                  # (its MIDI file plays: made first if need be)
            mid = self._converted(path)
            if mid:
                return self.play_path(str(mid), ask_part, keep=False)
            self._convert_then(path, lambda m: self.play_path(str(m), ask_part, keep=False))
            return True
        try:
            data = path.read_bytes()
            got = self._part(path, data, ask_part)
            if got is None:
                return False
            events = music.midi_events(data, got[0])
        except FileNotFoundError:
            self.note.configure(text=f'That file is gone: {path}. Right-click its button to delete it.')
            return False
        except (OSError, ValueError) as err:
            self.note.configure(text=f'Could not read that MIDI file: {err}')
            return False
        return self._play(events, self._name_of(path))

    def _name_of(self, path):
        for r in self.songs():
            if r['path'] == str(path):
                return r['name']
        return Path(path).stem

    def play_file(self, path=None):
        """Play a MIDI file...: picks one, plays it, and gives it a button under Your MIDI songs."""
        from tkinter import filedialog
        settings = prefs.load_settings()
        path = path or filedialog.askopenfilename(parent=self, title='Play a MIDI file',
                                                  initialdir=settings.get('midi_folder') or None,
                                                  filetypes=[('MIDI files', '*.mid *.midi'), ('All files', '*.*')])
        if not path:
            return
        path = str(Path(path))
        if settings.get('midi_folder') != str(Path(path).parent):
            prefs.save_settings({**settings, 'midi_folder': str(Path(path).parent)})
        if self.play_path(path):
            self.add_songs([{'name': Path(path).stem[:40], 'path': path}])

    # -- Your MIDI songs (kept in the settings)
    @staticmethod
    def songs():
        rows = prefs.load_settings().get('synth_songs')
        return [r for r in rows if isinstance(r, dict) and r.get('name') and r.get('path')] \
            if isinstance(rows, list) else []

    def _keep(self, rows):
        prefs.save_settings({**prefs.load_settings(), 'synth_songs': rows})
        self.show_songs()

    def show_songs(self):
        for b in self.song_btns:
            b.destroy()
        rows = self.songs()
        self.song_btns = [theme.pill(self.songs_bar, r['name'], command=lambda p=r['path']: self.play_path(p),
                                     kind=1 + i % 3, canvas_bg=theme.PANEL) for i, r in enumerate(rows)]
        for b, r in zip(self.song_btns, rows):
            midi = not r['path'].lower().endswith('.json')       # (an Ocarina Hero song has one part)
            b.bind('<Button-3>', lambda e, row=r, midi=midi: self._menu(e, [('Rename...', lambda: self.rename(row))]
                   + ([('Choose part...', lambda: self.choose_part(row['path']))] if midi else [])
                   + [('Delete', lambda: self.delete(row))]))
        self.songs_tools.set_items([(b, r['name'], i) for i, (b, r) in enumerate(zip(self.song_btns, rows))])

    def add_songs(self, new):
        """Adds songs ({name, path, bpm?}) to Your MIDI songs, leaving out any already there (the same file).
        Returns how many were added."""
        known = {os.path.normcase(r['path']) for r in self.songs()}
        fresh = []
        for row in new:
            key = os.path.normcase(row['path'])
            if key not in known:
                known.add(key)
                fresh.append(row)
        if fresh:
            self._keep(self.songs() + fresh)
        return len(fresh)

    def add_folder(self):
        """Add all to my songs: every song in the song folder gets a button under Your MIDI songs (none twice)."""
        if not self._folder_rows:
            self.note.configure(text='Pick a song folder first.')
            return
        added = self.add_songs(self._folder_rows)
        there = len(self._folder_rows) - added
        self.note.configure(text=f'Added {added} song{"s" * (added != 1)} to Your MIDI songs'
                            + (f' ({there} {"was" if there == 1 else "were"} there already).' if there else '.'))

    def _menu(self, event, items):
        menu = tk.Menu(self, tearoff=0, background=theme.PANEL, foreground=theme.TEXT,
                       activebackground=theme.SELECT, activeforeground=theme.TEXT, borderwidth=0)
        for label, command in items:
            menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def rename(self, row):
        ask = _tool('ask_text')
        name = ask(self, 'Rename', 'A name for this song:', row['name']) if ask else None
        if name and name.strip():
            self._keep([{**r, 'name': name.strip()[:40]} if r['path'] == row['path'] else r for r in self.songs()])

    def choose_part(self, path):
        """Picks the part again for a file (the next plays use it)."""
        if _is_audio(path):
            mid = self._converted(path)
            if not mid:
                self._convert_then(path, lambda m: self.choose_part(str(m)))
                return
            path = str(mid)
        try:
            data = Path(path).read_bytes()
            got = self._part(path, data, ask=True)
        except (OSError, ValueError) as err:
            self.note.configure(text=f'Could not read that MIDI file: {err}')
            return
        if got and not got[1]:
            self.note.configure(text='That file has only one part.')
        elif got:
            self.note.configure(text=f'{Path(path).stem} plays ' + ('all its parts.' if got[0] is None else
                                                                    'the part you picked.'))

    def delete(self, row):
        self._keep([r for r in self.songs() if r['path'] != row['path']])
        self.note.configure(text=f'Deleted the button for "{row["name"]}" (the file is still there).')

    # -- the song folder
    def choose_folder(self):
        from tkinter import filedialog
        settings = prefs.load_settings()
        folder = filedialog.askdirectory(parent=self, title='A folder of MIDI songs',
                                         initialdir=settings.get('synth_folder') or settings.get('midi_folder') or None)
        if folder:
            prefs.save_settings({**settings, 'synth_folder': str(Path(folder))})
            self.show_folder()

    def show_folder(self):
        """A button for each MIDI file in the song folder (looked at again on Rescan)."""
        for b in self.folder_btns:
            b.destroy()
        self.folder_btns, self._folder_rows = [], []
        folder = prefs.load_settings().get('synth_folder')
        self.folder_label.configure(text=folder or 'No folder picked yet')
        if not folder:
            self.folder_hint.configure(text='Pick a folder of MIDI files: each one gets a button. Right-click one to '
                                       'choose its part.')
            return
        if music.ocarina_hero_songs_dir(folder):      # (a copy of Ocarina Hero: its songs, not MIDI files)
            self._show_ocarina_hero(folder)
            return
        try:
            files = sorted((p for p in Path(folder).iterdir() if p.suffix.lower() in MIDI_TYPES and p.is_file()),
                           key=lambda p: p.name.lower())
        except OSError as err:
            self.folder_hint.configure(text=f'That folder could not be read: {err}')
            return
        shown = files[:FOLDER_MAX]
        self._folder_rows = [{'name': p.stem[:40], 'path': str(p), 'date': _date(p)} for p in shown]
        self.folder_hint.configure(text=f'{len(files)} MIDI file{"s" * (len(files) != 1)}'
                                   + (f' (the first {FOLDER_MAX} shown)' if len(files) > FOLDER_MAX else '')
                                   + '. Right-click one to choose its part.')
        self.folder_btns = [theme.pill(self.folder_bar, p.stem[:40], command=lambda p=p: self.play_path(p),
                                       kind=1 + i % 3, canvas_bg=theme.PANEL) for i, p in enumerate(shown)]
        self._folder_done()

    def _show_ocarina_hero(self, folder):
        """The song folder is a copy of Ocarina Hero: a button for each of its songs (played from its melody)."""
        try:
            songs = music.ocarina_hero_list(folder)
        except ValueError as err:
            self.folder_hint.configure(text=str(err))
            return
        shown = songs[:FOLDER_MAX]
        self._folder_rows = [{'name': s['title'][:40], 'path': s['path'], 'bpm': s['bpm'], 'date': _date(s['path']),
                              'find': s['title'] + ' ' + s['subtitle']} for s in shown]
        self.folder_hint.configure(text=f'{len(songs)} songs from your copy of Ocarina Hero'
                                   + (f' (the first {FOLDER_MAX} shown)' if len(songs) > FOLDER_MAX else '') + '.')
        self.folder_btns = [theme.pill(self.folder_bar, s['title'][:40], command=lambda s=s: self.play_hero_song(s),
                                       kind=1 + i % 3, canvas_bg=theme.PANEL) for i, s in enumerate(shown)]
        self._folder_done()

    def _folder_done(self):
        """The folder's buttons: right-click to add one to Your MIDI songs (and a MIDI file's part); search, sort."""
        for b, r in zip(self.folder_btns, self._folder_rows):
            items = [('Add to my songs', lambda r=r: self._add_one(r))]
            if not r['path'].lower().endswith('.json'):
                items.append(('Choose part...', lambda r=r: self.choose_part(r['path'])))
            b.bind('<Button-3>', lambda e, items=items: self._menu(e, items))
        if self.folder_btns:
            self.folder_find.pack(anchor='w', pady=(6, 0), before=self.folder_bar)
        else:
            self.folder_find.pack_forget()
        self.folder_find.set_items([(b, r.get('find') or r['name'], r['date'])
                                    for b, r in zip(self.folder_btns, self._folder_rows)])

    def _add_one(self, row):
        added = self.add_songs([{k: v for k, v in row.items() if k in ('name', 'path', 'bpm')}])
        self.note.configure(text=f'Added "{row["name"]}" to Your MIDI songs.' if added else
                            f'"{row["name"]}" is in Your MIDI songs already.')

    # -- ocarina songs
    def play_song(self):
        """One of the game's songs or your own ocarina songs, as MIDI notes (yours at their own BPM)."""
        pick = _tool('pick_one')
        rows = [(name, notes, None) for name, notes in music.SONGS]
        saved = prefs.load_settings().get('ocarina_songs')
        rows += [(r['name'], r['notes'], r.get('bpm')) for r in (saved if isinstance(saved, list) else [])
                 if isinstance(r, dict) and r.get('name') and r.get('notes')]
        if pick is None:
            return
        row = pick(self, 'Play a song', [r[0] for r in rows], rows)
        if row is not None:
            self._play(music.notes_events(music.parse_notes(row[1]), row[2] or self.speed()), row[0])

    def play_ocarina_hero(self):
        """An Ocarina Hero song (searched in your copy of it), played from its own melody at its own BPM."""
        got = ask_ocarina_hero(self, [('Play', 'play'), ('Add to my songs', 'add')])
        if not got:
            return
        key, picked = got
        if key == 'play':
            picked = picked[:1]
        added = self.add_songs([{'name': s['title'][:40], 'path': s['path'], 'bpm': s['bpm']} for s in picked])
        if key == 'play':
            self.play_hero_song(picked[0])
        else:
            there = len(picked) - added
            self.note.configure(text=f'Added {added} song{"s" * (added != 1)} to Your MIDI songs'
                                + (f' ({there} {"was" if there == 1 else "were"} there already).' if there else '.'))

    def play_hero_song(self, song):
        try:
            _notes, melody = music.ocarina_hero_file(song['path'])
        except (OSError, ValueError, KeyError) as err:
            self.note.configure(text=f'Could not read that song: {err}')
            return False
        return self._play(music.melody_events(melody, song['bpm']), song['title'])

    def speed(self):
        try:
            return max(20, min(400, round(float(self.bpm.get()))))
        except ValueError:
            return music.BPM

    def play_own(self):
        try:
            notes = music.parse_notes(self.own_notes.get())
        except ValueError as err:
            self.note.configure(text=str(err))
            return
        self._play(music.notes_events(notes, self.speed()), 'your notes')
