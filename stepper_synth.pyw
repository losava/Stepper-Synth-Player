"""Stepper Synth Player: play MIDI files, Ocarina Hero songs and Zelda's ocarina songs on stepper motors (an Arduino
board on a USB COM port) or a MIDI device. The same player is the Synth Player tab in Link's Tool Box."""
import sys
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store       # noqa: E402
import theme       # noqa: E402
import synth_ui    # noqa: E402

TITLE = 'Stepper Synth Player'
VERSION = '1.0.0'
TABS = ('Synth Player', 'Settings', 'Look')     # (the tabs whose colours the Look tab sets)


class Look(ttk.Frame):
    """Settings > Look: the colours (the same themes as Link's Tool Box), kept in this app's settings."""

    def __init__(self, parent, root):
        super().__init__(parent)
        self.root = root
        t = store.load_settings().get('theme') or {}
        self.preset = tk.StringVar(value=theme.PRESET)
        self.accent = t.get('accent') or theme.DEFAULT_ACCENT
        self.tabs = {k: theme.TAB_COLORS[k] for k in TABS}
        self.swatches = {}
        outer, tab = theme.scroll_frame(self)
        outer.pack(fill='both', expand=True)

        top, body = theme.section(tab, 'Theme')
        top.pack(fill='x')
        row = theme.FlowBar(body, style='Card.TFrame')
        row.pack(fill='x')
        ttk.Label(row, text='Colours', style='Card.TLabel')
        box = ttk.Combobox(row, textvariable=self.preset, values=list(theme.PRESETS), state='readonly', width=20)
        box.bind('<<ComboboxSelected>>', lambda _e: self.apply())
        row = theme.FlowBar(body, style='Card.TFrame')
        row.pack(fill='x', pady=(8, 0))
        ttk.Label(row, text='Accent', style='Card.TLabel')
        self.swatch(row, 'accent')
        ttk.Label(row, text='headings, box titles, the buttons\' focus', style='CardMuted.TLabel')

        card, body = theme.section(tab, 'Tab colours')
        card.pack(fill='x', pady=(12, 0))
        for name in TABS:
            row = theme.FlowBar(body, style='Card.TFrame')
            row.pack(fill='x')
            ttk.Label(row, text=name, style='Card.TLabel', width=14)
            self.swatch(row, name)

        bar = theme.FlowBar(tab)
        bar.pack(fill='x', pady=(16, 0))
        theme.pill(bar, 'Everything back to default', command=self.reset, kind=3)
        self.status = ttk.Label(bar, text='Changes show at once.', foreground=theme.MUTED)

    def color(self, key):
        return self.accent if key == 'accent' else self.tabs[key]

    def swatch(self, parent, key):
        sw = tk.Label(parent, width=4, background=self.color(key), relief='solid', borderwidth=1, cursor='hand2')
        sw.bind('<Button-1>', lambda _e: self.pick(key))
        theme.pill(parent, 'Pick...', command=lambda: self.pick(key), kind=1, canvas_bg=theme.PANEL)
        theme.pill(parent, 'Default', command=lambda: self.default(key), kind=2, canvas_bg=theme.PANEL)
        self.swatches[key] = sw

    def set(self, key, color):
        if key == 'accent':
            self.accent = color
        else:
            self.tabs[key] = color

    def pick(self, key):
        _rgb, color = colorchooser.askcolor(color=self.color(key), parent=self.root,
                                            title='Accent colour' if key == 'accent' else f'Colour of the {key} tab')
        if color:
            self.set(key, color)
            self.apply()

    def default(self, key):
        self.set(key, theme.DEFAULT_ACCENT if key == 'accent' else theme.DEFAULT_TABS[key])
        self.apply()

    def reset(self):
        self.preset.set(theme.DEFAULT_PRESET)
        self.accent = theme.DEFAULT_ACCENT
        self.tabs = {k: theme.DEFAULT_TABS[k] for k in TABS}
        self.apply()

    def apply(self):
        """Keeps the choice in the settings and puts it on everything open."""
        tabs = {k: v for k, v in self.tabs.items() if v.lower() != theme.DEFAULT_TABS[k].lower()}
        settings = {**store.load_settings(), 'theme': {'preset': self.preset.get(), 'accent': self.accent,
                                                         'tabs': tabs}}
        try:
            store.save_settings(settings)
        except OSError as err:
            self.status['text'] = f'Could not keep the choice: {err}'
        theme.refresh(self.root, settings)
        self.root.configure(background=theme.BG)
        for key, sw in self.swatches.items():
            sw.configure(background=self.color(key))


def main():
    root = tk.Tk()
    root.title(TITLE)
    try:
        root.iconphoto(True, tk.PhotoImage(master=root, file=str(Path(__file__).resolve().parent / 'icon.png')))
    except tk.TclError:
        pass                                # (no icon.png: Python's own icon)
    theme.load(store.load_settings())       # (theme.load on its own reads Link's Tool Box's settings)
    theme.apply(root, reload=False)
    root.configure(background=theme.BG)
    root.geometry('1150x860')
    root.minsize(760, 520)
    book = ttk.Notebook(root)
    book.pack(fill='both', expand=True, padx=8, pady=8)
    page = synth_ui.Page(book)
    book.add(page, text='Synth Player')
    settings = ttk.Notebook(book)
    book.add(settings, text='Settings')
    look = Look(settings, root)
    settings.add(look, text='Look')
    theme.color_tabs(book, ['Synth Player', 'Settings'])
    theme.color_tabs(settings, ['Look'])
    if '--selftest' in sys.argv:          # (opens, draws, closes: for the tests)
        def done():
            book.select(settings)
            theme.refresh(root, {'theme': {'preset': 'Light'}})       # (a theme change, not saved)
            root.update()
            print('selftest:', root.title(), '| devices:', list(page.device_box.cget('values')),
                  '| songs:', len(page.song_btns), '| folder:', len(page.folder_btns),
                  '| look:', theme.PRESET, len(look.swatches), 'colours')
            for job in root.tk.splitlist(root.tk.call('after', 'info')):
                root.tk.call('after', 'cancel', job)
            root.destroy()
        root.after(1500, done)
    root.mainloop()


if __name__ == '__main__':
    main()
