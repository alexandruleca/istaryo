---
title: ADR 0691 — The nightly arm64 run rebuilds the website once it attached the newest stable archive
description: After arm64-release.yml attached the newest stable release's Linux arm64 archive, a job of its own starts pages.yml on main with a token that may only read contents and start workflows; no other night starts a website build.
---

- Status: Accepted
- Date: 2026-12-29
- Related: [ADR 0334](0334-linux-arm64-is-tested-and-attached-to-each-release-nightly.md) (the nightly archive), [ADR 0429](0429-the-website-deploys-by-hand-from-main-or-dev-without-ci.md) and [ADR 0435](0435-the-website-deploy-checks-its-branch-before-it-joins-the-deploy-group.md) (how the website deploys)

## Context

The website reads the releases' files when it is built.
`pages.yml` builds it after a Release run, on a push to `main` that touches its sources, and by hand.
The Linux arm64 archive joins a release the night after ([ADR 0334](0334-linux-arm64-is-tested-and-attached-to-each-release-nightly.md)), and nothing built the website then.
So the download page and the home page's button left the arm64 build out until the next deploy, which could take days.
Most nights attach nothing, and one Linux runner serves every trusted Linux job, so a build each night would take it for no reason.

## Decision

`arm64-release.yml` has a last job, `website`, that needs `attach`, so it runs only after a release got its archive.
It reads which release is the newest stable one, by the rule `arm64-nightly.yml` picks it by.
Only when that is the release just completed does it start `pages.yml` on `main`, with `gh workflow run`.
A prerelease or an older release named by hand starts nothing.

The job's token has `contents: read` and `actions: write`, the permission to start a workflow, and no other job of the run has `actions`.
The nightly's calling job grants `actions: write` beside `contents: write`, because a called workflow's jobs cannot have more than their caller.

## Rejected alternatives

- **A `workflow_run` trigger on the nightly in `pages.yml`.** It needs no permission, but it fires after every night's run, and the event does not say whether an archive was attached. Each night would take the runner for a check that then asks the API.
- **Call `pages-publish.yml` from the nightly.** It would need `pages: write` and `id-token: write` in the nightly, and a second place that joins the concurrency group `pages` and checks the branch, which [ADR 0435](0435-the-website-deploy-checks-its-branch-before-it-joins-the-deploy-group.md) keeps in `pages.yml` alone.
- **Start the build in the `attach` job.** It would save a job, but the token that writes to releases would then also start workflows.

## Consequences

- The website offers the arm64 build a few minutes after the archive is attached.
- The build deploys `main`'s website. A website published by hand from `dev` is replaced, as a push to `main` or a Release already does.
- `actions: write` also lets a job cancel or rerun workflows; only this one job, whose single step is fixed text, holds it.
- When starting the build fails, the night's run shows as failed although the archive is attached; `gh workflow run pages.yml --ref main` repairs it.

## Invalidation conditions

- If the website reads the releases in the visitor's browser, then the rebuild and its permission go.
- If the Linux arm64 archive is published with the release again, then this job goes with the nightly.

## Validation

- `tests/test_ci_arm64.py` runs the job's script with a stand-in `gh`: it starts `pages.yml` on `main` for the newest stable release, and nothing for an older release, a prerelease or a failed lookup. It also checks that the job needs `attach`, that no other job has `actions`, and that the nightly grants what its called jobs ask for.
- The release query, run with `gh` against the repository on 2026-12-29, returned its newest stable release.
- actionlint 1.7.12 (`-shellcheck=''`, as CI runs it) passes every workflow.
- GitHub documents that `workflow_dispatch` is one of the two events that start a run when `GITHUB_TOKEN` made them. No nightly has run with this job yet.
