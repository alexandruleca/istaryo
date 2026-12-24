"""Uploads for Chat (ADR 0570) and for hosted agent sessions (:mod:`.hosted.attachments`).
Validate the whole batch before saving any of it."""
from __future__ import annotations

import base64
import html
import io
import re
import secrets
from dataclasses import dataclass
from importlib.util import find_spec
from urllib.parse import quote

from . import redaction

MAX_FILES = 6
MAX_REQUEST = 16 << 20
MAX_IMAGE = 2 << 20
MAX_TEXT = 256 << 10
MAX_DOCUMENT = 10 << 20
NAME_CHARS = 128
# Read past a long document's cut, so a secret that crosses it is recognized whole.
MARGIN = 16 << 10
IMAGE_TURNS = 3
LOCAL_NOTE = "The local model can't read images. Choose a cloud model in Chat settings to send them."
TOO_LARGE = "Send a message and files totaling less than 16 MB, including base64."
UNSAFE = '<>:"|?*'  # what a file name may not hold on Windows
CUT = "\n[Extracted text cut at 256 KB.]"

# Only document readers. In particular, never dispatch a claimed image, archive
# or arbitrary client MIME to ingestion (which can also run OCR and audio jobs).
_DOCUMENTS = {
    'pdf': ('application/pdf', 'pypdf'),
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'docx'),
    'pptx': ('application/vnd.openxmlformats-officedocument.presentationml.presentation', 'pptx'),
    'xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'openpyxl'),
    'rtf': ('application/rtf', 'striprtf'),
    'epub': ('application/epub+zip', 'ebooklib'),
    'doc': ('application/msword', None),
    'xls': ('application/vnd.ms-excel', None),
    'ppt': ('application/vnd.ms-powerpoint', None),
    'odt': ('application/vnd.oasis.opendocument.text', None),
    'ods': ('application/vnd.oasis.opendocument.spreadsheet', None),
    'odp': ('application/vnd.oasis.opendocument.presentation', None),
}
_READERS = dict(_DOCUMENTS.values())
_IMAGES = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'GIF': 'image/gif', 'WEBP': 'image/webp'}


class Refused(ValueError):
    status = 400


class TooLarge(Refused):
    status = 413


@dataclass
class Upload:
    info: dict
    data: bytes
    text: str = ''


def _kreuzberg() -> bool:
    from .extractors.kreuzberg import _get_kreuzberg_enabled
    return _get_kreuzberg_enabled() and find_spec('kreuzberg') is not None


def capabilities(images: bool, note: str = LOCAL_NOTE) -> dict:
    documents = any(reader and find_spec(reader) for _, reader in _DOCUMENTS.values()) or _kreuzberg()
    return {'images': images, 'documents': documents, 'max_files': MAX_FILES,
            'max_image_bytes': MAX_IMAGE, 'max_text_bytes': MAX_TEXT, 'max_document_bytes': MAX_DOCUMENT,
            **({} if images else {'note': note})}


def _document(name: str, data: bytes, mime: str, reader: str | None) -> str:
    from . import extractors
    unavailable = f"No document reader is installed for {name}. Send its text instead."
    if not ((reader and find_spec(reader)) or _kreuzberg()):
        raise Refused(unavailable)
    try:
        docs = extractors.dispatch_by_mime(mime, data)
        text = '\n\n'.join(doc.text for doc in docs)
    except extractors.ExtractorUnavailable:
        raise Refused(unavailable) from None
    except (ValueError, OSError, RuntimeError):
        raise Refused(f"Could not read {name}. Send its text instead.") from None
    if not text.strip():
        raise Refused(f"Could not find any text in {name}.")
    return text


def redact_all(texts: list[str]) -> list[str]:
    try:
        return redaction.redact_all(texts)
    except RuntimeError:
        raise Refused('The files could not be redacted. Check the Privacy Filter settings.') from None


def _safe_names(given: list[str]) -> list[str]:
    """File names as sent, redacted, then made safe and short. In that order:
    a name without its colon, or cut, may no longer show that it holds a secret."""
    names = [redaction.clean_name(name.replace('\\', '/').rsplit('/', 1)[-1], UNSAFE) for name in redact_all(given)]
    # Again: a character taken out may have hidden one.
    return [redaction.shorten(name.strip(' .'), NAME_CHARS).rstrip(' .') or 'attachment' for name in redact_all(names)]


def _fit(texts: list[str]) -> list[str]:
    """Documents' texts, redacted and then cut to the limit. A longer one is
    read only MARGIN past it, and that end is left out, as it may begin a
    secret that could not be recognized."""
    window = MAX_TEXT + MARGIN
    fitted = []
    for text, whole in zip(redact_all([text[:window] for text in texts]), texts):
        if more := len(whole) > window:
            text = text[:-MARGIN]
        if more or len(text.encode('utf-8')) > MAX_TEXT:
            room = len(text.encode('utf-8')[:MAX_TEXT - len(CUT)].decode('utf-8', errors='ignore'))
            text = redaction.shorten(text, room) + CUT
        fitted.append(text)
    return fitted


def _image_mime(data: bytes) -> str | None:
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def _image(data: bytes, name: str, images: bool, note: str) -> dict:
    # Only open the four raster formats, by signature. Pillow never sees a filename.
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data), formats=list(_IMAGES)) as im:
            info = {'kind': 'image', 'mime': _IMAGES[im.format], 'width': im.width, 'height': im.height}
            im.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Refused(f"Could not read the image {name}.") from None
    if not images:
        raise Refused(note)
    return info


def _upload(item: dict, name: str) -> Upload:
    leaf = item['name'].replace('\\', '/').rsplit('/', 1)[-1]
    try:
        data = base64.b64decode(item['data'], validate=True)
    except ValueError:
        raise Refused(f"Send {name} as plain base64 without a data prefix.") from None
    info = {'id': secrets.token_hex(16), 'name': name, 'size': len(data)}
    if image := _image_mime(data):
        if len(data) > MAX_IMAGE:
            raise TooLarge(f"{name} is over the 2 MB image limit.")
        return Upload({**info, 'kind': 'image', 'mime': image}, data)
    ext = leaf.lower().rpartition('.')[2] if '.' in leaf else ''
    mime = item['mime'].partition(';')[0].strip().lower()
    if mime.startswith('image/') or ext in ('png', 'jpeg', 'jpg', 'gif', 'webp'):
        raise Refused(f"{name} is not a readable PNG, JPEG, WebP or GIF image.")
    document = _DOCUMENTS[ext][0] if ext in _DOCUMENTS else mime
    if document in _READERS:
        if len(data) > MAX_DOCUMENT:
            raise TooLarge(f"{name} is over the 10 MB document limit.")
        return Upload({**info, 'kind': 'document', 'mime': document}, data)
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        text = None
    if text is None or '\0' in text:
        raise Refused(f"Cannot read {name}. Choose an image, a UTF-8 text file or a supported document.")
    if len(data) > MAX_TEXT:
        raise TooLarge(f"{name} is over the 256 KB text limit.")
    if not re.fullmatch(r'[a-z0-9.+-]{1,64}/[a-z0-9.+-]{1,64}', mime):
        mime = 'text/plain'
    return Upload({**info, 'kind': 'text', 'mime': mime}, data, text)


def unpack(body: dict) -> list[Upload]:
    """Checks shared with Ranyar, which has neither Pillow nor document readers."""
    items = body.get('attachments', [])
    if not isinstance(items, list):
        raise Refused("Send attachments as a list of files.")
    if len(items) > MAX_FILES:
        raise Refused("Send at most 6 files with one message.")
    if not isinstance(body.get('message', ''), str):
        raise Refused("The message must be text.")
    if not all(isinstance(item, dict) and all(isinstance(item.get(k), str) for k in ('name', 'mime', 'data'))
               for item in items):
        raise Refused("Each file needs a name, type and base64 data.")
    return [_upload(item, name) for item, name in zip(items, _safe_names([item['name'] for item in items]))]


def validate(body: dict, images: bool, note: str = LOCAL_NOTE) -> list[Upload]:
    """The files of a message, their names and the documents' text redacted. A
    text file's text is as sent. ``note`` says why images are refused when
    ``images`` is false."""
    files = unpack(body)
    for file in files:
        info = file.info
        if info['kind'] == 'image':
            info.update(_image(file.data, info['name'], images, note))
        elif info['kind'] == 'document':
            file.text = _document(info['name'], file.data, info['mime'], _READERS[info['mime']])
    documents = [file for file in files if file.info['kind'] == 'document']
    for file, text in zip(documents, _fit([file.text for file in documents])):
        file.text = text
    return files


async def read_body(request) -> bytearray:
    """A request's body, refused as soon as it reaches the limit."""
    if int(request.headers.get('content-length', 0)) >= MAX_REQUEST:
        raise TooLarge(TOO_LARGE)
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) >= MAX_REQUEST:
            raise TooLarge(TOO_LARGE)
        data.extend(part)
    return data


def headers(info: dict) -> dict:
    image = info['kind'] == 'image'
    return {'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': 'sandbox',
            'Cache-Control': 'no-store', 'Content-Type': info['mime'] if image else 'application/octet-stream',
            'Content-Disposition': 'inline' if image else "attachment; filename*=UTF-8''" + quote(info['name'], safe='')}


def block(name: str, text: str) -> str:
    return f'<attachment name="{html.escape(name)}">{text}</attachment>'


def content(message: str, files: list[Upload]) -> str | list:
    """Only the chosen vision model gets the bytes. Keep names for text-only views.

    The files' text and names are redacted. The typed words go as written, as
    every Chat message does (docs/redaction.md); a phone's question arrives
    already redacted."""
    if not files:
        return message
    blocks, pictures, names = [], [], []
    for file in files:
        name = file.info['name']
        if file.info['kind'] != 'image':
            blocks.append(block(name, file.text))
        elif file.data:
            url = f"data:{file.info['mime']};base64," + base64.b64encode(file.data).decode('ascii')
            pictures.append({'type': 'image_url', 'image_url': {'url': url}})
            names.append(name)
        else:
            blocks.append(f'[image: {name}]')
    cleaned = redact_all([*blocks, *names])
    text = '\n\n'.join(([message] if message else []) + cleaned[:len(blocks)])
    for picture, label in zip(pictures, cleaned[len(blocks):]):
        picture['_name'] = label
    return [{'type': 'text', 'text': text}, *pictures] if pictures else text


def plain(value: str | list | None) -> str:
    if not isinstance(value, list):
        return value or ''
    return '\n'.join(part['text'] if part['type'] == 'text' else f"[image: {part.get('_name', 'image')}]"
                     for part in value)


def with_text(value: str | list, text: str) -> str | list:
    if not isinstance(value, list):
        return text
    return [{'type': 'text', 'text': text}, *(part for part in value if part['type'] == 'image_url')]


def append_text(value: str | list, suffix: str) -> str | list:
    if not isinstance(value, list):
        return value + suffix
    return with_text(value, ''.join(p['text'] for p in value if p['type'] == 'text') + suffix)
