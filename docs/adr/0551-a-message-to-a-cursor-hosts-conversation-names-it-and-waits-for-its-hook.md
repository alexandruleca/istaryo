---
title: ADR 0551 — A message to a Cursor host's conversation names it and waits for its hook
description: Every card Live shows for a Cursor host goes by its own conversation's Board session once the host's hooks name conversations, a message from such a card is kept for that conversation and told by the host's server after the hook names it, a conversation whose hooks never ran refuses messages with the reason, and only an unnamed host's own card keeps the served-by warning.
---

- Status: Amended
- Date: 2026-12-21
- Amends: [ADR 0549](0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md) — its "Which card shows what" (the host's own card goes by the conversation it shows once hooks name conversations) and its "Messages" (a message names the card's conversation)
- Amended by: [ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md) — delivery waits for the conversation and the owning workspace
- Related: [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md) (the person's messages), [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) (the hook that names a call's conversation), [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) (OpenCode's served-by cards), Task T-25r4r

## Context

[ADR 0549](0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md) gave each conversation of a Cursor host a Live card, and marked every card of a host with several as served by it.
The dashboard turns Message off on a served-by card, as for OpenCode.
A card's message went to the server through `agent_messages.board_session_of`, which knew no `<host>~<conversation>` card, so the API answered "That agent's session has ended on this device".

The host's server already looks after each conversation its hooks named (`client_session.served()`): it renews their claims and prepares their notices, and the hook after each tool call prints what waits.
So a message kept under the conversation's Board session, `conversation:<id>`, reaches it once the hook has named it.
Without the hooks, as on the owner's Mac before `istaryo connect cursor`, the server never hears of the conversation, and such a message would wait for ever.

Reviewing ADR 0549's code for this showed a second gap.
Where the hooks do name conversations, the server's record carries the one named last, `conversation:<B>`, while the host's card may show another one at work, A.
That card then showed B's Task and sent its messages to B, and B's own card carried the same Board session.

## Decision

1. **Each card goes by the conversation it shows.** A card of a host's other conversation goes by `conversation:<id>`, as before.
   Once the host's hooks have named any conversation to its server, the host's own card goes by the conversation it shows too, with that conversation's Board name and Task.
   Until then it keeps the server's process, which Tasks claimed through the server use.
2. **Live keeps which Board session each host card shows** (`agents_live.host_board`, `host_boards`), for the API and `agent_messages` to find the host's server by.
   When Live has listed no host card since the dashboard started, it is read once.
3. **A message names the card's conversation.** It is kept under that Board session and waits; the host's server tells it after the hook has named the conversation, at its next Istaryo call, and the hook after its next tool call prints it.
4. **A conversation whose hooks never ran refuses messages.** When the notice folder holds no stamp of the conversation's hook (`<id>.hook`), a message to one of the host's other conversations is refused with the reason: Cursor's hooks have not named it, run `istaryo connect cursor`, restart Cursor, and send it again once the agent has taken a step.
5. **Only an unnamed host's own card is served-by.** It goes by the server's process, which whichever conversation calls first would hear, so it keeps the warning and Message stays off there.
   The warning now reads "one connection to Istaryo for several open conversations", which holds for a host whose conversations are in several folders as well as for OpenCode.

## Rejected alternatives

- **Keep every host card served-by, with Message off.** It leaves the person no way to reach a conversation that the server can address.
- **Write the conversation's notice file from the dashboard.** The server that serves a conversation prepares its notices and settles what was told (ADR 0475); a second writer would tell things twice or settle them for a conversation that never heard them.
- **Accept the message without the hook's stamp.** It would wait for ever where the hooks are missing, with nothing saying why, which is the case that started this work.
- **Tell whether the hooks are installed by reading `~/.cursor/hooks.json`.** The agent host may read another profile, and a file that lists the hooks says nothing about whether they ran in this conversation; the stamp does.

## Consequences

- Message works from every card of a Cursor host whose hooks run, and the Task each conversation holds shows on its own card.
- A message to a conversation that has not called Istaryo since its server started waits until it does.
- A conversation whose hooks have run but whose stamp the notice folder's daily sweep removed is refused until its next step stamps it again.
- The served-by wording changed in the dashboard and the remote viewer.

## Invalidation conditions

- If Cursor passes its server the conversation of each call, the server can serve a conversation from its first call without the hook, and the refusal in point 4 should go.
- If the notice hook stops leaving a stamp per conversation, point 4 needs another sign that the hooks run.

## Validation

- `tests/test_agent_messages.py` `HostTests`: a message from a host's card waits for its conversation and the host's server prepares it once the hook names it; without a stamp it is refused, by `send` and by the API with 409 and the reason, while the host's own card still takes one.
  Both failed without the routing ("That agent's session has ended").
- `tests/test_agents_live.py`: a host whose hooks named one conversation while another is at work shows each card under its own Board session and Task; an unnamed host's own card alone is served-by.
- The Live and message suites pass on macOS arm64; the remote viewer's `limits.test.mjs` passes, and ESLint passes on the changed dashboard files.
- Not run: the Playwright check of the reworded warning (`live.spec.ts`), and a message through a real Cursor host.
