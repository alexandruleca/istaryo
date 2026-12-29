---
title: ADR 0582 — The sandbox recognises Windows drives by mount point
description: The Linux sandbox hides tagged drives under the WSL automount root and treats unknown virtiofs shares as drives.
---

- Status: Amended
- Date: 2026-12-23
- Scope: Istaryo's bubblewrap sandbox on Linux and in WSL
- Amends: [ADR 0448](0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md) — which mounts count as Windows drives when the sandbox hides them and checks the result
- Amended by: [ADR 0685](0685-the-sandbox-hides-every-windows-share-but-those-wsl-keeps-for-itself.md) — which mounts count as drives: a tag outside the automount root too, and what stays visible is named by source and path

## Context

On the Windows PC, WSL reports both the Windows drive at `/mnt/c` and `drivers /usr/lib/wsl/drivers` as `9p`.
The drive source starts with `C:`.
A source can be a tag instead, so looking only for a drive letter could leave a drive readable and still pass the check before a session starts (T-njtp0).
We have yet to see the mount table of a WSL distribution using virtiofs.

## Decision

[The launcher](../../imprint/sandbox.sh) reads `/proc/mounts` and covers each matching mount with an empty tmpfs.
[The check](../../imprint/sandbox.py) applies [the same rule](../../imprint/sandbox_drives.sh) to the filesystem roots in `/proc/self/mountinfo` inside the sandbox and verifies the visible filesystem at each path.

- Hide a `9p`, `drvfs` or `virtiofs` mount anywhere when its source starts with an ASCII letter and a colon.
- Also hide any of those three kinds at a single ASCII letter directly under the [WSL automount root](https://learn.microsoft.com/en-us/windows/wsl/wsl-config#automount-settings).
  Use `root` in the `[automount]` section of `/etc/wsl.conf`, defaulting to `/mnt`.
- Hide every other `virtiofs` mount except the exact WSL driver path `/usr/lib/wsl/drivers`.

## Rejected alternatives

- Checking only the source misses tagged mounts both while building the sandbox and while testing it.
- Hiding every `9p` mount would also hide the drivers that WSL provides.
- Trusting virtiofs shares outside the automount root would expose a drive mounted elsewhere under a tag.

## Consequences

The driver mount stays visible, and a tag named `drivers` grants no exception elsewhere.
A Linux guest using virtiofs for an unrelated share loses access to that share in confined sessions.
A mount table read failure or a candidate path containing a newline stops the launch because the launcher passes one path per line.

## Invalidation conditions

If a real WSL mount table shows a drive that escapes these rules, extend the rule and both sets of fixtures before starting clients on that configuration.
If WSL needs another virtiofs mount for its own services, verify its purpose and exact path before adding an exception.

## Validation

[The sandbox tests](../../tests/test_sandbox.py) use synthetic mount tables for drive letters, tags, custom roots and the driver exception, and a synthetic mountinfo table for the check.
On Ubuntu 26.04 in WSL with bubblewrap 0.11.1, a real confined command saw an empty tmpfs at `/mnt/c` and the original `v9fs` at `/usr/lib/wsl/drivers`.
T-fm21q covers a real WSL distribution with virtiofs enabled.
Native Linux outside WSL remains unverified.
