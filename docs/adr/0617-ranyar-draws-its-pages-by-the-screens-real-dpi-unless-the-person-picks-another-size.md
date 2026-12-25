---
title: ADR 0617 — Ranyar draws its pages by the screen's real dpi unless the person picks another size
description: The phone scales Ranyar's page by the screen's real pixels per inch over the density the device ships with, writes the scale into the page's viewport tag before it is shown, and keeps the person's choice of Automatic, Compact or Large.
---

- Status: Accepted
- Date: 2026-12-25
- Scope: the Android app, Istaryo Ranyar
- Related: [ADR 0573](0573-ranyar-keeps-its-theme-on-the-phone-and-androids-bars-follow-the-page.md) (the theme beside it), [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (the layouts by width), [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) (44 px controls)

## Context

The owner found Ranyar's components too large on small screens of high resolution, as if zoomed in (T-txysw).

The WebView draws one CSS pixel as one of Android's dp.
A dp is 1/160 inch only when Android's density equals the screen's real pixels per inch, and makers often ship a higher density.
The owner's Legion Tab Y700 has 344 real pixels per inch and ships with a density of 400, so Ranyar came out 16% larger than designed.
It also came out narrower: with that tablet's Display size on small, the page was 753 px wide, under the 768 px that brings the tablet's layout, so an 8.8 inch tablet showed the phone's.

The owner saw both sizes side by side and chose the real pixels as the default.

## Decision

- **Automatic, the default, scales the page by the screen's real dpi over the density the device ships with.**
  A 44 px control then measures 44/160 inch.
  It never draws larger than Android's own size, and never under 80% of it.
  A dpi under 60% of the density is taken as a maker's mistake and changes nothing.
- **Compact is a tenth smaller than Automatic, and Large is Android's own size.**
  The choice sits beside Theme on Devices and is the phone's `ui.satellite_size`.
- **Android's Display size and Font size still apply,** because the scale compares against the shipped density, not the one in use.
- **The scale is the viewport tag's `initial-scale`.** The breakpoints then see the width the page really has.
  The phone's page server writes it into the exported page, so no other size shows first, and the page changes the tag when the person picks another size.
- **The keyboard logic takes that scale as the page at rest,** and only another one as a pinch.

## Rejected alternatives

- **The density in use instead of the shipped one:** it would undo a person's own Display size, and leave the owner's tablet as it was.
- **CSS `zoom` on the page:** media queries keep the old width, so a small tablet would still get the phone's layout.
- **`WebView.setInitialScale`:** the page's viewport tag decides the width of its layout, whatever the app sets.
- **Smaller controls in the page's own styles:** it would shrink them on screens that already draw them at their real size.

## Consequences

- On a device whose density matches its dpi, such as many Pixels, Automatic and Large are the same.
- With Android's Display size already on small, Automatic makes a control smaller than 44/160 inch, in the same proportion as that setting asks. Large brings the earlier size back.
- A foldable whose two screens differ keeps the scale of the screen Ranyar was opened on until the next unlock.

## Invalidation conditions

- If a device reports a dpi between 60% and 100% of its density that is wrong, then Automatic is wrong there; Large corrects it, and a list of such devices is worth having once there are several.
- If the WebView stops widening the layout for an `initial-scale` under 1, then the breakpoints no longer follow, and this record is reopened.

## Validation

- On the Legion Tab Y700 (Android 16, WebView 137): scale 0.858, a page 877 px wide instead of 753, the tablet's layout, no sideways scrolling.
- `PageSizeTest` covers the scale, the Python tests the served tag and the setting, and Playwright the first paint, each choice and the keyboard.
- Not measured on other devices.
