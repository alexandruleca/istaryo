---
title: ADR 0563 — Ranyar's Needs you is the desktop's list over the phone's Board and the live link, with prompts confirmed natively
description: Ranyar's Needs you page and Home render the desktop's Needs-you list at every width over read/needs and rows built from read/live in the laptop's shape; a Question is answered in place through change/question, an agent's prompt through the data seam's answerAgentPrompt, which Ranyar answers with Android's confirmation, and the shell counts the same rows as the list.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Playwright on the exported page with a fake phone at 1500×900 and 412×915 (screenshots also at 900×1500); on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: the list showed the Board's 18 entries and a waiting agent; answering a prompt through the native confirmation was not run there.
- Amends: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) — Home's Needs-you cards become the desktop's Needs-you list, at every width, with an agent's prompt still answered through the native confirmation
- Related: [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) (the data seam), [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) (the page frame), [ADR 0561](0561-ranyars-tablet-board-is-the-desktops-boardview-and-taskdrawer-without-what-only-a-laptop-does.md) (the Board and its Needs-you strip), [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md) (agent sessions on the phone), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (answering a device's agents), [ADR 0248](0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md) (one entry per Task), [Android](../android.md#what-the-phone-does)

## Context

Feature T-2mgej puts the desktop's page bodies into Ranyar; Artifact A-dbdje's recommended mix, chosen by the owner on 2026-12-21, gives Needs you the desktop's list (reason chips, filters, dense rows, Questions answered in place) on its page and on Home, "with the phone's native confirm for prompts".

Ranyar had its own Needs you: `NeedsCard` in `app/satellite/home.tsx`, one card per entry, built from `read/needs` (the phone's `needs_you.portable_rows`) and the agents of `read/live` that need an answer, grouped by its own `needsEntries`.
A card answered an agent's prompts through `PromptAnswer`'s `confirmAnswer`, which hands the answer to Android's confirmation (ADR 0539), but a Question only opened its Task.

The desktop's list differs in four ways that matter on the phone:

- Its rows come from the laptop's `/api/tasks/needs-you`, where an agent waiting for an answer is a row of kind `answer` carrying its client's first prompt (`needs_you._answers`); the phone's `read/needs` never has those rows, because only a laptop sees its agents.
- `PromptAnswer` called `answerAgentPrompt` from `lib/api` directly, and `NeedsYouView` read Mend's decisions with `getMendDecisions`: both would reach for a laptop's `/api` on the phone.
- A title opens the Task on the laptop's Board (or the Agents window), and an entry offers Ready for pickup.
- Its Dismiss is kept by the laptop; the phone's `change/dismiss` keeps a dismissal for a row of its own Board.

## Decision

**Ranyar's Needs you page renders the desktop's `NeedsYouView`, and Home the desktop Home's `NeedsYou` card, at every width, inside a phone source.**
On a phone the card's entries wrap their title and reason (`dense={false}`), since one line left three words of a title; the desktop keeps its one-line entries.
Its `getNeedsYou` answers the phone's rows in the desktop's shape: one `answer` row for each agent that needs an answer on an online device, built from `read/live` as `needs_you._answers` builds the laptop's (its title, "*name* on *device* asks: …", its client's first prompt, its Task), then the Board's requests and Questions from `read/needs`.
Every row belongs to the phone's one workspace, so each is answered here.
A Question is answered in place with the desktop's `QuestionAnswer` through `change/question`, written to the phone's Board at once, offline too, and synced at the next exchange, as the Board's drawer answers it (ADR 0561).

**An agent's prompt is answered through the data seam, which Ranyar answers with Android's confirmation.**
`PromptAnswer` reads `answerAgentPrompt` from `useApi()`; on the desktop that is `lib/api`'s function as before.
Ranyar's finds the agent that asks the prompt in `read/live` and sends the answer to its device through the native confirmation (`confirmed`, ADR 0252), never over a laptop's `/api`.
A row from a device that does not let this phone answer its agents in that agent's workspace carries no prompt and says where to allow it, so it shows no control that would fail.

**The shell counts the rows the list shows.**
`useActivity` builds the same rows from its own reads of `read/live` and `read/needs` and counts them with the desktop's `groupNeedsYou`, in place of Ranyar's `needsEntries`.
An answer or a dismissal in the list reads the counts again at once, and a change in what the shell's reads find waiting reads the list again.

**An entry opens where the phone acts on it.**
`NeedsYou` and `NeedsYouView` take `onOpenEntry`; without it they open the Task as before.
Ranyar opens the session of an agent that waits, at its prompt, as the shell's Running list does, else the entry's Task: on a tablet in the Board's drawer, on a phone as the Needs-you page's own Task page, whose Back returns to the list.
Home's reason chips and the Board strip's open Needs you on that reason through the `?needs=` address the desktop list reads, which the page takes out when it closes.

**On a device's own data the list leaves out what the phone cannot do.**
`NeedsYouView` offers no Ready for pickup there, as `NeedsYou` already did (ADR 0561), and `useMendDecisions` reads through the seam, which refuses without a request, so the Mend switch never shows.
Dismissing a Board request is the phone's `change/dismiss`; dismissing an agent's row puts it away on the phone alone, until the agent asks again (a new `since` in its row's id) or Ranyar locks.

## Rejected alternatives

- **Keep Ranyar's cards and add the Question controls to them:** two Needs-you lists to keep apart from each other, and the mix asks for the desktop's.
- **A phone keeps today's cards, as the Board keeps its list (ADR 0561):** the desktop list is already one column of compact rows, the page frame's 44 px targets apply to it, and Search shows the desktop's body on phones too.
- **Thread Ranyar's `confirmAnswer` through `NeedsYou`, `NeedsYouView` and `NeedsYouItem`:** three components would carry a phone-only prop, while the seam already says the phone answers this function; `PromptAnswer` keeps `confirmAnswer` for Ranyar's agent session.
- **Name the asking device and agent on the row for `answerAgentPrompt`'s `remote`:** `NeedsYouItem` would have to pass it; looking the prompt up in `read/live` needs nothing from the desktop components and refuses a prompt that no longer waits.
- **Offer every prompt of an agent, as Ranyar's cards did:** the laptop's list offers the first; the next shows once it is answered.
- **Dismiss an agent's row through `change/dismiss`:** the phone's Board never lists agents' rows, so the dismissal would be kept and never apply. Refusing it would show a control that fails.

## Consequences

- Needs you on a phone or a tablet looks and works like the desktop's, and the shell's count and the list cannot disagree for long: they count the same rows the same way.
- A Question no longer needs its Task opened to be answered; an agent's request is answered from the list with the same confirmation as in its session.
- An entry with a waiting agent opens its session, where the desktop opens the Task; the Task is one tap further, in the session's details.
- Dismissed agents come back after Ranyar locks, as the page's origin, and with it any storage, changes at each unlock.
- The Board's Needs-you strip (ADR 0561) still lists only the Board's requests and Questions; Needs you and Home list the agents too.
- On the desktop nothing changes: `PromptAnswer` and `useMendDecisions` call the same `lib/api` functions through `useApi()`, and `onOpenEntry` is absent there.

## Invalidation conditions

- If the phone's `read/needs` gains the agents' rows, for example from the laptop's list over the live link, the phone stops building them from `read/live` and an agent's dismissal goes where the laptop keeps it.
- If Ranyar keeps data across unlocks in the page, a dismissed agent's row stays put away until it asks again.
- If the Board's strip should list the agents too, the Board's source answers `getNeedsYou` and `answerAgentPrompt` as Needs you's does and passes `onOpenEntry`.

## Validation

- Playwright, one worker, `satellite-needs.spec.ts` with a fake phone at 1500×900 and 412×915: a decision Question shows its options, the recommended one marked, and its wait, and is answered in place as `change/question` with `option` while no device reports over the live link; an agent's Allow goes through Android's confirmation with the device, agent, prompt and answer, writes nothing to the phone's Board and brings the shell's count and the list down at once; a device that does not let the phone answer shows its agent without controls; with nothing waiting, the page and Home say so; Home answers a Question in place and its reason count opens the page on that reason, which the page forgets on closing; a tablet opens a Task in the Board's drawer and an agent in its session, a phone opens a Task on the page with Back to the list; a Board request's Dismiss is `change/dismiss` and an agent's writes nothing. No test page requests a laptop's `/api`.
- Every satellite spec passes with one worker; Home's, the shell's and Agents' tests changed only to find the list's rows in place of the cards.
- The desktop's `needs-you`, `needs-you-prompts`, `needs-you-workspace`, `home`, `home-simple`, `live`, `hosted`, `mend-settled`, `board` and `artifacts` specs pass unchanged (197 tests).
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not run on the APK or the test tablet: that is Task T-ywpxe's device run, still to come.
