---
title: ADR 0685 — The sandbox hides every Windows share but those WSL keeps for itself
description: The Linux sandbox hides each 9p, drvfs and virtiofs mount whatever its source and place, except the three WSL mounts for its own files, and its check recognises a drive WSL binds from its one virtiofs share.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: Istaryo's bubblewrap sandbox on Linux and in WSL
- Amends: [ADR 0582](0582-the-sandbox-recognises-windows-drives-by-mount-point.md) — which mounts count as drives: a tag outside the automount root too, and what stays visible is named by source and path
- Related: [ADR 0448](0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md) (the sandbox)

## Context

ADR 0582 was written before anyone here had seen the mount table of a WSL distribution with virtiofs on.
WSL's source is public, and so are mount tables people put in its issues.
Read on 2026-12-29, they give these lines:

| Settings in `.wslconfig` | Line in `/proc/mounts` | Evidence |
|---|---|---|
| none | `C:\134 /mnt/c 9p …aname=drvfs;path=C:\;…` | this computer |
| none, a Windows network share mounted with `mount -t drvfs` | source `\134\134server\134share`, kind `9p` | [`drvfs.cpp`](https://github.com/microsoft/WSL/blob/master/src/linux/init/drvfs.cpp), `MountPlan9Share` |
| `virtio9p=true` | source `drvfs`, or `drvfsa` for an elevated session, kind `9p`, for every drive and place | the same function |
| `virtiofs=true`, before WSL 2.9.8 | `60d56c4b-d352-468b-8ba2-4a96cfd9b211 /config virtiofs rw,noatime` | [issue 40719](https://github.com/microsoft/WSL/issues/40719) |
| `virtiofs=true`, since WSL 2.9.8 | `drvfs /mnt/c virtiofs rw,noatime`, and one mount with a folder per drive under `/run/wsl/virtiofs-mounts` | [issue 42482](https://github.com/microsoft/WSL/issues/42482), [change 41129](https://github.com/microsoft/WSL/pull/41129) |

ADR 0582's rule hid the virtiofs lines, but two things escaped it:

- A `9p` or `drvfs` mount whose source is not a drive letter stayed readable outside the automount root, or under it when its folder name has more than one letter. That is a network share at `/mnt/share`, and with `virtio9p=true` a drive mounted at a place of the person's own.
- The check before a session looks only at mounts of a filesystem's root. Since WSL 2.9.8 a virtiofs drive is a bind of a folder named by a GUID, so the check would have passed with such a drive in sight. The launcher did cover it.

WSL mounts three shares for itself, which hold none of the person's files: `drivers` at `/usr/lib/wsl/drivers` today, and in earlier versions also `lib` at `/usr/lib/wsl/lib` and `tools` at `/init` ([issue 9248](https://github.com/microsoft/WSL/issues/9248)).

## Decision

- Hide every mount of kind `9p`, `drvfs` or `virtiofs`, whatever its source and place.
- Leave visible only the three above, each by its source and its path together.
- In the check, a virtiofs mount whose root is a folder named by a GUID counts as a drive's root.

The launcher and the check keep sharing [one rule](../../imprint/sandbox_drives.sh).
It no longer reads `/etc/wsl.conf`, because the automount root decides nothing any more.

## Rejected alternatives

- **Read `aname=drvfs` in a 9p mount's options**, which tells a drive from WSL's own shares. A virtiofs mount has no such option, and a mount without it would still have to be hidden or trusted by guess.
- **Read WSL's links in `/run/wsl/virtiofs`**, which name the Windows path of each virtiofs share. They exist only in some versions, and a missing link would have to mean "drive" anyway.
- **Exempt WSL's own mounts by path alone**, as ADR 0582 did for the drivers. A drive mounted over that path under a tag would stay visible.

## Consequences

- A confined session no longer sees a Windows network share, or a drive under a tag, wherever it is mounted.
- In a Linux guest of another hypervisor, an unrelated 9p share is hidden from confined sessions, as a virtiofs share already was. A worktree inside such a share still works, but a project that is the root of the share itself makes the check refuse the session.
- A new share of WSL's own is hidden until it is added here.

## Invalidation conditions

- If a real mount table shows a Windows file outside these three kinds, then extend the rule and its tests before starting clients on that configuration.
- If WSL needs another share for its own services inside a session, then verify what it holds and add its source and path.

## Validation

- `DriveMountTests` in `tests/test_sandbox.py` gives the launcher each line above, and the check a mount table with a drive bound from WSL's one virtiofs share. Three of its tests fail with ADR 0582's rule: it left the network share, the tagged 9p drive and a tagged share readable, and its check missed the bound drive.
- On Ubuntu 26.04 in WSL 3.0.5 without virtiofs, the rule names `/mnt/c` alone in the real `/proc/mounts`, and `RealSandboxTests` passes.
- Not run: a distribution with `virtiofs=true` or `virtio9p=true`. The lines for them come from WSL's source and issues.
