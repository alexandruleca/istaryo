---
title: ADR 0552 — OpenCode 2's conversations take messages before any has called Istaryo
description: OpenCode 2 names each call's conversation to its server, so every Live card of an OpenCode 2 server goes by the conversation it shows from the start and takes the person's messages, while OpenCode 1, which is not known to name it, keeps the served-by warning until the server is told.
---

- Status: Accepted
- Date: 2026-12-21
- Amends: [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) — its "A card goes by the conversation it shows": before the first call in a folder, only OpenCode 1's cards turn Message off
- Related: [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) (OpenCode 2 names each call's conversation in `_meta`), [ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md) (the same for a Cursor host's conversations), [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md) (the person's messages), Task T-27thr

## Context

OpenCode runs one Istaryo server for every conversation in a folder.
[ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) gives each conversation under way a Live card, and lets a card go by its own conversation once the server's record names one that called.
Before the first call in a folder, every card of a server with more than one open conversation was served-by, so the dashboard and the remote viewer turned Message off on all of them.
The person asked for this to work after [ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md) did the same for a Cursor host.

What decides whether a message can wait for one conversation is whether its server will learn that conversation by itself:

- OpenCode 2 names the conversation in each call's `_meta`, under `ai.opencode/sessionID` ([ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md), tried 2026-12-16), and `client_session.begin` takes it for the call.
  No hook is involved, so no hook stamp needs to be checked.
- OpenCode 1 was only tried against fixtures, and nothing says it names the conversation.
- The server records the client's handshake version (`client_version`): `opencode` `2.5.1` on this Mac.

## Decision

1. **An OpenCode 2 server's cards go by their conversations from the start.** Live counts a server as told when its client is OpenCode with a major version of 2 or more, its record names no conversation yet, and it is not a Dispatched run (`live_stores._names_calls`).
   Each card, the server's own included, then goes by `conversation:<id>` with that conversation's Board name and Task, and none is served-by.
2. **A message waits for its conversation's first call.** It is kept under that Board session, as for a told server.
   The server learns the conversation from that call's `_meta`, and tells it then: through OpenCode's plugin after the call where the plugin runs, else in the reply.
3. **OpenCode 1 keeps the warning.** Its server's cards stay served-by until a call names a conversation, as before.

## Rejected alternatives

- **Check a hook stamp before taking a message, as for a Cursor host.** A Cursor host's server hears of a conversation only through the hook; OpenCode 2 names it in every call, so a missing plugin would refuse messages that its reply still tells.
- **Treat every OpenCode version alike.** OpenCode 1 is not known to name the conversation, and a message for a conversation its server never learns would wait for ever without saying why.

## Consequences

- With OpenCode 2, Message works on every card from the moment it shows.
- A message to a conversation that never calls Istaryo waits, as it already did for a told server.
- The server's own card no longer goes by the server's process before the first call; nothing can be held by that process then, since each OpenCode 2 call names its conversation.

## Invalidation conditions

- If an OpenCode 2 release stops naming the conversation in `_meta`, then its messages would wait for ever: tie the rule to the versions that name it.
- If OpenCode 1 is shown to name it, then it can take the same rule.

## Validation

- `tests.test_live_stores`: `test_opencode_2_gives_each_conversation_its_own_messages_before_any_has_called` failed before the change (the card went by the server's process and was served-by) and passes after it; `test_two_conversations_at_once_have_a_card_each` keeps OpenCode 1's warning.
- `tests.test_live_stores`, `tests.test_agents_live` and `tests.test_agent_messages`: 113 tests pass on macOS (Apple Silicon).
- Not tried with a running OpenCode 2 on this Mac.
