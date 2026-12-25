---
title: ADR 0620 — Land retries an inconclusive remote HEAD check
description: When a fresh check of the remote's HEAD fails or names no branch, Land neither pushes an unlisted base nor calls it the default; a Dispatcher pass asks again at most every five minutes, and a later check that names another default lets the Task land without a Task edit.
---

- Status: Accepted
- Date: 2026-12-25
- Amends:
  - [ADR 0280](0280-deploy-skips-settled-prs-and-lasting-refusals-until-the-task-changes.md) — a default-branch refusal is re-checked when a Dispatcher pass can ask the remote again
- Related: [ADR 0239](0239-the-dispatcher-deploys-tasks-a-dispatched-review-passed.md) (never the default unless listed), [ADR 0290](0290-where-deploy-may-not-push-imprint-opens-one-pull-request-per-reviewed-task.md) (where Land may not push), [ADR 0575](0575-a-deploy-whose-connection-failed-is-tried-again-after-a-growing-wait.md) (bounded retry), [landing](../dispatcher/landing.md)

## Context

On 2026-12-25 Land told the person that T-fn9tz's Feature branch `origin/feature/e4550-istaryo-distilled-an-app-first-website` was the remote default.
A later `git ls-remote --symref origin HEAD` named `refs/heads/main`.
The original HEAD answer is unavailable.

At `dev` 6aba8eca, `git.default_branch(refresh=True)` returned None when the query failed or named no branch.
`deploy._allowed` correctly refused implicit permission in that case.
`deploy` then treated every unlisted base it could not push as the default, wrote `DEFAULT_REFUSED`, and `_lasting_hold` kept that refusal after the remote answered again (ADR 0280).
The Board repeated the incorrect advice.

## Decision

An inconclusive fresh HEAD check is not a confirmed default.
Land does not push an unlisted base, does not write `DEFAULT_REFUSED`, and says once that the default could not be confirmed.
A Dispatcher pass asks HEAD again at most every `PROBE_EVERY`; a Board read never asks the remote.

A lasting default-branch refusal is re-checked on the same bound.
When a fresh answer names another branch, Land tries the Task again through its normal eligibility checks, with no Task edit or settings change, including a refusal written before this retry.
A confirmed unlisted default stays refused after that retry.

A cached or unknown default never grants implicit permission.
Listing the branch in `dispatch.deploy_branches` still authorizes a push, including after Land already said the default could not be confirmed: that listing clears the wait at once, and the Board stops showing the unknown-HEAD note.
A device that lands only approved pull requests still does not push.
On that device an unknown HEAD is recorded as the pull-request refusal, not as a wait for a later HEAD check that still could not land.

## Rejected alternatives

- **Treat an unknown HEAD as the default.** That is the T-fn9tz failure: a Feature branch was labeled default and held after the remote named `main`.
- **Reuse the last cached default when a refresh fails.** A stale name could grant implicit permission to push, or refuse a base that is no longer the default.
- **Keep every `DEFAULT_REFUSED` until the Task changes.** ADR 0280 did that, and T-fn9tz stayed held after HEAD named `main`.
- **Ask HEAD again on every pass while the check is unknown.** A Board read and a 30-second pass would then reach the remote without a bound.

## Consequences

A Task on an unlisted shared Feature branch waits with an accurate note when HEAD cannot be read, and lands on a later pass once HEAD names another default, even if the tips have not moved.
Listing that branch after the unknown-HEAD note lets Land try on the next pass, without waiting for `PROBE_EVERY`.
A confirmed default still needs listing in `dispatch.deploy_branches` or a merge by the person.
Each held default refusal costs one HEAD check per `PROBE_EVERY` on a Dispatcher pass.

## Invalidation conditions

- If the remote's default can be read without `ls-remote --symref HEAD`, then Land may use that answer instead, still treating a failed read as unknown.
- If a lasting default refusal must stay until the person acts even after the remote names another default, then drop the bounded re-check.

## Validation

On Linux in the first work session: `tests/test_dispatch_feature_landing.py`, `tests/test_dispatch_deploy.py`, `tests/test_dispatch_pull_requests.py`, `tests/test_landing.py`, `tests/test_dispatch_feature_queue.py`, `tests/test_dispatch_unlanded.py`, `tests/test_dispatch_landed.py` and `tests/test_adr_records.py` passed, with the new cases for a failed HEAD check, a missing symref, recovery with unchanged tips, a prior `DEFAULT_REFUSED`, and a real default branch.
`tests/test_dispatch_remote.py` `BlockerBaseTests`: a failed refresh returns None and leaves the cache for Board reads.
The follow-up added `test_listing_after_an_unknown_head_lets_land_retry_at_once` and asserted that a PR-only unknown HEAD writes `PR_ONLY_REFUSED`.
In that follow-up session, local `git push` failed with Invalid cross-device link, so the git-fixture modules could not run; `tests/test_adr_records.py`, `tests/test_docs_frontmatter.py`, `tests/test_docs_layout.py` and the other covering modules that do not push passed (176 tests).
The next follow-up kept the Board's unknown-HEAD wait until the base is listed in `dispatch.deploy_branches`, as `_unknown_default_hold` does, and the missing-symref test asserts the Board's wait.
On Linux, where local `git push` works, the covering modules passed: the git-fixture modules (164 tests) and the landing, pull-request, feature, shepherd, Task-flow, ADR, docs, satellite, auth and tasks-tool modules (670 tests).
Not run on Windows before landing.
The worktree could not fetch `origin/dev` (SSH config permissions); the branch is from cached `dev` 6aba8eca19af524b0299c1989df306ccd7d710c4.
