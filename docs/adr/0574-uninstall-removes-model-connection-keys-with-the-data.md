---
title: ADR 0574 — Uninstall removes model connection keys with the data
description: Before deleting the runtime and data, uninstall removes the listed model connection keys from the system keychain and names any entries that still need checking.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0028](0028-complete-uninstall.md) — removing saved model connection keys when deleting data
- Related: [ADR 0502](0502-the-person-adds-model-connections-with-their-own-address-and-key.md) (where keys live), [installation](../installation.md#disable-and-uninstall)

## Context

On Windows and macOS, deleting the data directory left credentials in the person's keychain and erased the list that identified them.
The uninstall command also removed the installed Python before the data, losing access to the library that wrote the credentials.
Task T-3k0q3 asks for the keys to follow the person's choice about keeping data, even when Python or the keychain fails during cleanup.

## Decision

After disconnecting clients and stopping the installation's processes, a full uninstall runs `python -m imprint.connections forget-keys` with the installed interpreter before removing the runtime.
It uses the same keyring backend, service and account names as removing a single connection.
It skips file keys and connections without a saved key.
It confirms each deleted or already absent entry by writing its connection ID as a line of JSON.

Go allows 30 seconds for the command.
It uses `connections.json` to name each unconfirmed entry under `Istaryo model connection`, even if the command never starts.
Only the connection ID and server origin appear in the warning.
Uninstall continues after a refusal or a timeout.
The Windows uninstaller relays these warnings before deleting its cleanup log.

Uninstall gives the skills and personas cleanup five minutes and the Python command to stop Qdrant 30 seconds.
Each deadline starts when its command runs, so disconnecting WSL profiles takes no time away from either command.
The skills command can wait a minute for the registry lock and then make many calls into WSL to remove files as the registered Linux user.
If Python cannot stop Qdrant, Go still checks and stops processes belonging to the installation.
Failure to disconnect clients or stop those processes still halts removal before it reaches the keys.

Keeping data skips key cleanup altogether.
The file `connection-keys.json` follows the rest of the data, and environment variables stay untouched.

## Rejected alternatives

- Calling Credential Manager and the macOS `security` command directly from Go would duplicate the platform details of Python's keyring backend, including the two forms of target name it uses on Windows.
- Stopping uninstall on a keychain refusal would make a locked keychain prevent removal of the application.
  The person can remove the named entries separately.

## Consequences

The command never forwards key cleanup diagnostics that might contain a secret.
If the skills command itself times out, uninstall warns and continues, so some managed skills or personas may remain in client folders.
If the connection list is unreadable, uninstall can identify only the service.
If removal of the runtime or data subsequently fails, any keys already removed must be entered again to use those connections.

## Invalidation conditions

If the service or account format changes, update the manual cleanup warning and its tests alongside the Python naming rule.
If installations begin to share connection IDs deliberately, revisit ownership before deleting a shared key.

## Validation

On Linux, `tests/test_connections.py` exercised a fake keychain, including a refusal among several entries and keys already absent.
On Linux and Windows, `TestUninstallConnectionKeys` ran uninstall in disposable installations with a stand-in for the installed Python, including missing and broken runtimes, file keys and `--keep-data`.
Its `slow-wsl` case advanced a fake clock past both deadlines during client cleanup and verified that skills cleanup, Qdrant shutdown and key removal still ran in order.
On Linux the built CLI also ran with the real Python module and a fake keychain in a disposable installation.
After a 32-second wait for the registry lock, uninstall removed managed skills, kept an unrelated skill, ran the Qdrant stop and named only the key the fake keychain refused to delete.
When the second of three entries stalled, uninstall finished in 30.3 seconds and listed only the last two entries.
These checks did not exercise the native installers or real Windows Credential Manager and macOS Keychain entries.
Task T-gny56 covers the real keychains.
