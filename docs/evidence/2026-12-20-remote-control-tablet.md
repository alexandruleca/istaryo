---
title: Remote control on a real tablet, through a local relay behind TLS
description: Task T-3f98w of Feature T-cm4yh ran the remote-control checks on the person's Android tablet on 2026-12-20, against a local relay behind a TLS front; what passed, what was found and fixed, and what the public-relay run still checks.
---

## Result

Run on **2026-12-20** with the person at the tablet, for Task T-3f98w of Feature T-cm4yh.
**Every check that the run could make passed**, after one defect it found was fixed (T-v6p4n) and the page was served with a certificate the tablet trusts.

The person chose to run it locally only: the public relay serves `/_remote` only after a release that carries the Feature, and Task T-7te98 repeats the run there.

## Setup

- **Tablet:** Lenovo Tab P11 Plus (TB-J616F), Android 12, Chrome. It reached the laptop over USB with `adb reverse`, not over Wi-Fi.
- **Relay:** `istaryo relay` built from the Feature branch, behind a local TLS front that served the controller page on `remote.v.127.0.0.1.nip.io` and the relay on `relay.127.0.0.1.nip.io`, both on port 47443.
- **Devices:** two scratch devices on the same laptop, each running the real dashboard server with its own data folder: Scratch-Desk, which the tablet paired with, and Scratch-Second, linked to Scratch-Desk and reached through it.
  Hosted sessions ran Claude Code through `@agentclientprotocol/claude-agent-acp` 0.118.1 on the person's own `claude`.
- **Builds:** the Task branch at `6b074c02` (the Feature at `014d0fbc` plus its docs) until 14:30, then the Feature at `9c8a450d`, which carries T-v6p4n.

## A passkey needs a certificate the browser trusts

The first passkey failed with "The passkey was not created".
Chrome refuses WebAuthn on any page with a certificate error ("WebAuthn is not supported on sites with TLS certificate errors"), and a self-signed front is one.
Telling Chrome to ignore certificate errors loads the page but does not make it trusted, so the passkey still fails.

The run used a throwaway certificate authority whose name constraints allow only `127.0.0.1.nip.io`, valid for two days, its key destroyed right after it signed the front's certificate.
It was installed on the tablet as a user CA (Settings, Security, Encryption & credentials, Install a certificate, CA certificate).
Chrome kept its earlier exception for the host until the site's data was cleared and Chrome restarted.
Then the passkey was created.

A release needs none of this: the controller page and the relay are served with a public certificate.

## The checks

| Check | Result |
| --- | --- |
| Pair the tablet | **Pass.** Scratch-Desk's Devices page showed a QR code; the tablet scanned it, both screens showed the same 6-character code, and the person confirmed it with every permission and the default workspace. |
| A passkey on the joining page | **Pass** once the page was trusted (above). |
| Revoke | **Pass.** After the person revoked the controller on Scratch-Desk, the page said Scratch-Desk does not answer, or this browser was revoked there. |
| See sessions | **Pass.** The page listed only the session whose remote-control switch was on. Scratch-Second showed "Not open to this controller" until it let Scratch-Desk answer its agents. |
| Answer a permission request with the passkey | **Pass.** A hosted Claude Code session asked to write a file; the person chose Yes on the page and confirmed with the passkey; the file was written and the session finished its turn. |
| Start a session on a second device | **Pass.** From the page, a new idea session on Scratch-Second, reached through Scratch-Desk: Scratch-Second made a dated idea folder as a git repository, started a hosted Claude Code session in it, and the page opened it, saying the tablet started it via Scratch-Desk. |
| Start a session in a project | **Pass.** A hosted Claude Code session in a project on Scratch-Desk, with remote control on. |
| Prompt and Stop | **Pass.** The first prompt arrived marked as coming from the tablet via Scratch-Desk; Stop ended the running turn, and the trail says so. |
| Push when the person is needed | **Pass.** Within a second of the permission request, Scratch-Desk sent "Claude Code needs your answer" through Chrome's push service, with nothing sent by hand; tapping it opened the session. |
| Push when a turn finishes | **Pass.** "Claude Code finished its turn" arrived after the answer, with the tablet locked. |
| Install the page | **Pass.** Chrome installed the page as an app (Istaryo Remote), and the notifications came from it. |

## Found

- **"Allow all edits" ended the session (T-v6p4n, fixed).**
  On a file write, Claude Code's always-choice is "Yes, allow all edits during this session", which switches it to `acceptEdits`.
  Istaryo never runs a session in that mode, so choosing it ended the session, and the page said the session expired.
  T-v6p4n leaves that choice out on a Write, Edit or NotebookEdit request; on the fixed build the request offered only Yes and No.
- **Do Not Disturb hides the push.**
  The tablet's scheduled Do Not Disturb (priority only, every visual effect hidden) intercepted the notification: Android recorded it, but the drawer, status bar and lock screen showed nothing.
  With Do Not Disturb off, it showed.
  The page's notifications use the installed app's default channel: they sound and wait in the drawer, without popping up over the screen, and the lock screen shows them as "Contents hidden".
- **A hosted session uses the person's own setup.**
  Claude Code ran with the person's home folder, so its MCP tools were the person's own Istaryo, not the scratch device's, as [ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md) says it does.

## Not checked here

These move to the public-relay run after the release, Task T-7te98:

- a message to an attached session, one started in a terminal, which needs the person's own hooks and MCP server reporting to the device the controller pairs with;
- Allow or Deny on a Codex request;
- a relay and controller page with a public certificate, and Safari or an iOS web app on the home screen;
- two separate machines, rather than two devices on one laptop.
