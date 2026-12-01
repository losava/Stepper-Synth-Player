"""Stepper Synth Player's settings: a small JSON file next to the app. Your ocarina songs from Link's Tool Box are read
from its settings (never written), so Play a song... lists them here too."""
import json
import os
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / 'synth_settings.json'
TOOLBOX = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Programs' / 'Link Toolbox' / 'app' / 'toolbox_settings.json'


def _read(path):
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def load_settings():
    """This app's settings, with Link's Tool Box's ocarina songs when this app has none of its own."""
    doc = _read(SETTINGS)
    if not doc.get('ocarina_songs'):
        songs = _read(TOOLBOX).get('ocarina_songs')
        if isinstance(songs, list):
            doc['ocarina_songs'] = songs
    return doc


def save_settings(doc):
    """Writes the settings (through a temporary file, so a crash can't leave half a file)."""
    mine = _read(SETTINGS)
    if 'ocarina_songs' not in mine and doc.get('ocarina_songs') == _read(TOOLBOX).get('ocarina_songs'):
        doc = {k: v for k, v in doc.items() if k != 'ocarina_songs'}      # (Link's Tool Box's, not copied here)
    tmp = SETTINGS.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: v for k, v in doc.items() if v not in (None, '', [], {})}, indent=1),
                   encoding='utf-8')
    os.replace(tmp, SETTINGS)
