"""The model on this device, for Chat while no laptop is reachable (ADR 0634).

The Android host downloads the model, starts its engine (llama.cpp's server)
as a program of its own and gives its address: a socket in the app's private
folder, which no other app can open and which is not on the network. Nothing
a turn sends leaves the device.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import socket
import threading

import satellite_cloud
from imprint.redaction import redact

CLOSED = 'The model stopped before it finished. Ask again.'
TEXT_ONLY = 'The model on this device reads text only. Send pictures and documents when your laptop is reachable.'
SYSTEM = ('You are Istaryo\'s Chat, running on the person\'s own phone or tablet. No paired laptop is reachable, so '
          'you cannot search their memory, Notes or files. Answer from the conversation alone, and say so when a '
          'question needs their memory or when you are not sure. Keep answers short: they may be read aloud.')
REPLY_TOKENS = 2048
# Fewer characters a token than most text has, so that the first window chosen usually holds the chat.
CHARS_PER_TOKEN = 3
TIMEOUT = 900  # seconds without a byte: a full window takes minutes to read


class ModelError(Exception):
    """A turn that failed, in words for the person."""


class _Connection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__('model', timeout=TIMEOUT)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


# The chat the engine has read last, word for word. Its next question then adds to what the engine
# holds instead of having it read all again, and still finds the files the chat itself keeps by name only.
_talk = {'chat': None, 'messages': []}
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


def _messages(chat_id: str, message: str, history: list[dict], files) -> list[dict]:
    asked = {'role': 'user', 'content': _content(message, files)}
    # A retry asks again the last question it holds, which the history then leaves out.
    held = _talk['messages'][:len(history)]
    if _talk['chat'] == chat_id and [m['role'] for m in held] == [m['role'] for m in history]:
        return [*held, asked]
    earlier = [{'role': m['role'], 'content': redact(m['content'])} for m in history if m['content'].strip()]
    return [*earlier, asked]


def _open(host, tokens: int):
    try:
        return json.loads(str(host.open(tokens)))
    except Exception as error:  # Kotlin's exception, with its words for the person
        raise ModelError(str(getattr(error, 'getMessage', lambda: None)() or error)) from None


def _ask(engine: dict, messages: list[dict]):
    """Post the turn; return (connection, response), or the number of tokens it needs when the window is too small."""
    connection = _Connection(engine['socket'])
    body = {'messages': [{'role': 'system', 'content': SYSTEM}, *messages], 'max_tokens': REPLY_TOKENS, 'stream': True,
            'return_progress': True, 'chat_template_kwargs': {'enable_thinking': False}}
    try:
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


def stream(host, chat_id: str, message: str, history: list[dict], files=None):
    """Yield {'type': 'status'} while it starts and reads, then {'type': 'token'}."""
    with _turn:
        messages = _messages(chat_id, message, history, files or [])
        tokens = sum(len(m['content']) for m in messages) // CHARS_PER_TOKEN + REPLY_TOKENS + 512
        _talk.update(chat=None, messages=[])
        yield {'type': 'status', 'text': 'Starting the model on this device…'}
        reply = []
        try:
            engine = _open(host, tokens)
            asked = _ask(engine, messages)
            if isinstance(asked, int):  # more tokens than its letters suggest, as in other languages and code
                asked = _ask(engine := _open(host, asked), messages)
                if isinstance(asked, int):
                    raise ModelError('This chat is longer than the model can hold at once. Start a new chat, or attach less.')
            connection, response = asked
            with contextlib.closing(connection), response:
                for event in satellite_cloud._events(response):
                    host.touch()
                    progress = event.get('prompt_progress')
                    if isinstance(progress, dict) and progress.get('total'):
                        done = 100 * progress.get('processed', 0) // progress['total']
                        yield {'type': 'status', 'text': f'Reading… {done} %' if progress['total'] > 4096 else 'Thinking…'}
                    if text := satellite_cloud._text_of('server', event):
                        reply.append(text)
                        yield {'type': 'token', 'text': text}
        except (OSError, http.client.HTTPException, satellite_cloud.CloudError):
            raise ModelError(str(host.trouble() or CLOSED)) from None
        finally:  # also when the person stops the reply: the chat keeps what came, and so does this
            host.rest()
            _talk.update(chat=chat_id, messages=[*messages, *([{'role': 'assistant', 'content': ''.join(reply)}] if reply else [])])
        if not reply:
            raise ModelError(str(host.trouble() or CLOSED))
