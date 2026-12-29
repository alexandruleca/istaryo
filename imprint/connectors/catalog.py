"""The services a connector can be for."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .oauth import Authority

_SCOPE = "https://www.googleapis.com/auth/"


@dataclass(frozen=True)
class Service:
    title: str
    reads: str  # what agents can read through it, for the person
    url: str = ""  # a known service's own address; a server's is the person's
    scopes: tuple[str, ...] = ()
    changes: str = ""  # what agents can ask to change with the person's switch on (ADR 0697)
    adds: tuple[str, ...] = ()  # what a sign-in asks for besides, with that switch on
    # The tools known to only read. A sign-in that allows more no longer makes
    # a wrong mark harmless, so with one the server's own marks do not suffice.
    reading: frozenset[str] = frozenset()
    withheld: frozenset[str] = frozenset()  # tools that need a permission Istaryo does not ask for
    notes: Mapping[str, str] = field(default_factory=dict)  # what the person should know before approving a tool


_INVITES = ("Google Calendar emails the guests about it, unless notificationLevel says otherwise. "
            "Guests outside your organization get an invitation in your name")

SERVICES = {
    # The ``v1self`` addresses leave out sending, replying, forwarding and
    # deleting events: at the others Google asks the person itself, through the
    # client, which would make two approvals of one (ADR 0697).
    "gmail": Service(
        "Gmail", "Search and read your mail, drafts, labels and filters",
        "https://gmailmcp.googleapis.com/mcp/v1self", (_SCOPE + "gmail.readonly",),
        changes="Write drafts, change labels, and move mail to spam or the trash. No mail is sent: you send a draft yourself, in Gmail",
        adds=(_SCOPE + "gmail.modify",),
        reading=frozenset({"get_draft", "get_message", "get_thread", "list_drafts", "list_filters", "list_labels", "search_threads"}),
        withheld=frozenset({"create_filter"}),
        notes={"create_draft": "Only a draft is written. No mail is sent until you send it in Gmail",
               "update_draft": "This replaces what the draft says now. No mail is sent until you send it in Gmail",
               **dict.fromkeys(("trash_message", "trash_thread"), "Gmail deletes what is in the trash for good after 30 days")}),
    "google-calendar": Service(
        "Google Calendar", "Read your calendars and events, and find free times",
        "https://calendarmcp.googleapis.com/mcp/v1self", (_SCOPE + "calendar.readonly",),
        changes="Create and change events, and answer invitations. Google may email the guests",
        adds=(_SCOPE + "calendar.events",),
        reading=frozenset({"get_event", "list_calendars", "list_events", "search_events", "suggest_time"}),
        notes={"create_event": _INVITES, "update_event": _INVITES,
               "respond_to_event": "The organizer sees your answer, and Google may email it to them"}),
    "server": Service("MCP server", "What the server marks as reading", changes="What the server does not mark as reading"),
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
# Asked for with a sign-in that may change things: an approval names the account.
GOOGLE_ACCOUNT = ("openid", "email")


def is_google(kind: str) -> bool:
    return kind in ("gmail", "google-calendar")
