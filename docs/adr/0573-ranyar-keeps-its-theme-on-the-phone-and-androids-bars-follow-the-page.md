---
title: ADR 0573 — Ranyar keeps its theme on the phone, and Android's bars follow the page
description: Ranyar's Light, Dark or System choice is the phone's ui.satellite_theme setting, the app's window theme has a night pair so System hears Android's Dark theme, and the page tells the app which theme it shows so the status and navigation bars match.
---

- Status: Accepted
- Date: 2026-12-22
- Scope: the Android app, Istaryo Ranyar
- Related: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md), [ADR 0154](0154-the-dashboard-and-desktop-app-follow-a-light-dark-or-system-theme.md), [Devices](../android.md#page-by-page)

## Context

The owner asked for a Light, Dark and System choice in Ranyar (T-qmb5w).
Ranyar showed only light, for two reasons:
- The dashboard's theme script in `app/layout.tsx` and `lib/theme.ts` reads the choice from `localStorage`. Ranyar's WebView has no DOM storage (ADR 0537), so the script failed quietly and never set the `dark` class.
- The app's window theme was `Theme.Material.Light`. With targetSdk 33 and up, the WebView takes `prefers-color-scheme` from that theme's `isLightTheme`, so the page heard light whatever Android used.

With targetSdk 36, Android 15 draws the app behind its status and navigation bars, so the strips behind them show the app's own background.

## Decision

- **The choice is the phone's `ui.satellite_theme` setting:** `system` by default, `light` or `dark`. The phone's status read carries it, and the Appearance card on Devices writes it through the satellite's change request, as `ui.satellite_sidebar` is kept. The shell waits for that read before its first paint, so the chosen theme shows from the first frame.
- **The page applies it as the desktop does:** `applyTheme` from `lib/theme.ts` sets the `dark` class and `color-scheme`. `System` follows `prefers-color-scheme` as it changes.
- **The window theme has a night pair:** `Theme.Ranyar` and `Theme.Ranyar.Dialog` are Material Light in `values` and Material in `values-night`. The WebView then reports Android's Dark theme to the page, and the unlock screen and the share sheet follow it.
- **Android's bars follow the page:**
  - When it loads, the app marks its own page with `data-ranyar-bars`.
  - From then on, the page sends `theme` with `dark` or `light` each time a theme shows.
  - The app paints the strips behind the bars in the page's background (`#0A0A0A` or `#FAFAFA`) and sets the bar icons to contrast with it. Below Android 15 it also sets the bars' colour.
  - Without the page, the strips follow Android's Dark theme.
  - An ordinary browser has no mark and is asked nothing.

## Rejected alternatives

- **Turn DOM storage on so the layout's script works:** each unlock serves the page on a new port, which is a new origin, so the choice would end with the session (ADR 0537). It would also give Artifact frames storage on the phone.
- **Only the night pair, without a choice:** this would mend System alone. The owner asked for Light and Dark as well.
- **Set the app's night mode with `UiModeManager.setApplicationNightMode`:** that recreates the activity, which locks Ranyar and reloads the page. It is also missing on Android 11, which the app supports.
- **Let the page always send `theme`:** the satellite specs and an ordinary browser would get a prompt dialog on every load.

## Consequences

- A choice opposite to Android's shows from the shell's first paint. Only the empty frame while the phone's status loads shows Android's own theme.
- Turning Android's Dark theme on or off while Ranyar is open recreates the activity, which locks the app, as it did before.
- The two background colours in `SystemBars.kt` copy `globals.css`. If `--background` changes, they must change with it.

## Invalidation conditions

- If the WebView gains storage that outlasts an unlock, then the choice could move into the page's own storage like the desktop's.
- If Android lets an app change its night mode without recreating the activity, then the app could follow the choice natively instead of with the `theme` prompt.

## Validation

- Playwright (`satellite-shell.spec.ts`, "the theme"): Devices writes the choice, and the shell's first paint after a reload is dark while the emulated system is light. System follows the emulated scheme. With the mark, each theme shown is sent as `theme`; without it, nothing is sent.
- Python (`test_android_satellite.py`): the status carries the setting, the change keeps it without an exchange, and an unknown theme is refused.
- Android unit tests (`SystemBarsTest`) cover the colours, the icon appearance, the night check, and the night pair in the resources and the manifest.
- Not checked on a real device: the WebView's `prefers-color-scheme` under the night pair, and how the bars look on Android 15 and earlier.
