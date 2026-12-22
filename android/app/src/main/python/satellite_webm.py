"""Make Android MediaRecorder's single-track WebM seekable before sync.

Some Android versions reserve a large Void and write just one cue, for
the wrong track. Copy the Opus frames without a codec or a desktop media
library. Accept only the recorder's layout, leaving unfamiliar files alone.
"""
import logging
import mmap
from pathlib import Path

log = logging.getLogger(__name__)

EBML, SEGMENT = 0x1A45DFA3, 0x18538067
INFO, TRACKS, CLUSTER, CUES = 0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1C53BB6B
SEEK_HEAD, VOID = 0x114D9B74, 0xEC
TIMESTAMP, SIMPLE_BLOCK = 0xE7, 0xA3


def _vint(data, pos, end, *, identifier=False):
    """EBML variable-length integer. Only element IDs keep the width marker."""
    if pos >= end:
        raise ValueError('missing variable-length integer')
    width = 9 - data[pos].bit_length()
    if width > (4 if identifier else 8) or pos + width > end:
        raise ValueError('invalid variable-length integer')
    value = int.from_bytes(data[pos:pos + width], 'big')
    return (value if identifier else value - (1 << (7 * width))), pos + width


def _elements(data, start, end):
    """Yield id, element start, body start and exclusive end within one parent."""
    while start < end:
        tag, size_at = _vint(data, start, end, identifier=True)
        size, body = _vint(data, size_at, end)
        stop = body + size
        if size == (1 << (7 * (body - size_at))) - 1:
            if tag != SEGMENT:
                raise ValueError('unknown element size')
            stop = end
        if stop > end:
            raise ValueError('truncated WebM element')
        yield tag, start, body, stop
        start = stop


def _uint(data, start, end):
    if not 1 <= end - start <= 8:
        raise ValueError('invalid unsigned integer')
    return int.from_bytes(data[start:end], 'big')


def _track(data, start, end):
    entry, = ((a, b) for tag, _, a, b in _elements(data, start, end) if tag == 0xAE)
    fields = {tag: (a, b) for tag, _, a, b in _elements(data, *entry)}
    if not {0xD7, 0x83, 0x86} <= fields.keys() or _uint(data, *fields[0x83]) != 2:
        raise ValueError('expected one audio track')
    a, b = fields[0x86]
    if data[a:b].rstrip(b'\0') != b'A_OPUS':
        raise ValueError('expected Opus audio')
    return _uint(data, *fields[0xD7])


def _header(tag, size):
    width = max(1, ((size + 1).bit_length() + 6) // 7)
    return tag.to_bytes((tag.bit_length() + 7) // 8, 'big') + ((1 << (width * 7)) | size).to_bytes(width, 'big')


def _element(tag, body):
    if isinstance(body, int):
        body = body.to_bytes(max(1, (body.bit_length() + 7) // 8), 'big')
    return _header(tag, len(body)) + body


def _blocks(data, segment, track):
    """Each frame's absolute tick, with the original track, flags and audio."""
    for tag, _, start, end in _elements(data, *segment):
        if tag != CLUSTER:
            continue
        base = None
        for kind, at, body, stop in _elements(data, start, end):
            if kind == TIMESTAMP and base is None:
                base = _uint(data, body, stop)
            elif kind == SIMPLE_BLOCK and base is not None:
                number, stamp = _vint(data, body, stop)
                if number != track or stamp + 3 >= stop or data[stamp + 2] & 6:
                    raise ValueError('expected an unlaced audio SimpleBlock')
                tick = base + int.from_bytes(data[stamp:stamp + 2], 'big', signed=True)
                yield tick, data[at:stamp], data[stamp + 2:stop]
            elif kind not in (VOID, 0xA7, 0xAB):  # old Position and PrevSize
                raise ValueError(f'unsupported Cluster element {kind:x}')


def _clusters(data, segment, track, scale):
    """Rebase only the signed 16-bit block timestamps. Bound working memory
    even if a damaged recorder repeats a timestamp indefinitely."""
    base, previous = None, 0
    body = bytearray()
    for tick, prefix, frame in _blocks(data, segment, track):
        if tick < previous:
            raise ValueError('audio timestamps out of order')
        previous = tick
        if base is None or (tick - base) * scale >= 1_000_000_000 or tick - base > 32767:
            if base is not None:
                yield base, _element(CLUSTER, body)
            base = tick
            body = bytearray(_element(TIMESTAMP, base))
        if len(body) + len(frame) > 1024 * 1024:
            raise ValueError('oversized second of audio')
        body.extend(prefix)
        body.extend((tick - base).to_bytes(2, 'big', signed=True))
        body.extend(frame)
    if base is None:
        raise ValueError('no audio blocks')
    yield base, _element(CLUSTER, body)


def _cues(track, positions, start):
    # CueClusterPosition is relative to the Segment body. Fixed-width offsets
    # keep the index the same size when we account for the index itself.
    cues = bytearray()
    for tick, offset in positions:
        target = _element(0xF7, track) + _element(0xF1, (start + offset).to_bytes(8, 'big'))
        cues.extend(_element(0xBB, _element(0xB3, tick) + _element(0xB7, target)))
    return _element(CUES, cues)


def _rewrite(data, output):
    header, segment = _elements(data, 0, len(data))
    if header[0] != EBML or segment[0] != SEGMENT:
        raise ValueError('expected a WebM header and Segment')
    bounds = segment[2:]
    metadata = {}
    track = None
    scale = 1_000_000  # default nanoseconds per tick
    for tag, at, body, stop in _elements(data, *bounds):
        if tag in (SEEK_HEAD, VOID, CUES, CLUSTER):
            continue
        if tag not in (INFO, TRACKS) or tag in metadata:
            raise ValueError(f'unexpected Segment element {tag:x}')
        metadata[tag] = data[at:stop]
        if tag == INFO:
            for field, _, a, b in _elements(data, body, stop):
                if field == 0x2AD7B1:
                    scale = _uint(data, a, b)
        else:
            track = _track(data, body, stop)
    if not scale or INFO not in metadata or TRACKS not in metadata or not track:
        raise ValueError('missing timing or audio track')
    # One sizing pass, one writing pass. Keep one position per second, never
    # the whole recording or a list of its individual packets in Python.
    positions = []
    size = 0
    for tick, cluster in _clusters(data, bounds, track, scale):
        positions.append((tick, size))
        size += len(cluster)
    head = metadata[INFO] + metadata[TRACKS]
    start = len(head) + len(_cues(track, positions, 0))
    output.write(data[:header[3]])
    output.write(_header(SEGMENT, start + size))
    output.write(head)
    output.write(_cues(track, positions, start))
    for _, cluster in _clusters(data, bounds, track, scale):
        output.write(cluster)


def index(audio: Path):
    """Only replace the original after a complete rewrite beside it."""
    # On a restart finish_orphans retries this same recording. Discard its
    # interrupted copy so Delete audio can never leave that copy behind.
    staged = audio.with_name(audio.name + '.indexing')
    try:
        staged.unlink(missing_ok=True)
        with audio.open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data, \
                staged.open('xb') as output:
            _rewrite(data, output)
        staged.replace(audio)
    except (ValueError, OverflowError, OSError, MemoryError) as error:
        log.warning('Recording %s kept its original WebM: %s', audio.parent.name, error)
        try:
            staged.unlink(missing_ok=True)
        except OSError as cleanup:
            log.warning('Could not remove the partial WebM index: %s', cleanup)
