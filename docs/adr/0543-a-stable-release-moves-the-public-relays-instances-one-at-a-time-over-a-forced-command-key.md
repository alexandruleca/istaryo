---
title: ADR 0543 — A stable release moves the public relay's instances one at a time over a forced-command key
description: The deploy-relay job runs one fixed script on the relay's node over SSH, which updates relay-a, relay-b and relay-c in turn and checks each joins the other two, instead of calling a Portainer webhook.
---

- Status: Amended
- Date: 2026-12-21
- Scope: the public relay at `sync.quentistaryo.com` and `image.yml`'s `deploy-relay` job; a self-hosted relay deploys as its owner chooses
- Amended by: [ADR 0544](0544-the-public-relay-renews-its-peer-certificates-every-day-from-a-ca-kept-on-its-own-node.md) — the peer certificates renew on the node instead of by a manual step on the signing machine, and the deploy key also answers `status`
- Related: [ADR 0415](0415-relay-instances-find-each-other-and-forward-connections.md), [ADR 0416](0416-relay-instances-drain-on-shutdown-and-free-dead-roles.md), [ADR 0507](0507-relay-peers-require-mutual-tls.md), [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md)

## Context

Until v1.0.0 the public relay was one Swarm service with three replicas sharing the HMAC peer secret.
A stable release called that service's Portainer webhook, which pulled `imprint-relay:latest`, and the job waited for `/health` to report the new version.

[ADR 0507](0507-relay-peers-require-mutual-tls.md) made `--peers` require mutual TLS with a distinct key per instance, so the v1.0.0 and v1.0.1 releases' relays refused to start beside the old flags.
Swarm rolled each one back, and `deploy-relay` failed both times with the relay still on `v0.80.0-viewer.77340057`.
That left the push gateway and `/_remote` off the public relay.

On 2026-12-21 the relay became three one-replica services, `relay-a`, `relay-b` and `relay-c`, each with its own certificate.
A replicated service cannot give each task its own Swarm secret, and the peer check refuses a peer presenting this relay's own key.
A webhook moves one service, so the job needed another way to deploy three services in order.

## Decision

The `deploy-relay` job connects over SSH with a key used for nothing else (repository secret `RELAY_DEPLOY_SSH_KEY`, with `RELAY_DEPLOY_SSH_TARGET` and the pinned host key `RELAY_DEPLOY_KNOWN_HOSTS`).
On the node, the key's `authorized_keys` entry is `restrict` with the forced command `/root/stacks/relay-deploy.sh`, so it opens no shell, no forwarding and no other command.

The script accepts only `deploy v<major>.<minor>.<patch>` and refuses anything else.
It first requires every instance to answer `/health` with `peers` 2.
It then updates `relay-a`, `relay-b` and `relay-c` in turn to `ghcr.io/alexandruleca/imprint-relay:<version>` with registry auth.
Before the next update, each service must run that image after Swarm's rollback window and answer from inside its task with the version and `peers` 2.
It stops at the first instance that fails, leaving the others serving, and writes the tag into the stack file only when all three run it.

The job then reads the public `/health` a dozen times per attempt.
It passes when every answer comes from the release, sees two peers and carries the push gateway, and all three instances have answered.

## Rejected alternatives

- **Three Portainer service webhooks, one per service.** Creating them needs the node's Portainer administrator credentials, which a session may not read.
  Each webhook only starts an update, so the job could not order the instances or check one before stopping the next.
- **One replicated service with a shared certificate.** The peer check refuses a peer that presents this relay's own key ([ADR 0507](0507-relay-peers-require-mutual-tls.md)), so the replicas never form one cluster.
- **Start-first updates.** The new task would run beside the old one with the same key and member name, which [relay peer TLS](../relay-peer-tls.md#docker-swarm) rules out.
  Stop-first leaves two instances serving while the third restarts, and Traefik's health check stops sending clients to a draining instance ([ADR 0416](0416-relay-instances-drain-on-shutdown-and-free-dead-roles.md)).

## Consequences

- A release updates the relay only after its image is pinned by tag, and the stack file names the tag that runs.
- A failed instance stops the rollout with two instances serving and the job red.
  Swarm has already restored that instance's previous task.
- Each update drops the connections of the instance that restarts, and they reconnect within five seconds.
- The peer certificates last 90 days (the v1 set until 2027-03-21), and the CA stays on the signing machine.
  Rotation is a manual step tracked on the Board, not part of the job.
- The repository secret `RELAY_DEPLOY_WEBHOOK` names a webhook of the removed service and is no longer read.

## Invalidation conditions

- If the relay can take its peer identity per task (for example from a templated mount), then one replicated service and a single update may replace the per-service rollout.
- If the relay moves off this single Swarm node, then the deploy path is chosen again for the new platform.
- If GitHub Actions can no longer reach the node over SSH, then the deploy moves to a pull-based updater on the node.

## Validation

- On 2026-12-21 the three services ran v1.0.1 with `peers` 2 and `push` true on each task, read from inside each container.
  Fifteen public `/health` answers came from all three instances.
  `push.quentistaryo.com/v1/register` returned 201 through Cloudflare after the viewer Worker's route stopped covering that host.
- The script refused eight malformed requests (empty, `latest`, a `;` and a newline injection, a prerelease tag, two malformed versions and an arbitrary command) with exit 2.
  `deploy v1.0.1` with all three already on it checked each and changed nothing.
- The script, run on the node as the forced command would run it, moved the three instances to v1.0.0 in 84 seconds and back to v1.0.1 in 73 (the relay code of the two tags is identical).
  Each instance rejoined the other two before the next stopped, and the stack file named each tag after its rollout.
  Of 199 public `/health` probes during both rollouts, one answered 503: a draining instance before Traefik's two-second health check took it out.
- The job's public check returned `ok` on the live relay and reported each failing case: an instance on the old version, missing answers, and two instances only.
- The owner approved the deploy key on 2026-12-21, and the three repository secrets were set.
  Over that key from WSL, `deploy v1.0.1` checked the three instances and changed nothing, and `id` was refused.
- Not yet run: the job end to end on the trusted runner, which comes with the next stable release.
