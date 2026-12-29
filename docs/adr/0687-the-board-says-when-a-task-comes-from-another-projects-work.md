---
title: ADR 0687 — The Board says when a Task comes from another project's work
description: Whoever works a Task that was filed while working in another project, or whose text names another project's Task, is told to keep that project's names out of the repository; the Board works it out from its own records, what Istaryo itself publishes for it leaves the title out, and the built-in skills and the review instructions hold the rule.
---

- Status: Accepted
- Date: 2026-12-29
- Related: [ADR 0213](0213-built-in-skills-ship-with-each-release-and-a-fork-replaces-them.md) (built-in skills), [ADR 0259](0259-work-a-dispatched-session-creates-is-dispatched-for-one-generation.md) (follow-ups), [ADR 0375](0375-a-dispatched-runs-board-writes-use-its-dispatch-session.md) (what a run's server files counts as the run's), [the Board](../tasks.md#work-that-comes-from-another-project)

## Context

A session working in one project files a follow-up in the project whose repository will hold the fix.
Its description holds the case that was found, with the first project's repository, branches, commits and pull requests.
When that repository is private and the second one is public, the session that works the follow-up can publish those names.

A criterion may even ask for the case to be documented, and the session then does as it is told.
The branch is pushed at the first checkpoint, before any review.
Neither the instructions for the work nor those for the review mentioned such names, and nothing told a session that they were another project's (T-trf9c).

## Decision

**The rule is in the instructions.**
The built-in skills `imprint-tasks` and `imprint-dispatch` say that what a repository publishes names nothing of another project, uses a neutral example, and leaves the real case on the Board.
A dependency that the repository already declares may be named.
The instructions for a review make such a name a finding that sends the Task back and tells the person.

**The Board says when it matters most.**
A Task comes from another project's work when, for a project other than its own,

- the session that filed it had last claimed a Task there, or
- its title, description or criteria name a Task there.

The reply to a claim, the Task's detail and Handoff for an agent, and the prompt of each Dispatched session on it then name those Tasks and projects and repeat the rule in one line.
Two project names that stand for one repository, such as a renamed project's old and new one, are no other project.
The Board tells by the remote each is cloned from ([ADR 0253](0253-a-devices-dispatcher-sets-up-the-projects-it-has-work-for.md)), and without a remote for both, by the folder this device maps them to.

It is worked out from the Board's events when it is read, so it also covers Tasks filed before this release and follows a Task that moves to another project.

**Its branch leaves the title out.**
Where Istaryo itself makes the Task's branch, for a Dispatched session or a hosted one, it is `task/<id>-work`, which a title without usable words has always given.
Land's own branch for it is then `land/T-<id>-work`.
A branch that exists keeps its name, and so does the head of a pull request that Land already opened.

**Its pull request and merge name the id alone.**
A pull request that Land opens for the Task is titled `T-<id>: details on the Board`.
Its body names the Task by its id and lists the commits, which the branch has published already.
The title, the review's comment and what a landing session wrote stay on the Board, and the body says so.
A Feature's pull request lists the Task by its id.
The merge that Land writes is `Land T-<id>`, since a branch made earlier can hold the title's words.
A pull request that is already open keeps its title, and its body changes when Land next updates it.
Land finds landed work by the id in these messages, as before.

## Rejected alternatives

- **Name the branch `task/<id>` alone.** Earlier releases do not take that for the Task's own branch. A review on a paired device would make a second one from the title, and a takeover would not continue the work.
- **Ask the host whether the repository is public.** It costs a request with the person's account, needs a way for each host, and a private repository can be published later with its history.
- **Record where a Task was filed from as a field of its own.** Tasks already filed would have none, and what the claims say would be stored twice.
- **Search the diff for the names of the Board's other projects.** Project names are often ordinary words, and the names that leaked were mostly branches, commits and links that the Board does not hold as names.

## Consequences

- The rule costs each reader of a skill a paragraph, and the line appears only on Tasks from elsewhere.
- Two projects of the same owner that build on each other get the line too. It is right there as well: only one of them may be public.
- Nothing checks the text. A session can overlook the rule, and its branch is pushed before a review reads it.
- A Task whose session claimed nothing, and whose text names no Task, gets no line. That holds for one a mending files, unless it names the Task it looked at.
- Whoever merges such a pull request on GitHub reads on the Board what it is about, and GitHub's own squash takes the same bare title.
- What Istaryo cannot tell comes from elsewhere still shows its title, so the rule also covers the title of a Task filed for another repository.
- A Feature's shared branch keeps the words of the Feature's title. Every device has to arrive at the same name for it, and what each knows of other projects' work can differ.
- A paired device with an earlier release continues on such a branch, but still names the ones it makes itself after the title.
- A person's own fork of a skill keeps its old text; the line in the prompt still reaches its sessions.

## Invalidation conditions

- If a name of another project is published in spite of the rule and the line, then a check of the diff before the push is weighed again.
- If the line shows on Tasks where it does not matter often enough to be ignored, then the Tasks named in the text no longer count.
- If Istaryo comes to know a repository's visibility for another reason, then the line can say it.

## Validation

On 2026-12-29, on Linux x64:

- `tests/test_task_origins.py` files a Task from another project's work and reads the line in the claim, the detail, the Handoff and the prompts for work, review, refinement and mending. It also covers work that has ended, a Task the person filed, the same project, a Task named only in the text, a Task moved to another project, a deleted source, two names of one repository and a run whose claim was not taken over.
- `tests/test_published_task_titles.py` starts a Dispatched and a hosted session on such a Task and reads the branch each works on. It also covers a branch that keeps its name, the name Land gives its own branch, a new and an already open pull request, a Feature's pull request, the merge's message, and that Land finds the work by the id in the merge and in a squash that took the pull request's title.
- `tests/test_dispatch_pull_requests.py` checks that a landing session's notes stay out of the pull request.
- `tests/test_builtin_skills.py` checks the wording in both skills and among the review's findings.

Not run: a Dispatched session with a real client that follows the new wording, and a pull request on GitHub itself.
