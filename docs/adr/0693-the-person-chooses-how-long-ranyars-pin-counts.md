---
title: ADR 0693 — The person chooses how long Ranyar's PIN counts
description: One entry of Ranyar's PIN counts for 30 minutes unless the person picks another time, from every time to four hours; a longer time takes the PIN before it counts, and a laptop still takes no PIN older than 30 minutes for the person's own words.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the Android app, Istaryo Ranyar; the laptop's side is unchanged
- Amends:
  - [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) — how long one entry covers actions on agents
  - [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) — the half hour while Ranyar stays on screen is the time the person chose
  - [ADR 0659](0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md) — how long an entry covers Echo over other apps
  - [ADR 0668](0668-echos-window-goes-on-with-the-last-conversation-while-the-pin-counts.md) — after how long a pause the next question begins another conversation
  - [ADR 0669](0669-a-message-to-an-agent-whose-laptop-is-away-waits-on-the-phone-and-says-so-when-it-comes.md) — how long a message that waits stays covered by its PIN
- Related: [ADR 0629](0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md) (the laptop's limit, unchanged), [ADR 0672](0672-ranyars-settings-are-one-page-whose-list-says-how-each-stands.md) (Settings), [Android](../android.md#unlock), [threat model](../threat-model.md#a-satellite-device)

## Context

One entry of Ranyar's PIN counted for a fixed half hour: for what the person does on agents while Ranyar stays on screen, and for Echo over other apps.
Thirty minutes is too short for someone who works from a tablet at home, and too long for someone whose phone lies in shared rooms.
The owner asked to let the person choose the time in Settings, with 30 minutes as the default (T-cb07z).

The same half hour is also a limit on the laptop.
There, a message counts as the person's own words, an approval too, only with a PIN at most 30 minutes old (ADR 0629).
The owner approved exactly that window, so a setting on the phone may not widen it.

## Decision

- **Settings › PIN has "How long one PIN counts":** every time, 5, 15 or 30 minutes, 1, 2 or 4 hours.
  Without a choice, and for a kept value that is not one of these, it is 30 minutes.
- **The time covers what the half hour covered,** no more: actions on agents, starts and automode while Ranyar stays on screen, and Echo over other apps until the device locks.
  Opening Ranyar, coming back to it, a share and **Change PIN** ask each time as before.
- **A longer time counts only once the PIN is entered for it,** also while the last entry still counts.
  A shorter one counts at once, for the last entry as well: Ranyar keeps when the PIN was entered and compares it with the time at each question.
- **Android keeps the choice.** It is in the app's private storage beside the PIN, it does not sync, and `AppPin` alone reads and writes it.
  The page can only ask for one of the times offered, and gets back which one counts.
- **The laptop's 30 minutes stay.** Where the page says that a message will count as the person's own words, Ranyar asks for the PIN again once the last one is 30 minutes old, and the lock screen says why.
  Every other message goes out while the PIN counts, without an age when that is over 30 minutes, and arrives as a message from this device.
- **A message that waits for its laptop** stays covered for the chosen time and never longer than 30 minutes from the PIN.
  A shorter time chosen meanwhile reaches it, and a longer one revives nothing.
- **Asked every time, an entry covers the one thing it was entered for:** the action, or the question that waited in Echo's window.
  Echo's next question within five minutes still joins the same conversation, once the PIN is entered for it.
- **The wait after wrong PINs** stays at half an hour at most.

## Rejected alternatives

- **Let the laptop take a PIN as old as the phone lets it count.** The setting would then widen what the owner approved for approvals, on every laptop that trusts the phone, by a choice the laptop never sees.
- **Send a message under an older PIN as an ordinary one without asking.** The message box says that it counts as the person's own words, and the agent would refuse the approval it carries.
- **Times over four hours, or until the device locks.** A tablet that stays unlocked at home would let whoever picks it up act on agents for a day.
- **Ask for the PIN for a shorter time too.** Shortening it only takes something away from whoever holds the open device.
- **Sync the choice between devices.** A paired device could then lengthen it, and a phone and a tablet at home are not used alike.

## Consequences

- With a longer time, whoever takes the device with Ranyar on screen can act on agents for as long, four hours at most, and can ask Echo until the device locks. They cannot lengthen the time or send an approval under an old PIN.
- With a longer time, a message to an agent that takes the person's own words asks for the PIN once every 30 minutes, although other actions do not.
- With **Ask every time** or a time that ran out, coming back from Ranyar's own scanner asks for the PIN too.
- A message that waited past the time the person chose goes as a message from this device, and Ranyar shows that beside it, now also while the laptop is away.

## Invalidation conditions

- If a phone with a long time is picked up and used to act on someone's agents, then the longest times go, or actions that run commands ask on their own.
- If the laptop's limit for the person's own words changes (ADR 0629), then `AppPin.WORDS_MS` changes with it.
- If Ranyar gets a second way to unlock, such as a fingerprint, then choosing a longer time has to take it as it takes the PIN.

## Validation

- `AppPinTest` covers the default, each side of a shorter and a longer time, a PIN already entered, a longer time that was cancelled, asking every time, kept values that are not offered, and the 30 minutes for the person's own words.
- `EchoSessionTest` and `LockScreenTest` cover the pause that ends a conversation, the question a PIN was entered for, and that only the right PIN lengthens the time.
- `test_android_satellite_outbox.py` covers messages that wait under a shorter and a longer time and one sent under an older PIN; `test_person_words.py` keeps the laptop at 30 minutes for ages up to four hours.
- `satellite-settings.spec.ts` and `satellite-agents.spec.ts` cover the setting on the page and what the page tells Android about a message.
- On an Android 16 x86_64 emulator, a debug build took a shorter time at once; for two hours it asked for the PIN, kept the shorter time after **Cancel** and after a wrong PIN, and kept two hours after the right one; it ignored a time that is not offered.
  Half an hour after that PIN, with two hours chosen and Ranyar still on screen, a message went without asking, and one that was to count as the person's own words asked for the PIN and said why.
  With **Ask every time**, each of two actions asked.
- Not run: a physical phone or tablet, a paired laptop's agent, and Echo's window over another app.
