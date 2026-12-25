---
title: ADR 0575 — A deploy whose connection failed is tried again after a growing wait
description: A deploy that failed because the connection did is tried again after 5 minutes, doubling to an hour, though neither branch moved, and its record keeps what ssh or WSL said.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0274](0274-a-failed-deploy-waits-and-tells-the-person-once-and-never-switches-the-dispatcher-off.md) — a failed connection is tried again as time passes
- Related: [ADR 0574](0574-land-asks-again-in-the-same-pass-when-a-green-answer-has-expired.md), [landing](../dispatcher/landing.md)

## Context

A failed deploy was tried again only once something moved, or once a remote that could not be asked right after the failure answered.
On 2026-12-23 five deploys on the Windows PC failed on their connection: three with `Could not read from remote repository`, two with an error of WSL.
The remote answered seconds later each time, so all five Tasks were held until `dev` or their branch moved (T-js7aj).
The records kept git's last line only, not what ssh or WSL had said, so the cause of the failures is unknown.

## Decision

A deploy whose recorded reason is a failed connection (`git.unreached`) is tried again 5 minutes later, and after each further such failure in a row twice as long, up to an hour.
A refusal that comes with the same words, such as a denied permission, a missing repository or an unknown host key, does not count as one.
Every other failure waits as before.
The reason keeps the lines ssh printed before git's own, or all that `wsl.exe` printed, up to 400 characters.

## Rejected alternatives

- **Retry every failed deploy after a while.** ADR 0274 stopped that on purpose: a declined push or failed signing repeats, and nothing would change.
- **Retry at once, within the deploy.** The WSL failures took 47 and 71 seconds each, so an immediate retry would hold the pass for longer and likely meet the same fault.

## Consequences

A Task no longer waits for the person because of one lost connection. A remote that keeps failing adds at most about one failed run an hour for each Task.
Failures recorded before this change are recognised by their text, so Tasks held by one are tried again too.

## Invalidation conditions

If git, ssh or WSL change these messages, then such a failure is held as before until `_UNREACHED` names the new words.

## Validation

`tests/test_dispatch_deploy.py` on Linux: a fetch that fails once and then works lands after the wait; the waits double to an hour; refusals are not retried; ssh's and WSL's own words are kept.
The WSL message in the test is made up from its known form. Not run on Windows before landing.
