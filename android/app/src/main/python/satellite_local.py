"""The model on this device, for Chat while no laptop is reachable (ADRs 0646, 0648).

The Android host downloads the model, starts its engine (llama.cpp's server)
as a program of its own and gives its address: a socket in the app's private
folder, which no other app can open and which is not on the network. Nothing
a turn sends leaves the device.

A chat that outgrows the window the model reads fast is shortened for it, never
in the chat itself: the newer messages stay word for word, and of the older
ones the model gets its own notes and the pieces that fit the question.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import logging
import socket
import threading
import time

import satellite_cloud
import satellite_recall
from imprint.redaction import redact

CLOSED = 'The model stopped before it finished. Ask again.'
TOO_LONG = 'This is longer than the model can hold at once. Attach less.'
TEXT_ONLY = 'The model on this device reads text only. Send pictures and documents when your laptop is reachable.'
# It says what to do and forbids nothing: told "you cannot open their Notes", a model this small answered one fact in
# three with "I cannot access your calendar", and later its own refusals hid the fact.
SYSTEM = ("You are Istaryo's Chat, a friendly assistant on the person's own phone or tablet. This chat is your memory of "
          'them: when they tell you something about themselves, their people or their plans, repeat it briefly so that you both '
          'know it was understood, and when they ask about it later, answer from what they told you. If they ask about something they never told you, say that it is '
          'not in this chat. Answer everything else from what you know. Reply in the language of their message, briefly, '
          'because it may be read aloud.')
LONG = ('This chat is long: you see its newer part whole. After a message comes what a search of the older part found, for '
        'when the message is about something said there.')
NOTES = 'Your notes on the older part:\n'
WRITE_NOTES = ('List what the person told and what they asked for in this part of the conversation, at most 8 lines. Every line is '
               'one short sentence that begins with "The person" and keeps the names, numbers, places and dates as they were '
               'said. What they told about themselves, their people, home, work and plans comes first. Leave out what the '
               'assistant explained.')
NOTE_TAKER = 'You keep the notes of a long conversation between a person and their assistant. Write only the notes.'
# The answer is begun for it: asked for notes on a chat, a model this small often says it has no access to one.
BEGUN = '- The person'
SLICE, LINES = 5_000, 8  # characters of the chat it reads for so many lines: of more it notes less, or goes in circles
SAID, ANSWERED = 700, 120  # characters of each message and of each answer in a slice
LINES_TOKENS = 400
NO_CIRCLES = {'dry_multiplier': .8, 'dry_allowed_length': 8}
REPLY_TOKENS = 2048
# Of 40 facts from the chat the model gave back 37 at 0.2 and 31 at the engine's usual 0.8.
TEMPERATURE = .2
NOTES_TOKENS = 2_000
SLACK = 512
# Up to here the device's AI chip keeps the text's memory: beyond, it reads three times and writes four times slower.
FAST = 65_536
# Fewer characters a token than most text has, until the engine has counted this chat's.
CHARS_PER_TOKEN = 3
TIMEOUT = 900  # seconds without a byte: a full window takes minutes to read
SEARCH_TIMEOUT = 30
BATCH = 32
VECTORS_WAIT = 8  # seconds a question waits for vectors that are still missing; the rest is found by its words
QUIET = 45  # seconds without a question before work that pushes the chat out of the engine


class ModelError(Exception):
    """A turn that failed, in words for the person."""


class _Connection(http.client.HTTPConnection):
    def __init__(self, path, timeout=TIMEOUT):
        super().__init__('model', timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = self.raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)

    def break_off(self):
        """End it from another thread: a read that waits returns at once, and the engine stops working on it."""
        with contextlib.suppress(OSError, AttributeError):
            self.raw.shutdown(socket.SHUT_RDWR)


# The chat the engine holds, from which message on. A question that adds to it is read alone.
_held = {'chat': None, 'start': 0}
_turn = threading.Lock()


def public(host) -> dict | None:
    """What the page shows, or None when this device cannot run it."""
    if host is None:
        return None
    try:
        state = json.loads(str(host.state()))
    except Exception:  # the host's own fault must not hide the rest of the page
        return None
    return state if state.get('able') else None


def answers(host, cloud: dict | None, files=()) -> bool:
    """Whether this device's model takes the turn: it is there, the turn is text, and the person did not
    put their provider first."""
    state = public(host)
    if not state or not state['installed'] or any(f.info['kind'] != 'text' for f in files):
        return False
    return not cloud or state['first']


def _content(message: str, files) -> str:
    words = [redact(message)] if message else []
    words += [f'File "{redact(f.info["name"])}":\n{redact(f.text)}' for f in files]
    return '\n\n'.join(words)


def _texts(row: dict) -> list[tuple[str, str]]:
    """What the model reads of a kept message: (file name or '', text) for its words and each file."""
    words = row['content'] if row['role'] == 'user' else redact(row['content'])  # the question was kept redacted
    texts = [('', words)] if words.strip() else []
    for info in row.get('attachments', []):
        text = satellite_recall.file_text(info['id']) if info['kind'] == 'text' else None
        texts.append((info['name'], text) if text is not None else
                     ('', f"[{'image' if info['kind'] == 'image' else 'file'}: {info['name']}]"))
    return texts


def _said(row: dict) -> str:
    """A kept message in a slice for the notes: what the person said, and how the answer began."""
    who, most = ('The person', SAID) if row['role'] == 'user' else ('The assistant', ANSWERED)
    return '\n'.join(f'{who}{f" attached {name}" if name else ""}: {" ".join(text[:2 * most].split())[:most]}'
                     for name, text in _texts(row))


def _entry(row: dict) -> dict:
    return {'role': row['role'], 'content': '\n\n'.join(f'File "{name}":\n{text}' if name else text for name, text in _texts(row))}


def _entries(rows: list[dict]) -> list[dict]:
    return [_entry(row) for row in rows]


class _Fit:
    """How a chat and its question fit the engine: in tokens, by this chat's own characters a token."""

    def __init__(self, host, kept: dict, entries: list[dict], asked: str = ''):
        self.kept, self.entries, self.asked = kept, entries, asked
        self.density = kept['density'] or CHARS_PER_TOKEN
        # A device with little free memory shortens a chat sooner.
        self.limit = min(FAST, (public(host) or {}).get('window') or FAST)
        self.found = self.limit // 16  # what the pieces of the older part may take

    def tokens(self, texts) -> int:
        return int(sum(len(text) + 24 for text in texts) / self.density)

    def need(self, start: int) -> int:
        """The window for the messages from ``start`` on, with what stands for the older ones."""
        return (self.tokens([SYSTEM, self.asked, *(e['content'] for e in self.entries[start:])]) + REPLY_TOKENS + SLACK
                + (NOTES_TOKENS + self.found if start else 0))

    def recent(self) -> int:
        """Where the newer part begins once the chat is shortened: a question of the person's, three eighths of the
        window before the end, so that many turns fit before the next time."""
        room = max(self.limit * 3 // 8 if not self.asked else
                   min(self.limit * 3 // 8, self.limit - self.need(len(self.entries))), self.limit // 16)
        start = len(self.entries)
        for i in range(len(self.entries) - 1, -1, -1):
            room -= self.tokens([self.entries[i]['content']])
            if room < 0:
                break
            if self.entries[i]['role'] == 'user':
                start = i
        return start


def _start(host, chat_id: str, fit: _Fit) -> int:
    """From which message on the model gets this chat word for word: 0 for all of it."""
    if _held['chat'] == chat_id and _held['start'] <= len(fit.entries) and fit.need(_held['start']) <= host.window():
        return _held['start']
    # A chat that was shortened stays so, unless it now fits with room to spare: reading it all again takes long.
    if fit.need(0) <= (fit.limit // 2 if fit.kept['start'] else fit.limit):
        return 0
    if fit.kept['start'] and fit.need(fit.kept['start']) <= fit.limit:
        return fit.kept['start']
    return max(fit.recent(), min(fit.kept['start'], len(fit.entries)))


def _system(kept: dict, start: int) -> dict:
    words = [SYSTEM, LONG] if start else [SYSTEM]
    if start and kept['notes']:
        words.append(NOTES + kept['notes'])
    return {'role': 'system', 'content': '\n\n'.join(words)}


# ── The older part of a long chat ────────────────────────────

def _embed(host, texts: list[str], hold=lambda connection: None) -> list[list[float]]:
    """Each text's vector, from the small model beside the one that answers."""
    connection = _Connection(str(host.search()), SEARCH_TIMEOUT)
    with contextlib.closing(connection):
        connection.connect()
        hold(connection)
        connection.request('POST', '/v1/embeddings', json.dumps({'input': texts}).encode('utf-8'), {'Content-Type': 'application/json'})
        response = connection.getresponse()
        data = json.loads(response.read())
        if response.status != 200:
            raise ModelError('The search model could not read this.')
    return [item['embedding'] for item in sorted(data['data'], key=lambda item: item['index'])]


def _meaning(rows: list[dict], message: int, text: str) -> str:
    """What a piece's vector is made from. "Seven." means nothing without its question."""
    if len(text) < 80 and message and rows[message]['role'] == 'assistant':
        return rows[message - 1]['content'][-160:] + '\n' + text
    return text


def _add_pieces(chat_id: str, rows: list[dict]) -> None:
    for i in range(satellite_recall.known(chat_id), len(rows)):
        satellite_recall.add(chat_id, i, _texts(rows[i]))


def _add_vectors(host, chat_id: str, rows: list[dict], more, hold=lambda connection: None):
    """Give vectors to the pieces without one while ``more()`` says so; yield how many still wait."""
    while more():
        batch, left = satellite_recall.without_vector(chat_id, BATCH)
        if not batch:
            return
        vectors = _embed(host, [_meaning(rows, message, text) for message, _, text in batch], hold)
        satellite_recall.set_vectors(chat_id, batch, vectors)
        host.touch()
        yield left - len(batch)


def _questions(message: str, rows: list[dict]) -> list[str]:
    """What to look for. "And when was that?" needs the question before it, but by itself too: another message in
    front of it hid what a short question asks (18 of 40 missed on a tablet)."""
    before = next((row['content'] for row in reversed(rows) if row['role'] == 'user'), '')
    return [message[:1000], *([f'{before[-300:]}\n{message}'] if before and len(message) < 60 else [])]


def _found(host, chat_id: str, rows: list[dict], start: int, message: str, characters: int):
    """Yield the status while it looks; return the older pieces that fit the question, as the model reads them."""
    yield {'type': 'status', 'text': 'Looking through the older messages…'}
    _add_pieces(chat_id, rows[:start])
    questions = _questions(redact(message), rows)
    vectors = [None] * len(questions)
    try:
        until = time.monotonic() + VECTORS_WAIT
        for _ in _add_vectors(host, chat_id, rows, lambda: time.monotonic() < until):
            pass
        vectors = _embed(host, questions)
    except Exception as error:  # its words still find much, and the question must be answered
        logging.warning('The older messages were searched by words alone (%s)', type(error).__name__)
    return _quotes(rows, satellite_recall.find(chat_id, start, list(zip(questions, vectors)), characters * 7 // 8))


def _quotes(rows: list[dict], items: list[dict]) -> list[str]:
    parts, last = [], None
    for item in items:
        i, text = item['message'], item['text'].strip()
        if item['file']:
            parts.append(f'From the file "{item["file"]}": {text}')
        elif rows[i]['role'] == 'user':
            parts.append(f'Me: {text}')
            last = i
        else:  # an answer says little without what was asked
            asked = f'Me: {rows[i - 1]["content"][:160]}\n' if i and last != i - 1 else ''
            parts.append(f'{asked}You: {text}')
    return parts


def _looked_up(parts: list[str], message: str) -> list[dict]:
    """The older parts, after the message, as what a search the model made brought back: the form it was trained to read
    such text in. Inside the message they were answered or carried on themselves, also when it was only "thanks". The
    message stands once more at the end, where the model looks first: it then gave back 37 of 40 facts, not 35."""
    return [{'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'search000', 'type': 'function', 'function': {
                'name': 'search_older_messages', 'arguments': json.dumps({'query': message[:200]}, ensure_ascii=False)}}]},
            {'role': 'tool', 'tool_call_id': 'search000',
             'content': 'Found in the older part of this chat:\n' + '\n'.join(f'- {part}' for part in parts)
                        + f'\n\nNow answer the message: {message[:600]}'}]


def _open(host, tokens: int):
    try:
        return json.loads(str(host.open(tokens)))
    except Exception as error:  # Kotlin's exception, with its words for the person
        raise ModelError(str(getattr(error, 'getMessage', lambda: None)() or error)) from None


def _ask(engine: dict, messages: list[dict], tokens: int = REPLY_TOKENS, hold=lambda connection: None, **sampling):
    """Post the turn; return (connection, response), or the number of tokens it needs when the window is too small."""
    connection = _Connection(engine['socket'])
    body = {'messages': messages, 'max_tokens': tokens, 'temperature': TEMPERATURE, 'stream': True,
            'return_progress': True, 'chat_template_kwargs': {'enable_thinking': False}, **sampling}
    try:
        connection.connect()
        hold(connection)
        connection.request('POST', '/v1/chat/completions', json.dumps(body).encode('utf-8'),
                           {'Content-Type': 'application/json', 'Accept': 'text/event-stream'})
        response = connection.getresponse()
        if response.status == 200:
            return connection, response
        try:
            error = json.loads(response.read(1 << 16)).get('error') or {}
        except (ValueError, AttributeError):
            error = {}
    except (OSError, http.client.HTTPException):
        connection.close()
        raise
    connection.close()
    if error.get('type') == 'exceed_context_size_error':
        return int(error.get('n_prompt_tokens') or engine['window']) + REPLY_TOKENS
    raise ModelError('The model could not answer this. Start a new chat and ask again.')


def _learn(chat_id: str, messages: list[dict], tokens: int) -> None:
    """Keep how many characters a token has in this chat, once there is enough of it to tell."""
    if tokens > 2_000:
        density = .97 * sum(len(m['content']) for m in messages) / tokens
        satellite_recall.update(chat_id, density=min(max(density, .2), 6.))


def _older_note(kept: dict, parts: list[str]) -> str:
    seen = ' and '.join(filter(None, [
        'its own notes on the older messages' if kept['notes'] else '',
        f'the {len(parts)} older parts that fit your question best' if len(parts) > 1 else
        'the older part that fits your question best' if parts else '']))
    return f'This chat is long: it read the newer messages{", " + seen if seen else ""}'


def stream(host, chat_id: str, message: str, rows: list[dict], files=None):
    """Yield {'type': 'status'} while it starts and reads, {'type': 'source'} when it does not read all of a long
    chat, then {'type': 'token'}. ``rows`` are the chat's kept messages before this question."""
    rest()
    with _turn:
        yield {'type': 'status', 'text': 'Starting the model on this device…'}
        reply, entries, asked, start = [], _entries(rows), _content(message, files or []), None
        try:
            for _ in range(3):
                kept = satellite_recall.state(chat_id)
                fit = _Fit(host, kept, entries, asked)
                start = _start(host, chat_id, fit)
                _held['chat'] = None
                engine = _open(host, fit.need(start))
                question = [{'role': 'user', 'content': asked}]
                if start:
                    if start != kept['start']:
                        satellite_recall.update(chat_id, start=start)
                    parts = yield from _found(host, chat_id, rows, start, message, int(fit.found * fit.density))
                    yield {'type': 'source', 'here': public(host)['title'], 'older': _older_note(kept, parts)}
                    if parts:
                        question += _looked_up(parts, redact(message))
                messages = [_system(kept, start), *entries[start:], *question]
                answer = _ask(engine, messages)
                if not isinstance(answer, int):
                    break
                # More tokens than its letters suggest, as in other languages and code.
                _learn(chat_id, messages, answer - REPLY_TOKENS)
            else:
                raise ModelError(TOO_LONG)
            connection, response = answer
            with contextlib.closing(connection), response:
                for event in satellite_cloud._events(response):
                    host.touch()
                    progress = event.get('prompt_progress')
                    if isinstance(progress, dict) and progress.get('total'):
                        read = progress.get('processed', 0)
                        if read == progress['total']:
                            _learn(chat_id, messages, read)
                        yield {'type': 'status', 'text': f'Reading… {100 * read // progress["total"]} %'
                               if progress['total'] > 4096 else 'Thinking…'}
                    if text := satellite_cloud._text_of('server', event):
                        reply.append(text)
                        yield {'type': 'token', 'text': text}
        except (OSError, http.client.HTTPException, satellite_cloud.CloudError):
            raise ModelError(str(host.trouble() or CLOSED)) from None
        finally:
            host.rest()
            if reply:  # also when the person stopped it: the chat keeps what came, and so does the engine
                _held.update(chat=chat_id, start=start)
        if not reply:
            raise ModelError(str(host.trouble() or CLOSED))


# ── Between two questions ────────────────────────────────────

class _Stopped(Exception):
    """The person asked something: the engine is theirs."""


class _Tending(threading.Thread):
    """After an answer, gives the chat's pieces their vectors and, before the window is full, has the model write notes
    and reads the shortened chat, so that the next question does not wait for it. It never starts the engine."""

    def __init__(self, host, chat_id, read):
        super().__init__(name='long-chat', daemon=True)
        self.host, self.chat, self.read = host, chat_id, read
        self.stopped = threading.Event()
        self.connection = None

    def hold(self, connection):
        self.connection = connection
        if self.stopped.is_set():
            raise _Stopped

    def stop(self):
        self.stopped.set()
        if self.connection:
            self.connection.break_off()

    def run(self):
        try:
            with _turn:
                rows = self.read()
                if rows and not self.stopped.is_set():
                    _add_pieces(self.chat, rows)
                    for _ in _add_vectors(self.host, self.chat, rows, lambda: not self.stopped.is_set(), self.hold):
                        pass
                    self.shorten(rows)
        except (_Stopped, ModelError, OSError, http.client.HTTPException, satellite_cloud.CloudError):
            pass  # stopped for a question, or the engine closed: the next answer's round goes on
        except Exception as error:
            logging.warning('A long chat was not tended (%s)', type(error).__name__)

    def answer(self, messages: list[dict], tokens: int, **sampling):
        """Yield what the running engine answers: nothing when it holds too little for it."""
        window = 0 if self.stopped.is_set() else self.host.window()
        if not window:
            raise _Stopped
        engine = {**_open(self.host, window), 'window': window}
        self.host.rest()  # nobody waits: the screen may go off
        answer = _ask(engine, messages, tokens, self.hold, **sampling)
        if isinstance(answer, int):
            return
        with contextlib.closing(answer[0]), answer[1] as response:
            for event in satellite_cloud._events(response):
                self.host.touch()
                yield satellite_cloud._text_of('server', event)
        if self.stopped.is_set():  # broken off: half the notes would pass for all of them
            raise _Stopped

    def shorten(self, rows):
        if self.host.window() > FAST:
            return  # a long file is open: the chat gets shorter once the engine starts again
        kept, entries = satellite_recall.state(self.chat), _entries(rows)
        fit = _Fit(self.host, kept, entries)
        if _held['chat'] == self.chat and fit.need(_held['start']) > fit.limit * 3 // 4:
            kept['start'] = max(_held['start'], fit.recent())
            satellite_recall.update(self.chat, start=kept['start'])
            self.warm(entries, kept['start'])
        if kept['through'] < kept['start'] and not self.stopped.wait(QUIET):
            self.note(rows, kept, int(NOTES_TOKENS * fit.density))
            self.warm(entries, kept['start'])

    def note(self, rows, kept, room):
        """Lines on the older messages, a slice at a time. What it wrote stays when it is stopped."""
        _held['chat'] = None
        notes, through = kept['notes'].splitlines(), kept['through']
        while through < kept['start']:
            text = []
            while through < kept['start'] and sum(map(len, text)) < SLICE:
                text.append(_said(rows[through]))
                through += 1
            words = ''
            asked = f'Part of the conversation:\n\n{chr(10).join(text)}\n\n{WRITE_NOTES}'
            with contextlib.closing(self.answer([{'role': 'system', 'content': NOTE_TAKER}, {'role': 'user', 'content': asked},
                                                 {'role': 'assistant', 'content': BEGUN}], LINES_TOKENS, **NO_CIRCLES)) as answer:
                for word in answer:
                    words += word
                    done = words.split('\n')[:-1]
                    if len(done) >= LINES or len(set(done)) < len(done):
                        break
            if words.strip():
                notes += redact(f'{BEGUN} {words.strip()}').splitlines()[:LINES]
            notes = list(dict.fromkeys(line for line in notes if line.strip()))
            while sum(len(line) + 1 for line in notes) > room:
                del notes[0]  # the search still finds what it was about
            satellite_recall.update(self.chat, notes='\n'.join(notes), through=through)

    def warm(self, entries, start):
        """Has the engine read the shortened chat now, not when the person waits for an answer."""
        _held['chat'] = None
        for _ in self.answer([_system(satellite_recall.state(self.chat), start), *entries[start:]], 1):
            pass
        _held.update(chat=self.chat, start=start)


_tending: _Tending | None = None


def tend(host, chat_id: str, read) -> None:
    """Look after a chat once its answer is kept; ``read`` gives its messages."""
    global _tending
    rest()
    _tending = _Tending(host, chat_id, read)
    _tending.start()


def rest(wait: float = 0) -> None:
    """Stop looking after a chat: a question comes, or the chat goes."""
    if _tending:
        _tending.stop()
        if wait and _tending.is_alive():
            _tending.join(wait)
