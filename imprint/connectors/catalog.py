"""The services a connector can be for."""
from __future__ import annotations

from dataclasses import dataclass

from .oauth import Authority

_SCOPE = "https://www.googleapis.com/auth/"


@dataclass(frozen=True)
class Service:
    title: str
    reads: str  # what agents can read through it, for the person
    url: str = ""  # a known service's own address; a server's is the person's
    scopes: tuple[str, ...] = ()


SERVICES = {
    # The ``v1self`` addresses leave out sending, replying, forwarding and
    # deleting events. A sign-in for reading alone could not use them anyway.
    "gmail": Service("Gmail", "Search and read your mail, drafts, labels and filters",
                     "https://gmailmcp.googleapis.com/mcp/v1self", (_SCOPE + "gmail.readonly",)),
    "google-calendar": Service("Google Calendar", "Read your calendars and events, and find free times",
                               "https://calendarmcp.googleapis.com/mcp/v1self", (_SCOPE + "calendar.readonly",)),
    "server": Service("MCP server", "What the server marks as reading"),
}

# Google registers no clients by itself, so the person makes one in their own
# Google Cloud project (docs/connectors.md). Its endpoints are fixed here
# rather than discovered: the servers' metadata names scopes Istaryo must not ask for.
GOOGLE = Authority(
    issuer="https://accounts.google.com",
    authorization_endpoint="https://accounts.google.com/o/oauth2/v2/auth",
    token_endpoint="https://oauth2.googleapis.com/token",
    revocation_endpoint="https://oauth2.googleapis.com/revoke",
)
# Without both, Google gives no refresh token the second time.
GOOGLE_ASKS = {"access_type": "offline", "prompt": "consent"}


def is_google(kind: str) -> bool:
    return kind in ("gmail", "google-calendar")
