---
title: ADR 0619 — Land does not wait for CI on a Feature branch where CI never runs
description: When ci.yml does not start on a push to a Feature's shared branch, Land pushes the Feature's Tasks there without waiting, because the whole Feature passes full CI before it lands on its project base.
---

- Status: Accepted
- Date: 2026-12-25
- Amends: [ADR 0308](0308-land-waits-for-the-remote-bases-ci.md) — which bases the CI gate holds
- Related: [ADR 0273](0273-branches-run-a-quick-python-test-and-the-full-ci-runs-on-dev-main-and-pull-requests.md) (where each workflow runs), [ADR 0453](0453-a-features-tasks-land-on-its-own-branch-before-the-feature-lands-whole.md) (Feature branches), [ADR 0465](0465-review-and-ci-must-pass-on-the-same-feature-commit.md) (full CI on the whole Feature)

## Context

Land pushes to a GitHub base only once `ci.yml` has passed for a push of the base's exact commit, or `dispatch.ci_wait_minutes` (60) have gone by.
In this repository `ci.yml` starts on pushes to `dev` and `main` and on pull requests into them, so a push to a Feature's shared branch never starts it.
Land therefore waited the full hour there for an answer that could not come, and each landing made a new commit and started the hour again.
On 2026-12-25 twelve reviewed Tasks of one Feature were waiting on the Windows PC, and only one an hour could land (T-1cczh).

## Decision

Before Land waits, it reads the triggers of `ci.yml` in the base's own commit.
When the base is a Feature's shared branch and a push to it does not start `ci.yml`, Land pushes without waiting, asks GitHub nothing about that branch and drops any wait recorded for it.
Every other base keeps the gate of ADR 0308, `dev` and `main` included, also where `ci.yml` never starts on a push to it.
A Feature branch on which `ci.yml` does start on a push keeps the gate too.
When the triggers cannot be read, for instance a branch pattern Istaryo does not know, Land waits as before.

## Rejected alternatives

- **Use the result of Branch tests, which does run there.** It runs only the Python suite, and it skips the suite, with a green result, while CI for `dev` or `main` needs a runner (ADR 0323). A Feature's Tasks would wait up to half an hour each for a weak answer.
- **Run the full CI on every push to a Feature branch.** One Linux and one Windows runner serve this repository, and a run takes hours; ADR 0465 already runs it once for the whole Feature.
- **Let any base through where a push does not start `ci.yml`.** Nothing checks the project's own base after Land, so there the hour stays as time for the person to notice.

## Consequences

A Feature's reviewed Tasks land one after the other, in the same pass when several wait.
Two Tasks that break each other are found when the whole Feature is reviewed and passes full CI, not between their landings.
Dispatcher status names a base only while Land really waits for its CI.

## Invalidation conditions

If a Feature may land on its project base without full CI, then its shared branch needs a gate of its own again.
If `ci.yml` starts on pushes to Feature branches, then those branches are gated as ADR 0308 says, with no change here.

## Validation

`tests/test_dispatch_base_ci.py` and `tests/test_dispatch_feature_ci.py` on Linux, with disposable Git remotes and a mocked GitHub: two Tasks land on a Feature branch while the clock stands still, and the test fails without the rule; a Feature branch where CI runs, and `dev` where it does not, still wait and say so.
Not run against GitHub, nor on Windows or macOS, before landing.
