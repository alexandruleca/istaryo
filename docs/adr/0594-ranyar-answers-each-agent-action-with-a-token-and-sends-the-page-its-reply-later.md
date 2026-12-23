---
title: ADR 0594 — Ranyar answers each agent action with a token and sends the page its reply later
description: The Android app answers the page's agent prompt at once with a random token, confirms and runs the action while the page stays live, and delivers the reply under that token through evaluateJavascript as quoted data, only to the page that asked.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: the `agent` prompt of the Android app, Istaryo Ranyar; the app's other prompts answer as before. The run on the tablet is Task T-vbhfc.
- Amends: [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md) — the page no longer waits on `window.prompt` until a start answers, and shows that it is starting
- Related: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md), [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md), [Android](../android.md#start-a-session-on-a-device), Task T-gaqzb

## Context

The page asks for each agent action (answer, message, prompt, stop, cancel, start, automode) with `window.prompt("agent", …)`, the only call that reaches the app's native side: a `JavascriptInterface` would also be visible in untrusted Artifact frames.
`MainActivity` confirmed the prompt's result only once Python's `confirmed_action` had answered, and `window.prompt` blocks the page's JavaScript until then.
Most actions wait up to 10 seconds; a start waits up to 90, since the other device may have to boot a WSL distribution.
Meanwhile the page could neither show progress nor react to a tap.

## Decision

**The prompt is answered at once with a random token.**
The page keeps running while Android confirms and the action runs.
Several actions can wait at the same time, each under its own token.
The native confirmation is unchanged: one fresh confirmation authorizes exactly one payload, and the token authorizes nothing.

**The reply comes through `evaluateJavascript`.**
`MainActivity` dispatches a `ranyar-agent-reply` event on the page with the token and the reply, both as JSON-quoted strings and never as code; a null reply means that the confirmation was canceled.
`nativeAction` in `agents.tsx` resolves on the event with its token.

**Only the page that asked gets it.**
`AgentReplies.kt` keeps the tokens that wait, and each takes one reply.
Closing the page forgets them, and a reply is sent only while the WebView is at the page's own address.
A page hidden behind Android's file picker gets its replies once it is unlocked again; a confirmation still open as it hid counts as canceled.

**The page shows what waits.**
The start sheet says that the device is starting the session and can be closed meanwhile; the session then offers itself in a toast's **Open** instead of taking the person away from where they went.
A message, an answer, a stop and an automode change each keep their own control busy until their reply, so none is sent twice.

## Rejected alternatives

- **The page polls the phone's local server for the token's result.** The results would become readable to anything else that can reach that server.
- **A `JavascriptInterface` with a callback.** It is visible in every frame, Artifact frames included.

## Consequences

- A start no longer freezes the app, and the person can work elsewhere in it meanwhile.
- The page and the app must agree on the event; both ship in the same APK, so no earlier version of either needs support.
- A reply for a page that closed is dropped, as before: the action itself still ran, and the next Live report shows its effect.

## Invalidation conditions

- If the page is ever served by a release other than the app's own, then the prompt's answer needs a version, since an earlier page would read the token as the reply.
- If Android offers a message channel that only the main frame of one origin can reach, and the app's minimum version has it, then the prompt and the event can both move to it.

## Validation

- `AgentRepliesTest.kt` (JVM, `./gradlew testArm64DebugUnitTest`, Linux in WSL): tokens are distinct, each takes its own reply once and in any order, a canceled confirmation replies null, a reply with quotes and script text stays one string, a page that left gets nothing, and a page hidden behind the file picker gets its replies when it returns. `Confirmation` and its tests are unchanged.
- `satellite-start.spec.ts` and `satellite-agents.spec.ts` (Chromium, with the app's side mocked): with the reply held back, the sheet says that it is starting and still takes taps, a late refusal shows in it, a start that ends after the sheet closed leaves the page where it is and opens from its toast, and a stop and a message that wait together each get their own reply.
- Not verified: the order of the prompt's answer and the event in Android's WebView, and the confirmation over a live page, on a device (Task T-vbhfc).
