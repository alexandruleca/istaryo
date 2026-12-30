---
title: ADR 0708 — A stable release publishes the Public link viewer when it changed
description: viewer.yml compares a released commit with the live viewer, tests a new one on staging and replaces the live one, with the storage key kept on the relay's node and the Cloudflare token kept off it.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the official viewer at `quentistaryo.com` and `.github/workflows/viewer.yml`; an operator of another viewer publishes as they choose
- Related: [ADR 0506](0506-public-links-open-in-an-independent-viewer.md) (the viewer is independent of the relay), [ADR 0543](0543-a-stable-release-moves-the-public-relays-instances-one-at-a-time-over-a-forced-command-key.md) (the relay's deploy, whose forced command this repeats), [ADR 0625](0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md) (the change that waited three days for a viewer)

## Context

`viewer.yml` never ran.
No runner had its label, its four environments, secrets and variables did not exist, and someone had to type the previous release's name and checksum.
Every viewer release was published by hand, so names in links (ADR 0625) shipped in v1.8.0 and opened for nobody until 2026-12-29.

The viewer's code reads the links' keys, so whoever can replace it can read what is shared.
ADR 0506 keeps that power away from the relay.
The storage key that writes the viewer's files belongs to a storage project with other data in it, so a copy of it in GitHub would put that data at risk too.

## Decision

`viewer.yml` runs after each successful stable release, and by hand from `main`.

1. **Compare.** It reads the live Worker from Cloudflare, which carries the manifest of its own release and of those before it.
   When none of the files a release is made of changed since the live release's commit, the run ends there.
   A commit that does not have the live one in its history is refused, so an old run cannot bring back an old viewer.
2. **Stage.** It builds the release with the live Worker's manifests, at most eight, runs its tests, stores the files and replaces the staging Worker.
3. **Try.** Another job opens links on staging in Chromium, with and without temporary frames, and runs the packaged Worker in workerd.
4. **Publish.** It builds the release again, refuses any Worker but the tested one by its SHA-256, and replaces the production Worker.
   Every address it checks must then answer rightly five times in a row within eight minutes: links with and without a name, the home page, the controller page, files of the kept releases and two refused names.
   Otherwise it puts the previous version of the Worker back and the run is red.

**The credentials are apart.**
The workflow needs a Cloudflare token that can edit the account's Workers scripts, and uses no other permission. The token is a secret of the `viewer` environment, which only `main` may use, and it is not on the relay's node.
The storage key stays in that node's Docker secrets.
The files go there over SSH with a key whose forced command is [`viewer-publish.py`](../../docker/relay-host/viewer-publish.py): it takes the files of one release, checks them against their manifest, and adds them without ever replacing one.

**No packages beside a credential.**
`viewer/publish.py` uses the standard library, and the jobs that hold a secret install nothing from npm or PyPI.
The browser job installs both and holds no secret, and what it builds is not what gets published.

## Rejected alternatives

- **The storage key as a GitHub secret.** It is not limited to the viewer's bucket.
- **The Cloudflare token on the relay's node, with the whole publish as a forced command.** One credential in GitHub fewer, but whoever took over the relay could then change the code that reads the links' keys.
- **Wrangler in the workflow.** It brings some hundred npm packages into the job that holds the token, and it rewrites the Worker, so the live bytes are not the tested ones.
- **An approval for every publish.** The person chose a publish without one. Adding a required reviewer to the `viewer` environment is enough to change that.
- **Publishing on every push to `main`.** The relay moves after a release too, and the two are tried together that way.

## Consequences

- A change to the viewer is live within one release, without anyone typing a name or a checksum.
- A relay flag that announces something the new viewer can do is still set by hand, after the viewer is live.
- Whoever can push to `main` can change the viewer. That was already so for the relay and the app.
- The jobs share the trusted runner's host with other jobs of this repository, as the relay's deploy does.
- A tab open since more than eight viewer releases ago may have to be loaded again.

## Invalidation conditions

- If the viewer gets a storage project of its own, then a key limited to it may replace the forced command.
- If the trusted runner also takes jobs from people outside the project, then publishing moves to a runner of its own.
- If the viewer moves off Cloudflare Workers, then the deploy and the way back are chosen again.

## Validation

- `tests/test_viewer_publish.py` holds the comparison, the kept releases, the refusals before any change, the way back, the live check, the node's script with its upload job, and that no job with a secret installs packages.
- On 2026-12-29, against the live viewer: the plan read its Worker and the build gave the same bytes as the release that was published by hand that evening.
  Through `viewer/publish.py` the staging Worker was replaced, put back and replaced again, and the browser test passed on it.
  All of the public site's addresses answered as they should.
- Over the new SSH key, the node's script found all 34 files of that release in place and changed nothing.
  It refused five other requests, among them a shell and a second command after a valid one, and a release with one changed file.
  Copying a file from the node and forwarding a port were refused too.
- Trying it live found two faults that the tests now hold: Cloudflare answers 403 to Python's own client name, and a Worker deployed with Wrangler writes the number 12000 as `12e3`.
- On 2026-12-30 the workflow ran from `main`, started by hand.
  Its first run stopped before it stored anything: a test searched the addresses for a visitor's name, and the commit ID that names the release held the same three letters. The test now uses a name no commit ID can spell.
  The second run stored the files, passed the browser test on staging and replaced the live Worker in under eight minutes. The public site then answered rightly, also from outside, and the plan for the same commit said there is nothing to publish.
- Not yet seen: a run that starts by itself after a stable release, and a way back after a failed check on the public site, which was tried on staging only.
