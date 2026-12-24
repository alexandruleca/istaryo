"""Keep the paths of a message's files out of what people and other devices are shown (ADR 0601).

An agent is told where the files of a message are, so its transcript and its
permission prompts repeat those paths, home folder included. Views name the
file and leave the place out.
"""

from __future__ import annotations

import re

FOLDER = 'message-files'
SHOWN = '[message files]'
_REACH = 400   # the longest home folder looked for before the generated part
# The generated part, also when a view cut it short; separators double inside JSON.
_GENERATED = re.compile(r'\.imprint[\\/]+' + FOLDER + r'[\\/]+(?:[0-9a-f]{32}(?:[\\/]+(\w+\.\w+))?|[0-9a-f]*(?=…))')
_SEGMENT = r'''[^\\/\s"'`:*?<>|](?:[^\\/\r\n"'`:*?<>|]*[^\\/\s"'`:*?<>|])?'''   # a folder's name, with spaces inside it
_HOME = re.compile(rf'(?:[A-Za-z]:|~|\$HOME|%USERPROFILE%)?(?:[\\/]+{_SEGMENT})*[\\/]+$')


def hidden(text: str) -> str:
    """``text`` with each path of a message's file cut to the file's name."""
    if FOLDER not in text:
        return text
    parts, end = [], 0
    for found in _GENERATED.finditer(text):
        before = text[max(end, found.start() - _REACH):found.start()]
        home = _HOME.search(before)
        parts += [text[end:found.start() - (len(home[0]) if home else 0)], SHOWN, f'/{found[1]}' if found[1] else '']
        end = found.end()
    return ''.join([*parts, text[end:]])


def hidden_in(value):
    """:func:`hidden` for every text in a JSON value."""
    if isinstance(value, str):
        return hidden(value)
    if isinstance(value, dict):
        return {key: hidden_in(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [hidden_in(item) for item in value]
    return value
