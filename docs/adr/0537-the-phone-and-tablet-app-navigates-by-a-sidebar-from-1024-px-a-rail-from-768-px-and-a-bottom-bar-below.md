---
title: ADR 0537 — The phone and tablet app navigates by a sidebar from 1024 px, a rail from 768 px and a bottom bar below
description: The satellite dashboard shows layout B's ChatGPT sidebar on a landscape tablet, layout A's icon rail in tablet portrait and layout C's bottom bar on phones, opens on a Home of the ask box, Needs-you cards and device cards, and keeps every page within two taps.
---

- Status: Amended
- Date: 2026-12-20
- Scope: Checked in Playwright at the Lenovo Tab P11 Plus's CSS sizes, 1500×900 and 900×1500, and a phone's, 412×915, light and dark; on the tablet itself in both orientations on 2026-12-20 against a stand-in laptop (Task T-9e9cw, Artifact A-610d6), without its keyboard.
- Amended by:
  - [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md) — a tapped agent notification opens its session instead of Needs you, and Home counts Needs you as the laptop does
  - [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) — from 768 px a page's title is in its own header at the desktop page's width instead of the top bar and one centred column, and More groups its pages by the desktop's areas
  - [ADR 0563](0563-ranyars-needs-you-is-the-desktops-list-over-the-phones-board-and-the-live-link-with-prompts-confirmed-natively.md) — Home's Needs-you cards become the desktop's Needs-you list, at every width
  - [ADR 0672](0672-ranyars-settings-are-one-page-whose-list-says-how-each-stands.md) — Settings is a page of its own, beside Devices in the sidebar and the rail and under More
- Related: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md), [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md), [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md), [Android](../android.md#what-the-phone-does)

## Context

The Android app shows the dashboard's `/satellite` page in a WebView ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)).
Until now that page was a phone layout: a column at most 576 px wide with six tabs at the bottom (Board, Ask, Needs you, Live, Notes, More).
On the Lenovo Tab P11 Plus, 2000×1200 at a density of 4/3, so 1500×900 CSS pixels in landscape and 900×1500 in portrait, that column used under half of the screen.

On 2026-12-20 the person asked for a UI "closer to what we have on the desktop dashboard that is also catered for tablets with a sidebar on the left", using the whole screen, chats "very much like the chat gpt ui" and "as easy to use as possible" (Feature T-3r3y2).
Task T-f64vm drew three layouts on invented data, published as Artifact A-m44zz:

- **A, Dashboard:** the desktop's areas (Echo, Forge, Imprint, Artifacts) as a grouped sidebar, a list column and the open item; an icon rail in portrait; a drawer on phones.
- **B, ChatGPT:** one sidebar with New chat, New session on a device, Search, a short page list with counts, the sessions running on every device, chat history and the device row, beside one centred column; a drawer below landscape.
- **C, Android rail:** Material 3's navigation rail with list and detail panes and a supporting pane for Needs you; a bottom bar on phones.

Its comment recommended a mix, which was accepted for the person under their act-as-me grant on T-f64vm.

## Decision

The page picks one of three layouts by its width in CSS pixels, at the dashboard's own breakpoints (768 and 1024):

- **1024 px and wider: layout B's sidebar,** 280 px, beside one centred column.
  It holds New chat (Ask), New session on a device (Home's device cards), Search, the pages with the Agents and Needs-you counts, the sessions running on every paired device, the chats, and the device row with the sync state and **Sync now**.
  A control in its header collapses it to a 72 px column of the rail's cells without their names: New chat, Search, every page it lists with its count, and Devices at the bottom, each named with its count for screen readers, so every page stays one tap away.
  Collapsed, the running sessions and the chats wait for the full sidebar, and the top bar shows the sync state and **Sync now**; an expand control at the top restores it, and the focus follows to the control that undoes the change.
  The choice is the phone's `ui.satellite_sidebar` setting, which the controls write through the satellite's own change request, so it outlasts a reload and a rotation; the page's browser storage would not, since the WebView keeps none and each unlock serves the page on a new port.
- **768 to 1023 px: layout A's icon rail,** 84 px, with Home, Ask, Agents, Needs you with its count, Board, Notes and Devices.
  Below Menu its cells scroll, so a screen that is wide enough but short, such as a phone in landscape or split screen, still reaches each one.
  Its Menu opens B's sidebar over the page, so the other pages are two taps away.
  The open menu takes the focus, leaves the page behind it inert, and gives the focus back to Menu when it closes by Escape, Close menu or a choice.
- **Under 768 px: layout C's bottom bar** with Home, Ask, Agents, Notes and More, and the Needs-you count on Home, whose cards it counts.
  More lists every other page.
  The bar leaves the screen inside an open chat, where a Back button in the top bar returns, and while a text field has focus with the keyboard open.
  Ask is one chat for now; once it lists chats, only an open one hides the bar.

Wherever a page is, the person reaches any other page in at most two taps, and every button, field and summary in a page is at least 44 px in both directions.

Once a device is paired the app opens on **Home** (on Devices before):

- B's ask box, which opens Ask with its message box focused;
- the Needs-you cards: an agent's prompt answered in place through the same native confirmation as on Needs you, and each Board request with its Task;
- C's device cards, one per paired device, with what runs there, its sync over every workspace it is paired in (any error first, else the newest exchange) and **New session**.
  New session says why it cannot start: the device is not reachable, or it does not let this device start sessions (its Let … start sessions here switch, [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)), which the live link now reports as `start_workspaces` beside `answer_workspaces`.
  Starting the session itself is Task T-z9w5j.

The shell keeps the field being typed in above the keyboard.
Android pads the WebView by the keyboard's inset, so the page shrinks with it; where only the visual viewport shrinks, the shell takes its height and offset, and in both cases it scrolls the focused field back into view.

To keep the counts current, the shell reads the linked devices' Live reports every 5 seconds and at once after an answer, a stop or a dismissal on Agents or Needs you, and the Board's requests after each exchange while the app is open, which is only while it is unlocked and on screen.
Navigation stays inside the one page: no links, and a tapped notification still opens Needs you or the Board at its item ([ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).

## Rejected alternatives

- **Layout A in landscape:** its list column takes about 300 px beside the sidebar, and its area names (Echo, Forge, Imprint) have to be learned; B's one sidebar lists chats and sessions on every device and leaves the rest to the page.
- **B's drawer in tablet portrait:** it hides the navigation and the Needs-you count behind a tap, where the rail keeps them in view.
- **Layout C's rail and supporting pane on a tablet:** the always-open Needs-you pane is too heavy in portrait; Needs-you cards on Home and inline in a session cover it.
- **A drawer on phones (A and B):** every move costs the menu and then the page; C's bottom bar reaches the four most used pages in one tap.
- **The collapsed choice in the page's browser storage:** the WebView has no DOM storage turned on, and each unlock's server listens on a new port, which is a new origin, so the choice would end with the session.
- **The Needs-you count on Agents, as prototype C drew it:** Agents counts only sessions, while Needs you also counts the Board's requests, which Home's cards show.

## Consequences

- A tablet uses the whole screen in both orientations, and a phone keeps a bottom bar, with five places instead of six; Board and Needs you move under More on phones, and Needs you also shows on Home.
- While the app is open, each linked device keeps pushing its Live report to it, as Live's page made it do before only while that page was open.
- The sidebar's chats wait for Ask to keep chats (T-dqckg), New session waits for T-z9w5j, and an open agent session hides the phone's bar once Agents has a session view (T-yqjw8).
- Android's back gesture still leaves the app, since the host handles no back; the top bar's Back returns from an open chat.
- Search has a page of its own, the memory search that Ask also offers.

## Invalidation conditions

- If a tablet shows the sidebar or the rail crowding the page at 1024 or 768 px, then move the breakpoints or narrow them.
- If one sidebar can no longer list the chats and the running sessions in a usable way once chats are kept, then reconsider a list column for them as in layout A.
- If an Android WebView stops shrinking the page or the visual viewport for the keyboard, so that a focused field can be covered, then reopen how the shell finds the visible area.
- If the Android host gains back navigation, then the shell's pages should become history entries the back gesture walks.

## Validation

- Playwright (`imprint/ui/tests/satellite-shell.spec.ts`) at 1500×900, 900×1500 and 412×915 checks each size's navigation, every page reached in at most two taps with a heading of its name, every target at least 44 px, no sideways scrolling, and the keyboard simulated both by shrinking the window and by a visual viewport that shrinks alone, with a comment box at the end of a long Task.
  The same file checks the phone's bar inside Ask and while typing, Home's cards and their New session reasons, Sync now, the sync state, pairing, a device paired in two workspaces, the rail's menu with its focus and the inert page behind it, the rail's count right after an answer, a 900×400 screen whose rail scrolls to Board, Notes and Devices, and at 1500×900 and 1024×1366 the sidebar collapsing and expanding, every page one tap away while collapsed, and the choice kept across a reload and, at 1024×1366, a turn to landscape, while below 1024 px a collapsed choice changes nothing; `satellite.spec.ts` and `satellite-ask.spec.ts` still pass at 360×740 with notifications opening Needs you and the Board.
- `test_live_link` checks `start_workspaces` and `answer_workspaces` from the other device's grants.
- `test_android_satellite` checks that the sidebar's choice is read in the status, kept by a change request without an exchange, and refused when it is neither expanded nor collapsed.
- Screenshots at the three sizes, light and dark, are on Task T-adgbt; the collapsed and expanded sidebar at 1500×900 and 1024×1366 are on Task T-6yd9w.
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): no page scrolls sideways, has a target under 44 px or puts anything past the screen's edge, and the sidebar, the folded sidebar, the rail and its menu, and the bottom bar and More show as decided.
  Reading the screenshots found one fault of the shell: on a phone the top bar's sync state cuts a long page or chat title ("Skills and perso…"), filed as T-7jtxn.
- Not verified on the Lenovo tablet itself: the WebView in both orientations and the real keyboard.
