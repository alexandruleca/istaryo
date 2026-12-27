"""Secrets replaced with placeholders before memory text is stored (ADR 0060).

Every memory and fact passes through :func:`redact_all` on its way into
storage, before its logical ID is computed and its text embedded, so a
credential never reaches Qdrant, the graph database or a sync stream. A
secret becomes ``[REDACTED:<kind>:<length>]``, the length being that of the
text it replaced; neither the value nor a hash of it is kept. The
placeholders are the audit record (:func:`kinds` counts them), and their
lengths let any device recognise a further-redacted version of a memory it
holds (:func:`supersedes`).

Deterministic rules always run. They match only known credential formats,
literal values assigned to credential-named keys and Romanian personal
numbers (ADR 0635), so ordinary code, hashes, UUIDs and encoded data stay
intact. Several token formats follow
gitleaks' rule definitions (MIT, licenses/gitleaks/LICENSE).

``redact.privacy_filter`` adds OpenAI Privacy Filter's ``secret`` and
``account_number`` spans (:mod:`imprint.privacy_filter`). When it is on and
cannot run, the write fails: storing text less redacted than configured is
not an option, and the caller still holds its source to retry.

Placeholders are part of stored content and so of memory IDs; renaming a
kind changes the IDs of memories redacted under it.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_PLACEHOLDER = re.compile(r"\[REDACTED:([a-z0-9-]+):([0-9]+)\]")


def placeholder(kind: str, length: int) -> str:
    return f"[REDACTED:{kind}:{length}]"


# ── Known credential formats ────────────────────────────────────
# A token never ends inside a longer run of its own alphabet: letters and
# digits (_END_ALNUM), or those with '_' and '-' (_END).
_END = r"(?![A-Za-z0-9_-])"
_END_ALNUM = r"(?![A-Za-z0-9])"
_PEM_LABEL = r"(?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?"
# Key bodies wrap with newlines, or with escaped newlines inside JSON and
# .env strings. Runs are possessive and separated by gaps, so matching stays
# linear.
_GAP = r"(?:\\[rn]|\s)++"
_RUN = r"[A-Za-z0-9+/=]"
_BODY = rf"(?:{_RUN}{{16,}}+|(?:Proc-Type|DEK-Info|Comment):[^\n]*+)"
# A whole block; a block cut off by a chunk boundary, up to the end of the
# text or through its base64 lines.
_PRIVATE_KEY = re.compile(rf"-----BEGIN {_PEM_LABEL}-----(?:[\s\S]*?-----END {_PEM_LABEL}-----"
                          rf"|(?:{_GAP}{_RUN}++)*+(?:\\[rn]|\s)*+\Z|(?:{_GAP}{_BODY})*+)")
# The rest of a block that began in the previous chunk: the base64 lines
# before its END line, read backwards from it, back to the start of the text
# for a first line the chunk boundary cut.
_KEY_END = re.compile(rf"-----END {_PEM_LABEL}-----")
_KEY_TAIL_REVERSED = re.compile(rf"(?:(?:n\\|r\\|\s)++{_RUN}{{16,}}+)*+(?:(?:n\\|r\\|\s)++{_RUN}++\Z)?")


def _private_key_spans(text: str):
    for match in _PRIVATE_KEY.finditer(text):
        yield match.start(), match.end(), "private-key"
    for end in _KEY_END.finditer(text):
        tail = _KEY_TAIL_REVERSED.match(text[end.start() - 1::-1] if end.start() else "")
        if tail.end():
            yield end.start() - tail.end(), end.end(), "private-key"


# Each format begins with a prefix of its own, so a token is found wherever
# it starts, also glued to the word before or after it: ``backup-ghp_…``,
# ``notes_sk-proj-…``, ``keyAKIA…``. Where the prefix also occurs inside
# ordinary words ("sk-" in "task-", "ghs_" in "laughs_", "xapp-" in
# "inboxapp-", "npm_" in "run_npm_"), the third field is True: check the
# "body" group for an ordinary identifier when the prefix is part of a word.
TOKEN_RULES: tuple[tuple[str, str, bool], ...] = (
    ("aws-access-key", rf"(?:A3T[A-Z0-9]|AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{{16}}{_END_ALNUM}", False),
    ("github-token", rf"gh[pour]_[A-Za-z0-9]{{36,251}}{_END_ALNUM}", False),
    ("github-token", rf"ghs_(?P<body>[A-Za-z0-9]{{36,251}}){_END_ALNUM}", True),
    ("github-token", r"github_pat_[A-Za-z0-9_]{82}(?![A-Za-z0-9_])", False),
    ("gitlab-token", rf"gl(?:pat|dt|ptt|rt|cbt|imt|soat|oas)-[A-Za-z0-9_-]{{20,}}(?:\.[A-Za-z0-9_-]+)*{_END}", False),
    ("anthropic-key", rf"sk-ant-[a-z]{{2,8}}\d{{2}}-(?P<body>[A-Za-z0-9_-]{{40,}}){_END}", True),
    ("openai-key", rf"sk-(?:proj|svcacct|admin)-(?P<body>[A-Za-z0-9_-]{{20,}}){_END}", True),
    ("openai-key", rf"sk-[A-Za-z0-9]{{20}}T3BlbkFJ[A-Za-z0-9]{{20}}{_END_ALNUM}", False),
    ("huggingface-token", rf"(?:hf_|api_org_)(?P<body>[A-Za-z0-9]{{34}}){_END_ALNUM}", True),
    ("slack-token", r"(?:xoxe\.)?(?:xox[abposer]|xapp)-(?P<body>\d[A-Za-z0-9-]{8,})(?![A-Za-z0-9-])", True),
    ("slack-webhook", r"https://hooks\.slack\.com/(?:services|workflows|triggers)/[A-Za-z0-9+/]{20,}", False),
    ("stripe-key", rf"(?:sk|rk)_(?:test|live|prod)_(?P<body>[A-Za-z0-9]{{10,99}}){_END_ALNUM}", True),
    ("stripe-key", rf"whsec_[A-Za-z0-9]{{24,}}{_END_ALNUM}", False),
    ("google-api-key", rf"AIza[A-Za-z0-9_-]{{35}}{_END}", False),
    ("google-oauth-secret", rf"GOCSPX-[A-Za-z0-9_-]{{28}}{_END}", False),
    ("npm-token", rf"npm_(?P<body>[A-Za-z0-9]{{36}}){_END_ALNUM}", True),
    ("pypi-token", rf"pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{{50,}}{_END}", False),
    ("sendgrid-key", rf"SG\.[A-Za-z0-9_-]{{22}}\.[A-Za-z0-9_-]{{43}}{_END}", False),
)
# A JWT, also glued to the word before it, is the rest of a run of its
# alphabet from the run's first "eyJ", followed by ".eyJ…" and ".…". A match
# starts only where the run starts and takes it whole, so each run is read
# once: starting at every "eyJ" inside a long run would read it again from
# each, quadratic in its length.
_JWT = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{11,}+"
                  r"(?=(?P<rest>\.eyJ[A-Za-z0-9_-]{8,}+\.[A-Za-z0-9_-]{8,}+))")
# Split camelCase names at word boundaries, including HTTP in getHTTPResponse.
# The body groups contain only these parts and the separators '-' and '_'.
_NAME_PART = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]++|[A-Z]++|[0-9]++")


def _inside_name(text: str, match: re.Match[str]) -> bool:
    """Keep identifier lookalikes without requiring a token to have digits."""
    start = match.start()
    if not start or not (text[start - 1].isalpha() or text[start - 1] == "_"):
        return False
    body = match.group("body")
    # Allow one short version number, one acronym and a single initial.
    # Repeated changes between those shapes suggest a key, even when some
    # pieces read like ordinary words. Err on the side of hiding it.
    number = acronym = initial = False
    words = short = 0
    for part in _NAME_PART.finditer(body):
        value = part.group()
        if value.isdigit():
            if number or len(value) > 4:
                return False
            number = True
        elif len(value) == 1:
            if initial:
                return False
            initial = True
        elif value.isupper():
            if acronym or len(value) > 6:
                return False
            acronym = True
        elif len(value) >= 20:
            return False
        elif len(value) == 2:
            short += 1
            if short > 2:
                return False
        else:
            words += len(value)
    return words * 2 > len(body)


# ── Credentials by position ─────────────────────────────────────
# The redacted span is the group named "s"; candidates pass a shape check.
_URL_PASSWORD = re.compile(
    r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s:/?#@'\"<>]{0,128}:(?P<s>[^\s/?#@'\"<>]{1,256})@")
_BEARER = re.compile(r"(?i:\bbearer[ \t]+)(?P<s>[A-Za-z0-9._~+/-]{20,}=*)")
_BASIC = re.compile(r"(?i:\bauthorization[\"']?[ \t]*[:=][ \t]*[\"']?basic[ \t]+)(?P<s>[A-Za-z0-9+/]{8,}={0,2})")
# A credential-named key (the keyword ends the name) and the literal assigned
# to it. Quoted literals may hold any non-space characters; unquoted ones end
# at the first quote, comma, semicolon or space.
_PASSWORD_WORDS = r"password|passwd|passphrase|pwd"
_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_.-])(?P<key>(?i:[A-Za-z0-9_.-]*?(?:" + _PASSWORD_WORDS +
    r"|secret|token|api[_-]?key|apikey|access[_-]?key|secret[_-]?key|private[_-]?key|signing[_-]?key"
    r"|encryption[_-]?key|master[_-]?key|account[_-]?key|sharedaccesskey|client[_-]?secret|credentials?)))"
    r"[\"']?[ \t]*(?:=>|:=|=|:)[ \t]*"
    r"(?:(?P<q>[\"'`])(?P<qs>[^\s\"'`]{1,512})(?P=q)|(?P<s>[^\s\"'`,;]{1,512}))")
_PASSWORD_KEY = re.compile(_PASSWORD_WORDS, re.I)
_PLACEHOLDER_VALUE = re.compile(
    r"^(?:[$%{<*]|\[REDACTED:)|\$\{|\{\{|^(?:x+|\*+|\.+|-+|_+|#+|0+|password|passwd|pass|pwd|secret|token)$|://"
    r"|^(?:[~.]{0,2}/|[A-Za-z]:[\\/])", re.I)
_EXPRESSION = re.compile(r"[()\[\]{}<>]|^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")


def _entropy(value: str) -> float:
    counts = Counter(value)
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())


def _password_like(value: str) -> bool:
    """A literal assigned to a password key: not a single plain word."""
    return len(value) >= 6 and (len(value) >= 12 or not value.isalpha())


def _token_like(value: str) -> bool:
    """A literal assigned to a token/key/secret name: long, mixed and random."""
    return (len(value) >= 12 and any(c.isdigit() for c in value) and any(c.isalpha() for c in value)
            and _entropy(value) >= 3.0)


def _assignment_spans(text: str):
    for match in _ASSIGNMENT.finditer(text):
        quoted = match.group("qs") is not None
        value = match.group("qs") if quoted else match.group("s")
        if _PLACEHOLDER_VALUE.search(value) or (not quoted and _EXPRESSION.search(value)):
            continue
        password = bool(_PASSWORD_KEY.search(match.group("key")))
        if password and _password_like(value) or not password and _token_like(value):
            group = "qs" if quoted else "s"
            yield match.start(group), match.end(group), "password" if password else "secret"


def _positional_spans(text: str):
    for pattern, kind, check in ((_URL_PASSWORD, "password", None), (_BEARER, "bearer-token", _token_like),
                                 (_BASIC, "basic-auth", None)):
        for match in pattern.finditer(text):
            value = match.group("s")
            if not _PLACEHOLDER_VALUE.search(value) and (check is None or check(value)):
                yield match.start("s"), match.end("s"), kind
    yield from _assignment_spans(text)


_TOKENS = tuple((kind, re.compile(pattern), checked) for kind, pattern, checked in TOKEN_RULES)


def _token_spans(text: str):
    for kind, pattern, checked in _TOKENS:
        for m in pattern.finditer(text):
            if not checked or not _inside_name(text, m):
                yield m.start(), m.end(), kind
    for m in _JWT.finditer(text):
        start = text.find("eyJ", m.start(), m.end() - 8)
        if start >= 0:
            yield start, m.end("rest"), "jwt"


# ── Romanian personal numbers (CNP, ADR 0635) ───────────────────
# 13 digits: sex and century, birth date as YYMMDD, county, serial number and
# a check digit. Alone, a number needs a real month and day and the right
# check digit, and is no part of a word, a longer number or a decimal; the n
# of an escaped newline in a JSON string is no word. After "CNP", any 13
# digits go, also mistyped or spaced.
_CNP = re.compile(r"(?:(?<![A-Za-z0-9])|(?<=(?i:cnp))|(?<=\\[nrt]))(?<![0-9][.,])"
                  r"[1-9][0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{6}(?![A-Za-z0-9]|[.,][0-9])")
_NAMED_CNP = re.compile(r"(?i:cnp)[^A-Za-z0-9]{0,8}(?P<s>[0-9](?:[ .-]?[0-9]){12})(?![A-Za-z0-9])")
_CNP_WEIGHTS = (2, 7, 9, 1, 4, 6, 3, 5, 8, 2, 7, 9)
# For about 13 days in every 116, a time in milliseconds reads like the birth date in a personal number, and one in
# eleven of those has the right check digit. What it is called tells it apart. Left out for what they mean next to a
# person: "date" (Romanian for data), "MS" (Mureș county) and words that only end in "time" ("victime").
_TIME_NAME = re.compile(
    r"""(?:(?i:timestamps?|epoch|millis?|milliseconds)[\\"'`\s\])]*(?:=>|[-\s:=(>])
         |(?:(?<![A-Za-z0-9])(?:(?i:[acm]?time|created|updated|modified|expires|start|end|when)|ts|t)
            |_(?i:at|time|ms|ts)|[a-z0-9](?:At|Time|Ms|Ts)|(?<![A-Za-z0-9])Date(?=\())[\\"'`\s\])]*(?:=>|[:=(>])
         |(?<![A-Za-z0-9])ts\s)[\\"'`\s\[(]*$""", re.VERBOSE)
_TIME_UNIT = re.compile(r"\s*(?:ms\b|milli|//?\s*1000\b)")


def _cnp_check(digits: str) -> str:
    """The check digit of a personal number's first 12 digits."""
    rest = sum(int(digit) * weight for digit, weight in zip(digits, _CNP_WEIGHTS)) % 11
    return str(1 if rest == 10 else rest)


def _is_time(text: str, start: int, end: int) -> bool:
    """Whether the number at ``start`` is named or measured as a time."""
    return bool(_TIME_NAME.search(text[max(0, start - 64):start]) or _TIME_UNIT.match(text, end))


def _personal_number_spans(text: str):
    for match in _CNP.finditer(text):
        if match.group()[12] == _cnp_check(match.group()[:12]) and not _is_time(text, *match.span()):
            yield match.start(), match.end(), "cnp"
    for match in _NAMED_CNP.finditer(text):
        yield match.start("s"), match.end("s"), "cnp"


def rule_spans(text: str) -> list[tuple[int, int, str]]:
    """``(start, end, kind)`` of everything the rules find."""
    spans = list(_private_key_spans(text))
    spans.extend(_token_spans(text))
    spans.extend(_positional_spans(text))
    spans.extend(_personal_number_spans(text))
    return spans


# ── Applying spans ──────────────────────────────────────────────
def _outside_placeholders(text: str, spans):
    """Spans minus the placeholders already in ``text``, so redacting
    redacted text changes nothing. Pieces without a letter or digit go."""
    taken = [m.span() for m in _PLACEHOLDER.finditer(text)]
    for start, end, kind in spans:
        pieces = [(start, end)]
        for left, right in taken:
            pieces = [part for a, b in pieces
                      for part in ((a, min(b, left)), (max(a, right), b)) if part[0] < part[1]]
        for a, b in pieces:
            piece = text[a:b]
            stripped = piece.strip()
            if any(c.isalnum() for c in stripped):
                offset = a + piece.index(stripped)
                yield offset, offset + len(stripped), kind


def apply(text: str, spans) -> str:
    """``text`` with ``spans`` replaced by placeholders. Overlapping spans
    merge under the kind of the earliest (rule order breaks ties)."""
    merged: list[list] = []
    for start, end, kind in sorted(_outside_placeholders(text, spans), key=lambda s: (s[0], -s[1])):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, kind])
    for start, end, kind in reversed(merged):
        text = text[:start] + placeholder(kind, end - start) + text[end:]
    return text


def shorten(text: str, chars: int) -> str:
    """The first ``chars`` characters of redacted ``text``, or fewer where
    that would cut a placeholder in two."""
    if len(text) <= chars:
        return text
    cut = next((m.start() for m in _PLACEHOLDER.finditer(text) if m.start() < chars < m.end()), chars)
    return text[:cut]


def clean_name(text: str, unsafe: str) -> str:
    """Redacted ``text`` without control characters and those in ``unsafe``,
    its placeholders kept whole."""
    def plain(part: str) -> str:
        return ''.join(c for c in part if c.isprintable() and c not in unsafe)
    out, at = [], 0
    for mark in _PLACEHOLDER.finditer(text):
        out += [plain(text[at:mark.start()]), mark.group()]
        at = mark.end()
    return ''.join(out) + plain(text[at:])


def redact_all(texts: list[str], filtered: list[bool] | None = None) -> list[str]:
    """``texts`` with their secrets replaced (ADR 0060). ``filtered`` marks
    the texts this device's Privacy Filter has already gone over (a paired
    device did, ADR 0122): the rules still run on them, the model does not."""
    out = [apply(text, rule_spans(text)) if text else text for text in texts]
    from .config_schema import resolve
    if not resolve("redact.privacy_filter")[0]:
        return out
    from . import privacy_filter
    skip = filtered or [False] * len(out)
    try:
        return [apply(text, privacy_filter.spans(text)) if text.strip() and not done else text
                for text, done in zip(out, skip)]
    except Exception as error:
        raise RuntimeError(
            f"Privacy Filter is on (redact.privacy_filter) but could not run: {error}. Nothing was stored. "
            "Fix the model download, or turn it off: istaryo config set redact.privacy_filter false") from error


def redact(text: str) -> str:
    return redact_all([text])[0]


def kinds(text: str) -> Counter:
    """How many placeholders of each kind ``text`` holds."""
    return Counter(kind for kind, _ in _PLACEHOLDER.findall(text))


def redacted(text: str) -> bool:
    return bool(_PLACEHOLDER.search(text))


def supersedes(newer: str, older: str) -> bool:
    """Whether ``newer`` is ``older`` redacted further: equal outside
    ``newer``'s placeholders, where ``older`` holds either that same
    placeholder or text of exactly the length the placeholder records, the
    latter at least once. Transitive, and never true both ways."""
    if newer == older:
        return False
    marks = list(_PLACEHOLDER.finditer(newer))
    literals = [newer[a:b] for a, b in zip([0] + [m.end() for m in marks], [m.start() for m in marks] + [len(newer)])]
    if not older.startswith(literals[0]):
        return False
    states = {(len(literals[0]), False)}  # (position in older, replaced text seen)
    for mark, literal in zip(marks, literals[1:]):
        following = set()
        for position, replaced in states:
            kept, raw = position + len(mark.group()), position + int(mark.group(2))
            if older.startswith(mark.group(), position) and older.startswith(literal, kept):
                following.add((kept + len(literal), replaced))
            if older.startswith(literal, raw):
                following.add((raw + len(literal), True))
        states = following
    return (len(older), True) in states
