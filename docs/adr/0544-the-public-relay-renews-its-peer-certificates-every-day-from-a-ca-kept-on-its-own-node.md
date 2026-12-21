---
title: ADR 0544 — The public relay renews its peer certificates every day from a CA kept on its own node
description: A daily timer on the relay's node issues each instance a new 90-day certificate once fewer than 30 days are left, from a CA made on that node, and moves trust between CAs one safe step at a time; a weekly workflow reads its status over the deploy key.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: the public relay at `sync.quentistaryo.com`, whose three instances run on one Swarm node; a self-hosted cluster keeps the offline CA of [relay peer TLS](../relay-peer-tls.md#choose-names-and-issue-certificates) unless it runs on one node as well
- Amends: [ADR 0543](0543-a-stable-release-moves-the-public-relays-instances-one-at-a-time-over-a-forced-command-key.md) — the peer certificates renew on the node instead of by a manual step on the signing machine, and the deploy key also answers `status`
- Related: [ADR 0507](0507-relay-peers-require-mutual-tls.md), [ADR 0415](0415-relay-instances-find-each-other-and-forward-connections.md), [ADR 0416](0416-relay-instances-drain-on-shutdown-and-free-dead-roles.md), [relay peer TLS](../relay-peer-tls.md#renew-automatically-on-one-swarm-node)

## Context

Each instance of the public relay holds a 90-day certificate, which `istaryo relay pki issue` writes with a fixed lifetime ([ADR 0507](0507-relay-peers-require-mutual-tls.md)).
An instance with an expired certificate does not start, and peers close their connections at expiry, so the instances split into separate rooms.
The v1 set ran until 2027-03-21.
The CA that signed it lived on the signing machine, so every renewal needed a person at that machine every 60 to 90 days (Task T-fz0hm).

The owner asked on 2026-12-21 whether Let's Encrypt could take this over.
It cannot.
The relay requires each peer certificate to allow client authentication, and Let's Encrypt has issued no certificate with that usage since 2026-07-08.
The names `relays.internal` and `relay-<a|b|c>.internal` are private, so no public CA can validate them.

The offline CA was made with a path length of zero, so it cannot sign an intermediate CA that could live on the node.
All three instances run on one node, `sys.cloud`, as Swarm services.
Whoever controls that node already holds every instance's key in Swarm, so a signing key there opens little that is not open already.

## Decision

The relay's node keeps its own CA in `/root/relay-pki`, readable by root only, made there with the relay image's own `relay pki init`.
The key never leaves the node.
`relay-renew.timer` runs `/root/stacks/relay-renew.py` every day at about 04:30 UTC, sharing the deploy script's lock.

A run first requires every instance to see the other two.
It then replaces any instance's certificate that has fewer than 30 days left, or that the current CA did not sign.
The new certificate comes from the image's `relay pki issue`, under new versioned Swarm secrets.
The run restarts that one instance (stop-first) and waits until all three see each other before it touches the next.

Trust moves in safe steps.
An instance takes the bundle in `trust.crt` only when that bundle still accepts the certificates the other instances present.
It presents a new certificate only when every other instance already trusts the CA that signed it.
A new CA is therefore first added to every instance's trust, then issues their certificates, and is the only trusted CA once all three present one of its certificates.
After that the run deletes the old CA's directory.
When the current CA has fewer than 180 days left, the run makes the next one and moves to it in the same way.

After each restart the run writes the instance's secret names into the stack file.
When everything is renewed it removes the managed secrets that no service mounts and the stack file does not name.

The deploy key's forced command also accepts `status`, which prints how each certificate and the CA stand as JSON and changes nothing.
The workflow `relay-certificates.yml` runs every Monday on the trusted runner and reads that status.
It fails in four cases: a certificate has fewer than 21 days left; an instance has not moved to the current CA or does not see the other two; the CA has fewer than 90 days left; the last daily run failed or is more than three days old.

The same day, a first run moved the live instances from the offline CA to the node's CA.

## Rejected alternatives

- **Let's Encrypt.** It issues no certificate with client authentication after 2026-07-08, and it cannot validate private names.
- **An intermediate CA on the node under the offline CA.** The offline CA's path length of zero forbids any intermediate.
  Changing that would have meant making a new root anyway.
- **Copying the offline CA's key to the node.** That leaves two more copies of a key that signs trusted certificates, on the signing machine and on Windows.
  A CA made on the node has one copy, and losing it costs only a new CA.
- **Certificates that last years.** These would need a change to `relay pki`, and they keep a stolen key valid for years.
  A 90-day certificate renewed by a timer needs no one either.
- **Making the relay reload its files without a restart.** Swarm secrets cannot change in place, so the instance would need its keys from a bind mount instead.
  That means a code change and a release.
  The restart costs a dropped connection per instance every 60 days, which the drain on shutdown already handles ([ADR 0416](0416-relay-instances-drain-on-shutdown-and-free-dead-roles.md)).

## Consequences

- Nobody renews the peer certificates by hand, and the CA moves to its successor by itself before it expires in 2031.
  A rebuilt node needs a new CA: run `relay-renew.py init` with the old trust bundle, then a renewal.
- Each renewal restarts each instance once, about every 60 days.
  During the move to the node's CA, 2 of 367 public `/health` samples failed in one second.
- A failure stops the run with the other instances serving.
  The timer tries again daily for the 30 days before anything expires, and the weekly check reports a failed or missing run within a week.
- `docker stack deploy` of the stack file keeps the renewed secrets, because the file names what runs.
  Hand edits to those names are overwritten at the next renewal.
- The offline CA (`ca-v1`) and the v1 member directories on the signing machine no longer sign anything a relay trusts.
  The push sealing key beside them is still in use.
- The scheduled check runs from the default branch, so it starts once this change reaches `main`.

## Invalidation conditions

- If the instances run on more than one node, a node-local CA would have to be copied between nodes; then the CA moves to a store the nodes share, or back to the signing machine with another way to renew.
- If the relay can reload its certificate files without restarting, then renewal swaps the files instead of restarting each instance.
- If a public CA again issues certificates with client authentication for names it can validate, then the private CA can be reconsidered.

## Validation

- On a throwaway three-instance stack on the same node (`relaytest`, its own encrypted network, an "offline" CA of its own), all of these held:
  - `init` and one run moved the instances to a CA made on the node in eight restarts, with every instance seeing the other two after each one.
  - A second run changed nothing.
  - `docker stack deploy` of the rewritten stack file restarted no task.
  - A renewal forced by date replaced each certificate once.
  - A CA roll forced by threshold added the new CA to trust, issued from it, left it trusted alone and deleted the old CA.
  - With one instance scaled to zero, the run stopped before changing anything and recorded the failure.
  - Through the deploy script, `status` printed the report, while `id` and `status; id` were refused.
- The weekly check's verdicts were run on bedrock against the live report and five broken ones: an expiring certificate, a failed run, a stale run, a missing instance, and a certificate from an old CA with the CA near its end.
  It passed the first and failed each broken one with its reason; actionlint passed.
- On the live relay on 2026-12-21 the first run moved all three instances to `ca-20261221-075406` in 4.5 minutes.
  Afterwards each answered v1.0.1 with `peers` 2 and `push` true, from three instances.
  The stack file named exactly the secrets in use, and the v1 secrets were removed.
  A run through systemd then changed nothing, and the timer's next run was scheduled for 2026-12-22.
- Not yet observed: a renewal on the live relay by date, due about 2027-02-19, and the weekly workflow on the runner, which needs this change on `main`.
