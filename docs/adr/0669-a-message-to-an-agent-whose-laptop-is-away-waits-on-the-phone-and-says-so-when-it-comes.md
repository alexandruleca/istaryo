---
title: ADR 0669 — A message to an agent whose laptop is away waits on the phone, and says so when it comes
description: Ranyar keeps a confirmed text until its laptop is back and sends it once and in order; it still counts as the person's own words for half an hour from the PIN, and the agent reads when it was written.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, and the laptop's side of the live link
- Amends: [ADR 0629](0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md) — a confirmed message may arrive later than it was sent, and then says so
- Amended by: [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) — how long a message that waits stays covered
- Related: [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the grant), [ADR 0602](0602-ranyar-stages-a-messages-files-on-the-phone-and-its-confirmation-names-them-by-id-and-count.md) (files), [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) (the PIN), [threat model](../threat-model.md#a-message-that-counts-as-approval)

## Context

A phone loses its laptop for a moment many times a day.
Ranyar then shut the message box of an open session, also in the middle of a sentence, and a message caught by the drop failed.
The owner asked to write on and have it sent once the laptop is back (T-g85s8).

Three things make that more than a list:

- A "yes" that arrives late could be read as an answer to whatever the agent asks by then.
- When the link drops as a message goes, the phone cannot know whether it arrived.
- Android ends the app's process when it likes.

## Decision

- **A confirmed text waits on the phone,** in the app's private storage, when its laptop cannot be reached.
  Android's confirmation comes first, as for any message, and only that puts one there.
- **It goes by itself, one at a time and in order for each agent,** whenever Ranyar's link is up, also from the background exchange.
  One the laptop refuses holds back those after it until the person removes it.
- **It carries a key.** The laptop answers a second try with the first one's answer and does nothing twice.
  An earlier release does not read the key: there a message that may have arrived waits for the person.
- **It says that it waited.** After more than a minute the agent reads when it was written and when it came, and that it answers nothing asked or done since.
  To a laptop with an earlier release, the phone writes that line into the text itself.
- **It counts as the person's own words for half an hour from the PIN, not from the message.**
  That is known to the app's process only and ends with it. Later, the message goes as one from this device, which approves nothing, and Ranyar shows that beside it.
- **After a day it does not go by itself.**
- **Edit takes it back into the box.** New words need a new confirmation.
- **Answers to permission requests, Stop, new sessions and files do not wait.** They are about what the agent does now, and files stay in memory only.

## Rejected alternatives

- **Keeping the list in the page.** Android closes the page with the app, and what the person wrote would be gone.
- **Sending again without a key.** A drop just after a message arrived is common, and the agent would work twice.
- **Dropping the PIN's mark from every message that waited.** A drop of ten seconds would turn an approval into a remark.

## Consequences

- A relay that cuts the link can delay a confirmed message, for at most half an hour from the PIN, and the agent then reads that it is late.
- The key is remembered in the laptop's memory. A laptop that restarts between taking a message and answering takes it twice.

## Invalidation conditions

- Claude Code or another client tells its agent when a message was written, so that the line about it says it twice.
- Ranyar keeps its link to a laptop through drops, so that nothing has to wait.

## Validation

- `test_android_satellite_outbox.py` covers the order, the key, a drop as a message goes, an earlier laptop, the PIN's half hour, a restart and a day's wait.
- `test_person_words.py` and `test_live_link.py` cover what the laptop tells the agent and that a second try does nothing twice.
- `satellite-agents.spec.ts` covers the box while the laptop is away, and Edit and Remove.
