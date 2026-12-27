"""What a long chat on this device keeps beside the model's window (ADR 0636).

The chat stays whole: its messages in the phone's chat file, and here the text
of the files that came with them. The model's window holds the newer messages
word for word. Of the older ones it gets notes and the pieces that fit the
question, which this finds by meaning, from a vector for each piece, and by
exact words. Nothing here leaves the device, and all of it goes with its chat.
"""
from __future__ import annotations

import contextlib
import heapq
import math
import re
import sqlite3
from array import array
from collections import Counter

from imprint import config

STORE = 'phone-chats.sqlite3'  # beside phone-chats.json; no sync dataset reads it
PIECE = 280            # characters: a fact among a thousand others is missed, and one sentence is found
AROUND = 1_200         # a message this short is shown whole when one of its pieces is found
BY_MEANING, BY_WORDS = 6, 2
# How near a piece must be, and how much nearer the best may be (cosine of the search model's vectors). More pieces
# mislead a small model: a fact asked for plainly was always among the first three.
NEAR, BEHIND = .78, .08
FOLLOWING = 2  # what a question's second reading, with the message before it, may add
_SCHEMA = '''
CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY, chat TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pieces(chat TEXT NOT NULL, message INTEGER NOT NULL, part INTEGER NOT NULL, file TEXT NOT NULL,
    text TEXT NOT NULL, vector BLOB, PRIMARY KEY(chat, message, part)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS long_chats(chat TEXT PRIMARY KEY, start INTEGER NOT NULL DEFAULT 0,
    through INTEGER NOT NULL DEFAULT 0, inside INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '', density REAL NOT NULL DEFAULT 0);
'''
_STATE = ('start', 'through', 'inside', 'notes', 'density')


def _path():
    return config.get_data_dir() / STORE


@contextlib.contextmanager
def _open():
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    try:
        # Deleted text is overwritten, not only unlinked.
        connection.execute('PRAGMA secure_delete=ON')
        connection.executescript(_SCHEMA)
        with connection:
            yield connection
    finally:
        connection.close()


# ── The files' text ──────────────────────────────────────────

def keep_file(chat: str, file_id: str, text: str) -> None:
    with _open() as db:
        db.execute('INSERT OR REPLACE INTO files VALUES(?,?,?)', (file_id, chat, text))


def file_text(file_id: str) -> str | None:
    if not _path().is_file():
        return None
    with _open() as db:
        row = db.execute('SELECT text FROM files WHERE id=?', (file_id,)).fetchone()
    return row[0] if row else None


def keep_only(chats) -> None:
    """Forget every chat that is not one of ``chats``."""
    if not _path().is_file():
        return
    with _open() as db:
        held = {row[0] for table in ('files', 'pieces', 'long_chats') for row in db.execute(f'SELECT DISTINCT chat FROM {table}')}
        for chat in held - set(chats):
            for table in ('files', 'pieces', 'long_chats'):
                db.execute(f'DELETE FROM {table} WHERE chat=?', (chat,))


# ── What the window leaves out ───────────────────────────────

def state(chat: str) -> dict:
    """``start``: the first message the model still gets word for word. ``through``: how many messages the ``notes``
    cover, and ``inside`` how many characters of the next. ``density``: characters a token in this chat, as the engine
    counted them, 0 before it did."""
    with _open() as db:
        row = db.execute(f'SELECT {", ".join(_STATE)} FROM long_chats WHERE chat=?', (chat,)).fetchone()
    return dict(zip(_STATE, row or (0, 0, 0, '', 0.), strict=True))


def update(chat: str, **changes) -> None:
    with _open() as db:
        now = db.execute(f'SELECT {", ".join(_STATE)} FROM long_chats WHERE chat=?', (chat,)).fetchone() or (0, 0, 0, '', 0.)
        values = {**dict(zip(_STATE, now, strict=True)), **changes}
        db.execute(f'INSERT OR REPLACE INTO long_chats(chat, {", ".join(_STATE)}) VALUES(?,?,?,?,?,?)',
                   (chat, *(values.pop(name) for name in _STATE)))
        if values:
            raise ValueError('Unknown part of a long chat')


# ── Pieces and their vectors ─────────────────────────────────

def split(text: str) -> list[str]:
    """Sentences and lines gathered into pieces of up to PIECE characters. Joined, they give the text back."""
    pieces = ['']
    for part in re.split(r'(?<=[.!?…。])(?=\s)|(?<=\n)', text):
        while len(part) > PIECE:  # one long line: cut at a space when there is one
            cut = part.rfind(' ', PIECE // 2, PIECE) + 1 or PIECE
            pieces += [part[:cut]]
            part = part[cut:]
        if len(pieces[-1]) + len(part) > PIECE:
            pieces.append('')
        pieces[-1] += part
    return [piece for piece in pieces if piece]


def add(chat: str, message: int, texts) -> None:
    """Keep one message as pieces: ``texts`` are (file name or '', text). One already kept stays as it is."""
    with _open() as db:
        if db.execute('SELECT 1 FROM pieces WHERE chat=? AND message=?', (chat, message)).fetchone():
            return
        parts = [(name, piece) for name, text in texts for piece in split(text) if piece.strip()]
        db.executemany('INSERT INTO pieces VALUES(?,?,?,?,?,NULL)',
                       [(chat, message, i, name, piece) for i, (name, piece) in enumerate(parts)])


def known(chat: str) -> int:
    """How many of the chat's messages are kept as pieces already, from the first."""
    with _open() as db:
        return (db.execute('SELECT MAX(message) FROM pieces WHERE chat=?', (chat,)).fetchone()[0] or -1) + 1


def without_vector(chat: str, limit: int) -> tuple[list[tuple], int]:
    """Up to ``limit`` pieces that wait for their vector, as (message, part, text), and how many wait."""
    with _open() as db:
        rows = db.execute('SELECT message, part, text FROM pieces WHERE chat=? AND vector IS NULL ORDER BY message, part LIMIT ?',
                          (chat, limit)).fetchall()
        return rows, db.execute('SELECT COUNT(*) FROM pieces WHERE chat=? AND vector IS NULL', (chat,)).fetchone()[0]


def set_vectors(chat: str, rows, vectors) -> None:
    with _open() as db:
        db.executemany('UPDATE pieces SET vector=? WHERE chat=? AND message=? AND part=?',
                       [(array('f', vector).tobytes(), chat, row[0], row[1]) for row, vector in zip(rows, vectors, strict=True)])


# ── Search ───────────────────────────────────────────────────

_WORD = re.compile(r'\w+(?:[.,:/-]\w+)*')


def _words(text: str) -> list[str]:
    return [word for word in _WORD.findall(text.casefold()) if len(word) > 1]


def _by_words(rows, question: str) -> list[int]:
    """The rows that share the question's rarer words, best first. A word that many pieces hold says nothing."""
    asked = set(_words(question))
    counts = [Counter(word for word in _words(text) if word in asked) for *_, text, _ in rows]
    spread = Counter(word for count in counts for word in count)
    common = max(3, len(rows) // 100)
    score = [sum(math.log(1 + len(rows) / spread[word]) * n / (n + 1.2) for word, n in count.items() if spread[word] <= common)
             for count in counts]
    return [i for i in heapq.nlargest(BY_WORDS, range(len(rows)), key=score.__getitem__) if score[i] > 0]


def _by_meaning(rows, question: array | None) -> list[int]:
    if question is None:
        return []
    near = []
    for i, (*_, vector) in enumerate(rows):
        if vector:
            piece = array('f')
            piece.frombytes(vector)
            near.append((math.sumprod(question, piece), i))
    best = heapq.nlargest(BY_MEANING, near)
    return [i for score, i in best if score >= max(NEAR, best[0][0] - BEHIND)]


def _best(rows, question: str, vector) -> list[int]:
    meaning = _by_meaning(rows, array('f', vector) if vector else None)
    words = [i for i in _by_words(rows, question) if i not in meaning]
    # The best by meaning first, then the best by words, so that a small room still holds both.
    return [*meaning[:BY_MEANING // 2], *words, *meaning[BY_MEANING // 2:]]


def find(chat: str, before: int, questions, characters: int) -> list[dict]:
    """The pieces of the messages before ``before`` that fit the questions, as they were written and in the chat's order:
    {'message', 'file', 'text'}. Each comes with what stood around it, and together they stay under ``characters``.
    ``questions`` are (text, vector or None), the one that matters most first."""
    with _open() as db:
        rows = db.execute('SELECT message, part, file, text, vector FROM pieces WHERE chat=? AND message<? ORDER BY message, part',
                          (chat, before)).fetchall()
    place = {(row[0], row[1]): i for i, row in enumerate(rows)}
    parts, whole = Counter(row[0] for row in rows), Counter()
    for row in rows:
        whole[row[0]] += len(row[3])
    first, *others = [_best(rows, *question) for question in questions]
    taken, room = set(), characters
    for i in [*first[:BY_MEANING // 2], *(i for other in others for i in other[:FOLLOWING]), *first[BY_MEANING // 2:]]:
        message, part = rows[i][:2]
        around = range(part - 1, part + 2) if whole[message] > AROUND else range(parts[message])
        wanted = [place[message, j] for j in around if (message, j) in place and place[message, j] not in taken]
        size = sum(len(rows[j][3]) for j in wanted)
        if size > room:
            continue
        taken.update(wanted)
        room -= size
    found = []
    for i in sorted(taken):
        message, part, name, text, _ = rows[i]
        if found and found[-1]['message'] == message and found[-1]['file'] == name and found[-1]['part'] == part - 1:
            found[-1].update(text=found[-1]['text'] + text, part=part)
        else:
            found.append({'message': message, 'part': part, 'file': name, 'text': text})
    return [{key: item[key] for key in ('message', 'file', 'text')} for item in found]
