---
title: Website screenshots
description: Take the website's pictures again from the demo workspace, before each release.
---

The website and the docs' guides show fourteen screens of the app, sixteen pictures with the two dark ones, in `site/src/assets/shots/`.
One command takes them all from a demo workspace, so each release can show the app people download.

## Take them

```bash
make dashboard-build                          # the screens, from this checkout
make site-shots                               # every picture, in about 20 seconds
make site-shots SHOTS=home,echo               # only these
.venv/bin/python scripts/site-shots.py --serve    # open the demo in your own browser instead
```

It runs on Linux with the repository's Python environment, Node and Playwright's Chromium (`npx playwright install chromium` in `imprint/ui`), and needs no sign-in, model or memory store.
Look at each picture before you commit it.

| File | Screen | Taken in |
|---|---|---|
| `home`, `home-dark` | Home: Needs you with two items, three agents at work, what was added today | light, dark |
| `search` | Search: "Why does the upload retry twice?" with its two sources | light |
| `board`, `board-dark` | The Board, with Ada and Cy at work | light, dark |
| `agent` | Ada's conversation, waiting for an answer | light |
| `present` | A Northwind page presented to three visitors | light |
| `devices` | `sam-workstation` and Alice's phone, paired with this computer, `alice-laptop` | light |
| `ranyar-phone` | The question from `agent`, answered on the phone | light |
| `ranyar-tablet` | The Board from `board`, on a tablet | light |
| `connected-agents` | Settings → Connected agents, close up | light |
| `echo` | A spoken question answered in Chat, and the reminder set from it | light |
| `add-to-memory` | Home's Add to memory, for the guides | light |
| `share` | The Northwind page with a live Public link, for the guides | light |
| `reminders` | Reminders, with the one from `echo`, for the guides | light |
| `recordings` | A new recording, and two finished ones, for the guides | light |

## Picture sizes

The standard capture is 1600×1000 CSS pixels at 2× scale, which produces a 3200×2000 PNG.
Two pictures are deliberate exceptions.

- `ranyar-phone` (S7) uses 412×915 CSS pixels at 2× scale, which produces an 824×1830 PNG.
  At 1600 pixels wide, Ranyar would replace the phone's bottom bar with the [tablet sidebar](adr/0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) shown in `ranyar-tablet` (S8).
- `connected-agents` is a close-up: 1280 by 800 CSS pixels at two and a half times, which gives the same 3200 by 2000, so the list can be read at the size the website shows it.
  The whole page would show the other settings and name environment variables, which the [rules](#rules-for-the-pictures) leave out.

Keep the names: the website and the guides use them.

## Where the data comes from

[`scripts/site-shots.py`](../scripts/site-shots.py) makes a temporary home and data folder, serves the built dashboard from it on a free port and removes the folder at the end, also when it is stopped.
Its server gets neither your environment nor your home and starts none of the app's background work.
Before it loads the app it also takes on a guard, a safety net for the app's own code: whichever part of the app tries, starting a program, connecting to a service, signalling a process or changing a file outside the folder is refused.

[`scripts/site_shots_demo.py`](../scripts/site_shots_demo.py) holds the demo.
The Board, the chat, the reminders and the recordings go through the app's own stores.
For `echo`, the demo calls `set_reminder` and saves the result in Chat as Echo does, so the “Set a reminder” line and the Northwind entry in `reminders` come from the same call.
What a capture has no model, agent or second computer for is put in place of the function that would answer: the search results, the three agents, the paired devices, the connected agents, the projects and Home's counts.
Ranyar's pages read the same server, so the phone shows the very question the desktop does.
[`imprint/ui/site-shots`](../imprint/ui/site-shots/shots.spec.ts) opens each screen and takes the picture; only the live presentation and Android's side of Ranyar are staged there.

## Rules for the pictures

- **One cast:** the projects harbor, atlas and lighthouse, the agents Ada and Cy, Alice and Sam, and Northwind as their client.
- **No internals:** no ids, hashes, scores, paths, environment variables or settings, and no question about Istaryo itself.
  The Board's Task ids and the paired devices' fingerprints are left out of the pictures, and a picture whose text still holds an id, a hash, a fingerprint, a path or a variable is refused.
- **One story:** what one picture says holds in the others, so change the demo rather than one screen.
