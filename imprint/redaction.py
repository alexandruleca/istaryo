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
literal values given to a credential-named key, option or header, password
hashes, payment card and bank account numbers with the right check digits
(ADR 0679) and Romanian personal numbers (ADR 0635), so ordinary code, hashes, UUIDs and encoded
data stay intact. Several token formats follow gitleaks' rule definitions
(MIT, licenses/gitleaks/LICENSE).

``redact.privacy_filter`` adds OpenAI Privacy Filter's ``secret`` and
``account_number`` spans (:mod:`imprint.privacy_filter`). When it is on and
cannot run, the write fails: storing text less redacted than configured is
not an option, and the caller still holds its source to retry.

Placeholders are part of stored content and so of memory IDs; renaming a
kind changes the IDs of memories redacted under it.
"""

from __future__ import annotations

import base64
import binascii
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
    ("atlassian-token", rf"AT[A-Z]TT3[A-Za-z0-9_-]{{24,}}(?:=[A-F0-9]{{8}})?{_END}", False),
    ("grafana-token", rf"glsa_[A-Za-z0-9]{{32}}_[A-Fa-f0-9]{{8}}{_END_ALNUM}", False),
    ("vault-token", rf"(?<![A-Za-z0-9])hv[sbr]\.[A-Za-z0-9_-]{{24,}}{_END}", False),
    ("vault-token", rf"(?<![A-Za-z0-9_.-])s\.(?=[A-Za-z]*[0-9])(?=[a-z0-9]*[A-Z])[A-Za-z0-9]{{24}}{_END}(?!\()", False),
    ("newrelic-key", rf"NRAK-[A-Z0-9]{{27}}{_END_ALNUM}", False),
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
# "pass" counts at the end of a longer name (DB_PASS, dbPass) or as a quoted
# one, but not in "bypass", in "askPass", which names a program, or alone, as
# test output prints it.
_PASSWORD_WORDS = (r"password|passwd|passphrase|pwd|parola|(?<=[A-Za-z0-9][_-])pass|(?<=[\"'])pass(?=\\*[\"'])"
                   r"|(?<=[a-z0-9])(?<!ask)(?-i:Pass)")
_KEY_WORDS = (_PASSWORD_WORDS + r"|secret|token|api[_-]?key|apikey|access[_-]?key|secret[_-]?key|private[_-]?key"
              r"|signing[_-]?key|encryption[_-]?key|master[_-]?key|account[_-]?key|sharedaccesskey|client[_-]?secret"
              r"|licen[cs]e[_-]?key|app(?:lication)?[_-]?key|auth[_-]?key|cli_auth|credentials?")
_KEY = r"(?P<key>(?i:[A-Za-z0-9_.-]*?(?:" + _KEY_WORDS + r")))"
# Colours a terminal put between the name and the value.
_COLOUR = r"(?:\x1b\[[0-9;]{0,32}m){0,4}+"
# The lookahead only makes it fast: most words have no "=" or ":" after them.
_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_.-])(?=[A-Za-z0-9_.-]++" + _COLOUR + r"(?:\\*[\"'])?" + _COLOUR + r"[ \t]*[:=])" + _KEY + _COLOUR + r"(?:\\*[\"'])?" + _COLOUR + r"[ \t]*(?:=>|:=|=|:)" + _COLOUR + r"[ \t]*" + _COLOUR +
    r"(?:(?P<q>[\"'`])(?P<qs>[^\s\"'`]{1,8192})(?P=q)"
    r"|(?P<e>\\+)(?P<eq>[\"'])(?P<es>[^\s\"'`\\]{1,8192})(?P=e)(?P=eq)"  # JSON inside a JSON string
    r"|(?P<s>[^\s\"'`,;\x1b\\][^\s\"'`,;\x1b]{0,8191}))")
# The same names where the value stands elsewhere than after "=" or ":". Each
# pattern comes with a text without which it cannot match, looked for first.
_NAMED = tuple((hint, re.compile(pattern)) for hint, pattern in (
    ("</", r"<(?:[A-Za-z0-9_-]+:)?" + _KEY + r"(?:[ \t][^<>]{0,200})?>[ \t]*(?P<s>[^\s<>]{1,512})[ \t]*</"),  # <password>…</password>
    ("value", r"(?i:\b(?:name|key))[ \t]*=[ \t]*[\"']" + _KEY + r"[\"'][ \t]+(?i:value)[ \t]*=[ \t]*[\"'](?P<s>[^\s\"'<>]{1,512})[\"']"),
    ("value:", r"\bname:[ \t]*[\"']?" + _KEY + r"[\"']?[ \t]*\r?\n[ \t]*value:[ \t]*[\"']?(?P<s>[^\s\"']{1,512})"),  # a container's env
    ("define", r"(?i:\bdefine)[ \t]*\([ \t]*[\"']" + _KEY + r"[\"'][ \t]*,[ \t]*[\"'](?P<s>[^\s\"']{1,512})[\"']"),  # PHP
    ("--", r"(?<![A-Za-z0-9_-])--" + _KEY + r"[ \t]+[\"']?(?P<s>[^\s\"'`\\-][^\s\"'`]{0,511})"),  # --password …
))
_PASSWORD_KEY = re.compile(_PASSWORD_WORDS + "|^pass$", re.I)
_CODE_PASS = re.compile(r"[a-z0-9]Pass$")
# Command lines, SQL and connection strings that hold a password by position.
# Between the program and its option: the rest of the same command.
_ARGS = r"(?:[^\n|;&]{0,300}?[ \t])?"
_COMMAND_PASSWORDS = tuple((hint, re.compile(pattern)) for hint, pattern in (
    ("curl", r"\bcurl[ \t]" + _ARGS + r"(?:-[uU]|--user|--proxy-user)[ \t=]*[\"']?[^\s:\"'/]{1,128}:(?P<s>[^\s\"']{4,256})"),
    ("--user", r"(?<![A-Za-z0-9_-])--user[ \t=][\"']?[^\s:\"'/]{1,128}:(?P<s>[A-Za-z0-9]{24,256})(?![A-Za-z0-9])"),
    ("-p", r"\b(?:mysql|mariadb)[a-z-]*[ \t]" + _ARGS + r"-p[\"']?(?P<s>[^\s\"']{4,256})"),
    ("sshpass", r"\bsshpass[ \t]+-p[ \t]*[\"']?(?P<s>[^\s\"']{4,256})"),
    ("redis-cli", r"\bredis-cli[ \t]" + _ARGS + r"-a[ \t]+[\"']?(?P<s>[^\s\"']{4,256})"),
    ("htpasswd", r"\bhtpasswd[ \t]+-[A-Za-z]*b[A-Za-z]*[ \t]+(?:[^\s\"']+[ \t]+){1,2}[\"']?(?P<s>[^\s\"']{4,256})[\"']?[ \t]*(?=$|[\n|;&])"),
    ("pass:", r"\bopenssl[ \t][^\n|;&]{0,300}?[ \t\"']pass:(?P<s>[^\s\"']{4,256})"),
    ("'", r"(?i:\b(?:password|identified(?:[ \t]+with[ \t]+[\w\"'`]+)?[ \t]+by))[ \t]+'(?P<s>[^\s']{4,256})'"),
    ("jdbc:oracle", r"\bjdbc:oracle:thin:[^\s/@:]{1,128}/(?P<s>[^\s/@\"']{4,256})@"),
))
# "the password for root is …": a sentence, so only right after "is", "=" or ":", and only what no word looks like.
_SPOKEN = re.compile(r"(?i:\b(?:password|passphrase|parola)\b(?:[ \t]+[^\s:.,;]{1,32}){0,4}?[ \t]*(?:[ \t](?:is|este|e|=)|:))[ \t]+"
                     r"[\"'`]?(?P<s>[^\s\"'`]{8,128})")
# What a sentence about passwords names with capitals and digits: "password hashing: Argon2id".
_NAMED_METHOD = re.compile(r"(?i:argon2|bcrypt|scrypt|pbkdf2|sha-?[0-9]|hmac|oauth|openid|webauthn|fido|totp|nist|iso|rfc)")
_AUTHORIZATION = re.compile(r"(?i:\bauthorization[\"']?[ \t]*[:=][ \t]*[\"']?(?!basic\b|bearer\b)[a-z]{3,20}[ \t]+)"
                            r"(?P<s>[A-Za-z0-9._~+/-]{20,}=*)")
_COOKIES = re.compile(r"(?i:\b(?:set-)?cookie[\"']?[ \t]*[:=][ \t]*)(?P<pairs>[^\r\n]{1,8192})")
_COOKIE = re.compile(r"(?:^|;)[ \t\"']*[^\s=;,\"']{1,128}=(?P<s>[^\s;,\"'\\]{16,4096})")
_SIGNATURE = re.compile(r"[?&](?:sig|[Xx]-[Aa]mz-[Ss]ignature)=(?P<s>[A-Za-z0-9%+/_-]{40,}=*)")
_REGISTRY_AUTH = re.compile(r"\\?[\"']auth\\?[\"'][ \t]*:[ \t]*\\?[\"'](?P<s>[A-Za-z0-9+/]{8,1024}={0,2})\\?[\"']")
# A PEM private key in base64 once more, as kubeconfig and Kubernetes Secrets hold it.
_ENCODED_KEY = re.compile(r"(?<![A-Za-z0-9+/])LS0tLS1CRUdJTi[A-Za-z0-9+/]{20,}+={0,2}")
_PASSWORD_HASH = re.compile(
    r"\$2[abxy]\$[0-9]{2}\$[./A-Za-z0-9]{53}(?![./A-Za-z0-9])"
    r"|\$argon2(?:id|i|d)\$(?:v=[0-9]+\$)?m=[0-9]+,t=[0-9]+,p=[0-9]+\$[A-Za-z0-9+/]{8,}\$[A-Za-z0-9+/]{16,}"
    r"|\$(?:1|5|6|7|y|apr1)\$(?:rounds=[0-9]+\$)?[./A-Za-z0-9$]{1,64}\$[./A-Za-z0-9]{22,86}(?![./A-Za-z0-9])"
    r"|\$[PH]\$[./A-Za-z0-9]{31}(?![./A-Za-z0-9])"
    r"|\bpbkdf2_sha(?:1|256|512)\$[0-9]+\$[A-Za-z0-9]{4,}\$[A-Za-z0-9+/]{20,}={0,2}")
_PLACEHOLDER_VALUE = re.compile(
    r"^(?:[$%{<*]|\[REDACTED:)|\$\{|\{\{|^(?:x+|\*+|\.+|-+|_+|#+|0+|password|passwd|pass|pwd|secret|token)$|://"
    r"|^(?:[~.]{0,2}/|[A-Za-z]:[\\/]|(?:file|env|fd):)", re.I)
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
        group = next(name for name in ("qs", "es", "s") if match.group(name) is not None)
        quoted, value = group != "s", match.group(group)
        if _PLACEHOLDER_VALUE.search(value) or (not quoted and _EXPRESSION.search(value)):
            continue
        password = bool(_PASSWORD_KEY.search(match.group("key")))
        if (group == "s" and _CODE_PASS.search(match.group("key")) and text[match.start(group) - 2:match.start(group)] == "= "
                and value.isidentifier() and not any(c.isdigit() for c in value)):
            continue  # shadowPass = mainRenderPass
        if password and _password_like(value) or not password and _token_like(value):
            yield match.start(group), match.end(group), "password" if password else "secret"


def _spoken_like(value: str) -> bool:
    """A password in a sentence: letters, digits, and capitals or signs among
    them, unlike a word, a version, a date, a path or an address."""
    core = value.rstrip(".,;:!?)")
    return (len(core) >= 8 and not _NAMED_METHOD.match(core) and any(c.isdigit() for c in core) and any(c.islower() for c in core)
            and (any(c.isupper() for c in core) or any(c in "!#$%^&*+=?@~" for c in core))
            and not re.search(r"[\\/()\[\]{}<>]|^[A-Za-z]+[-_.]|^[A-Za-z]*[0-9]+[A-Za-z]*$(?<=[a-z]{6})", core))


def _is_registry_auth(value: str) -> bool:
    """``user:password`` in base64, as Docker's settings keep it."""
    try:
        user, mark, password = base64.b64decode(value, validate=True).decode("utf-8").partition(":")
    except (binascii.Error, ValueError):
        return False
    return bool(mark and user and password) and (user + password).isprintable()


def _is_encoded_key(value: str) -> bool:
    head = value[:96]
    return b"PRIVATE KEY" in base64.b64decode(head[:len(head) // 4 * 4])


def _placed_spans(text: str):
    """Credentials whose place in a command, a header or a document names them."""
    low = text.lower()
    for hint, pattern in _NAMED:
        for match in pattern.finditer(text) if hint in low else ():
            value, password = match.group("s"), bool(_PASSWORD_KEY.search(match.group("key")))
            if (not _PLACEHOLDER_VALUE.search(value) and not _EXPRESSION.search(value)
                    and (_password_like if password else _token_like)(value)):
                yield match.start("s"), match.end("s"), "password" if password else "secret"
    for hint, pattern in _COMMAND_PASSWORDS:
        for match in pattern.finditer(text) if hint in low else ():
            value = match.group("s")
            if not _PLACEHOLDER_VALUE.search(value) and not _EXPRESSION.search(value) and not value.isalpha():
                yield match.start("s"), match.end("s"), "password"
    for match in _SPOKEN.finditer(text):
        if not _PLACEHOLDER_VALUE.search(match.group("s")) and _spoken_like(match.group("s")):
            yield match.start("s"), match.start("s") + len(match.group("s").rstrip(".,;:!?)")), "password"
    for header in _COOKIES.finditer(text) if "cookie" in low else ():
        for match in _COOKIE.finditer(header.group("pairs")):
            if _token_like(match.group("s")) and not re.search(r"[()\[\]{}<>]", match.group("s")):  # code about cookies
                yield header.start("pairs") + match.start("s"), header.start("pairs") + match.end("s"), "cookie"
    for hint, pattern, kind, check in (("authorization", _AUTHORIZATION, "secret", _token_like),
                                       ("sig", _SIGNATURE, "secret", _token_like),
                                       ("auth", _REGISTRY_AUTH, "basic-auth", _is_registry_auth)):
        for match in pattern.finditer(text) if hint in low else ():
            if check(match.group("s")):
                yield match.start("s"), match.end("s"), kind
    for match in _ENCODED_KEY.finditer(text):
        if _is_encoded_key(match.group()):
            yield match.start(), match.end(), "private-key"
    for match in _PASSWORD_HASH.finditer(text) if "$" in text else ():
        yield match.start(), match.end(), "password-hash"


def _positional_spans(text: str):
    for pattern, kind, check in ((_URL_PASSWORD, "password", None), (_BEARER, "bearer-token", _token_like),
                                 (_BASIC, "basic-auth", None)):
        for match in pattern.finditer(text):
            value = match.group("s")
            if not _PLACEHOLDER_VALUE.search(value) and (check is None or check(value)):
                yield match.start("s"), match.end("s"), kind
    yield from _assignment_spans(text)
    yield from _placed_spans(text)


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


# ── Payment cards and bank accounts (ADR 0679) ──────────────────
# A card number is 13 to 19 digits whose last is a Luhn check digit, together
# or in groups. Alone it needs the length and first digits of Visa, Mastercard
# or American Express; after a name such as "card number", those of any network.
# One in ten other numbers passes the check, so it is never enough by itself.
_CARD_EDGE = r"(?<![A-Za-z0-9_])(?<![0-9][.:/-])"
_CARD_END = r"(?![A-Za-z0-9_]|[.:/-][0-9])"
_CARD = re.compile(_CARD_EDGE + r"(?:(?:4[0-9]{3}|5[1-5][0-9]{2}|2(?:22[1-9]|2[3-9][0-9]|[3-6][0-9]{2}|7[01][0-9]|720))"
                   r"(?P<gap>[ -]?)[0-9]{4}(?P=gap)[0-9]{4}(?P=gap)[0-9]{4}|3[47][0-9]{2}(?P<gap2>[ -]?)[0-9]{6}(?P=gap2)[0-9]{5})"
                   + _CARD_END)
_NAMED_CARD = re.compile(r"(?i:(?<![A-Za-z])(?:pan|(?:credit|debit)?[_ -]?card[_ -]?(?:number|num|no|nr)?|cc[_ -]?(?:number|num|no)|numar[_ -]?card))"
                         r"[^A-Za-z0-9\n]{1,8}(?P<s>[2-6](?:[ -]?[0-9]){12,18})(?![A-Za-z0-9]|[.,][0-9])")
_CARD_CODE = re.compile(r"(?i:(?<![A-Za-z])(?:cvv2?|cvc2?|cav2|card[_ -]?(?:security|verification)[_ -]?(?:code|value)))"
                        r"\\?[\"']?[ \t]*(?:=>|=|:)[ \t]*\\?[\"']?(?P<s>[0-9]{3,4})(?![A-Za-z0-9.])")
_IBAN_LENGTHS = {"AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "EE": 20, "ES": 24, "FI": 18,
                 "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27, "LI": 21, "LT": 20, "LU": 20,
                 "LV": 21, "MC": 27, "MD": 24, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "RO": 24, "RS": 22, "SE": 24,
                 "SI": 19, "SK": 24, "TR": 26, "UA": 29}
_IBAN = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(_IBAN_LENGTHS) + r")[0-9]{2}(?:[A-Z0-9]{11,27}|(?: [A-Z0-9]{4}){2,6}(?: [A-Z0-9]{1,4})?)"
                   r"(?![A-Za-z0-9])")


def _luhn(digits: str) -> bool:
    total = sum(int(digit) for digit in digits[-1::-2]) + sum(sum(divmod(2 * int(digit), 10)) for digit in digits[-2::-2])
    return total % 10 == 0 and len(set(digits)) > 1


def _is_iban(value: str) -> bool:
    return (len(value) == _IBAN_LENGTHS[value[:2]]
            and int("".join(str(int(c, 36)) for c in value[4:] + value[:4])) % 97 == 1)


def _payment_spans(text: str):
    for match in _CARD.finditer(text):
        start, end = match.span()
        # Four groups out of a longer row of groups are no card; next to a whole number, a space is a column's edge.
        spaced = " " in match.group() and (re.match(r"[0-9] ", text[max(0, start - 2):start]) or re.match(r" [0-9]", text[end:end + 2]))
        if not spaced and _luhn(re.sub("[ -]", "", match.group())) and not _is_time(text, start, end):
            yield start, end, "card-number"
    for match in _NAMED_CARD.finditer(text):
        if _luhn(re.sub("[ -]", "", match.group("s"))):
            yield match.start("s"), match.end("s"), "card-number"
    for match in _CARD_CODE.finditer(text):
        yield match.start("s"), match.end("s"), "card-code"
    for match in _IBAN.finditer(text):
        if _is_iban(match.group().replace(" ", "")):
            yield match.start(), match.end(), "iban"


def rule_spans(text: str) -> list[tuple[int, int, str]]:
    """``(start, end, kind)`` of everything the rules find."""
    spans = list(_private_key_spans(text))
    spans.extend(_token_spans(text))
    spans.extend(_positional_spans(text))
    spans.extend(_personal_number_spans(text))
    spans.extend(_payment_spans(text))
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
