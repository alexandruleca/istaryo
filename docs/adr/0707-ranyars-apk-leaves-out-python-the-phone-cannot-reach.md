---
title: ADR 0707 — Ranyar's APK leaves out Python the phone cannot reach
description: A list names the modules of Istaryo's Python package that no code on the phone can reach, the Android build leaves them out, and a test follows the app's code to prove that none of them is needed.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the Python in the Android app, Istaryo Ranyar
- Amends: [ADR 0706](0706-ranyars-release-apk-may-take-58-mib.md) — the size of the APK, and what its first invalidation condition asks for
- Related: [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (what a phone has of a computer's data)

## Context

The app carries the whole `imprint` package, so that the phone runs the same code as a computer.
That includes the command line, the computer's web server and the programs a computer starts, which no phone runs.
v1.15.0 passed the size budget with ordinary code, and [ADR 0706](0706-ranyars-release-apk-may-take-58-mib.md) asked for the unused Python to go before the budget is raised again.

A missing module shows only when something imports it, and most imports here sit inside functions.
Reading which module imports which says little: through one such import or another, nearly every module leads to every other.

## Decision

[`android/python-left-out.txt`](../../android/python-left-out.txt) names the modules the build leaves out, in groups with the reason above each.
`android/app/build.gradle.kts` reads it when it copies the package.

[`scripts/android_python.py`](../../scripts/android_python.py) proves the list.
It starts at everything in `android/app/src/main/python` and follows the functions, classes and variables that the code names, with the imports inside them.
Where it cannot tell, it counts a module as reachable:

- a class counts with all its methods, and a module handed on as a value with everything in it;
- a function with a decorator that may register it, such as the live link's `@handler`, counts as soon as its module loads.

`tests/test_android_python.py` fails when the phone can reach a module on the list, and names the path from the app's code to it.

The list holds 65 of the package's 403 modules.
The APK of v1.15.0 built with it is about 58.0 million bytes (55.3 MiB) instead of 58,794,086, so the budget of 58 MiB keeps 2.7 MiB of room.

## Rejected alternatives

- **Leave out whole folders,** such as the Dispatcher's, about 700 KB. The Board, the live link and the phone's own Dispatcher page use parts of nearly all its modules.
- **A list of what goes in** instead of what stays out. Every new module would then be missing on the phone until someone added it.
- **Let the script choose at build time,** without a list. The APK would change with the trace, and nobody would see what it lost or why.
- **Look at what a test run imports.** It shows what the tests reach, not what the app can.

## Consequences

- A change that makes the phone reach a module on the list fails the tests before it lands. The fix is to take the module off the list or to keep the phone from that import.
- A new module goes into the APK unless someone lists it. `python scripts/android_python.py` prints the modules that could be added; ten small ones, 67 KB, stay in because the Board or Artifacts on a phone may soon want them.
- The trace does not see a module imported by a computed name or started as a program. The phone has no Python program to start, and the package has no such import that a phone runs.
- This is worth doing once: nearly everything that remains is reachable. Later savings have to come from the libraries.

## Invalidation conditions

- If a module missing from the APK fails on a device, then the trace misses a way to reach code, and it is corrected before anything else is listed.
- If the package takes up a plugin loader or other imports by computed names, then the modules they can name count as reachable.

## Validation

- `tests/test_android_python.py` also runs the trace on small packages with each way of reaching a function, checks that every line names a module, and loads the app's modules with the listed ones refused.
- The phone's tests pass with the listed modules deleted, except where a test also plays the computer's side: those needed five of the modules back.
- The two release APKs were compared: exactly the listed modules are gone, and `app.imy`, the app's Python, is 781,550 bytes smaller.
- A copy of the app that reports every attempt to import a listed module ran on an Android 16 emulator, paired with a test computer. Every page opened, and sync, the Board, a Question, Notes, Artifacts, Chat, search, Echo's commands in writing, sharing, the Dispatcher's page and a reminder's notification worked. Nothing asked for a listed module.
- Not tried on a device: recording, speech, Google Home, and answering an agent with the PIN.
