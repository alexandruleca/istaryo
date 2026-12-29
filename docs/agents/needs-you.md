---
title: Agents Needs you
---

**Needs you** is the whole list Home and the Board preview ([ADR 0248](../adr/0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md)), one entry per Task, ten a page, with the number of entries on the tab.

When several agents wait on one Task, its entry shows the first pending prompt from each agent.
Answer them in any order, including on Home and the Board.
If an agent has another prompt, it appears after you answer the first.
The list refreshes every 15 seconds, and within about 2 seconds of a prompt on this device that comes or goes, since Codex's wait only 15 seconds and Cursor's 10.
An agent without a Task has its own entry.

Needs you reads pending client prompts and the latest records from known session transcripts.
For clients that require a transcript directory search, inferred questions appear once Live has matched the session.
A Done Task whose work has landed stays landed while its work and its project's base are unchanged, and a Blocker whose work reached a Task's base is not checked again for that base; landing answers are checked and refreshed in the background, and a read spends at most a second of git on answers it has none for, so after a restart or a Deploy switch some can show **unknown here** for a few minutes ([ADR 0302](../adr/0302-a-read-answers-landing-from-what-it-knows-and-refreshes-the-rest-in-the-background.md)).
Needs you asks git one question about a Blocker's commit, whether it is in the base its Blocker rows check, for its landing answer and those rows alike; whether it conflicts or was pushed, and whether it reached a base the rows do not check, comes from the background, so a Blocker new to Done can show its last answer or **unknown here** on the Done Task for a few seconds.
**Waiting to land** lists only Tasks with a known answer that says their work is still waiting to land.
An **unknown here** answer also leaves the Work pause count unchanged.
Each entry there says the next step and who takes it, and **Revisions and checks** opens the [review evidence](../tasks.md#review-evidence) behind it.
A Blocker row takes a landing answer only when both compared with the same ref: a base that tracks a differently named upstream is asked of git ([ADR 0303](../adr/0303-a-read-asks-git-one-question-about-a-done-tasks-work-and-the-blocker-check-shares-only-answers-about-its-own-ref.md)).
A Done Task with no commit of its own has nothing to land.
A device shows **unknown here** rather than a reason when its copy of the repository lacks the Task's commits or it last fetched the base over a day ago; it fetches a project's base in the background when its copy is over an hour old, and shows another device's answer only when it is landed or came from a copy fetched within a day ([ADR 0306](../adr/0306-landing-judges-a-tasks-own-changes-and-only-a-fresh-copy-says-what-waits.md)).
A device without a checkout can show **waiting for your merge** with the link from Land's latest open pull request note when the link matches the repository recorded on the Board ([ADR 0373](../adr/0373-land-pull-request-notes-travel-to-devices-without-the-checkout.md)).
Both Home and the Needs-you tab offer **Retry** after a failed request or a 30-second timeout.

- Reason buttons (**All**, **Answers**, **Workspaces**, **Copies**, **Comments**, **Assigned**, **To review**, **Your move**, **Stale**, **To merge**, **Symptoms**, **Mend digests**, **Dispatcher**, each with its count) filter it; filtered to one reason, each entry holds only that reason.
  **Find** searches ids, titles, projects and reasons, and **Project** narrows to one project while the list spans several.
- An entry's **×** dismisses all its reasons in one call; **Dismiss all N** dismisses everything the filters show after you confirm it.
  **Ready for pickup** hands an entry's task back to agents, as on Home.
- **Dismiss all N** is one call too, also when the list holds comments from other workspaces.
  It says **Dismissed N entries** only when that call worked; otherwise it shows the error and the entries stay.
- **Why?** beside the buttons that answer an agent's request or Question opens a field for your reason ([ADR 0703](../adr/0703-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md)).
  You never have to give one, and pressing Enter in it answers nothing.
  An agent whose request you deny reads it, unless its session is hosted; otherwise it is only kept with your [decision](../dashboard.md#decisions).
- A **Workspace to approve** entry is an agent's `use_workspace` for a project folder this device has not approved for that workspace ([ADR 0386](../adr/0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md)).
  It names the folder, the workspace and the client that asked; **Approve** does what `istaryo workspace use` does in the folder, **Approve and share** when other workspaces' roots cover it.
  **Decline**, or **×**, forgets the request and changes nothing; running `istaryo workspace use` in the folder clears it too.
  This device's requests are listed whatever workspace is on show.
  While a paired device is linked, its requests appear too, with its name, and only that device can approve or decline them ([ADR 0566](../adr/0566-needs-you-lists-what-waits-on-every-paired-device.md)).
- A **Copy to approve** entry is a [workspace about one subject](../workspaces.md#ask-an-agent-for-a-workspace-about-a-subject) that an agent or Chat prepared ([ADR 0678](../adr/0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md)).
  Untick what does not belong, then **Copy** the rest.
  **Decline**, or **×**, copies nothing.
  One that stopped before the end says why, with **Try again** and **Put away**.
  Copies of a paired laptop appear with its name; decide on them there or in Ranyar.
- A **Change to approve** entry is something an agent asks to change in a [connector](../connectors.md#let-agents-ask-to-change-things), such as a draft in your mail ([ADR 0702](../adr/0702-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md)).
  It shows the connector and its account, the tool, and all that would be sent.
  **Approve this once** makes that change, once; **Decline**, or **×**, makes none, and unanswered it is refused after an hour.
  It is listed among the first, with the agents that wait for an answer, whatever workspace is on show, and Mend never decides it.
  Decide in the dashboard of the computer whose agent asks, or in Ranyar.
- With Mend and **Decides for you** on, an entry that has waited 30 minutes is offered to Mend, which settles it or leaves it with you ([Deciding for you](../tasks.md#deciding-for-you)).
  The tab then has three lists: **For you**, **Mend looks first** and **Settled by Mend**, each with its count and its own address (`?show=looking`, `?show=settled`).
  Without Mend it is the one list.
- **Why you**, under an entry's reason, says what it needs from you, in Mend's words or by the rule that keeps it yours ([ADR 0497](../adr/0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md)).
- The number on the tab, the tray and the floating button leaves out what Mend looks at first, for at most a day.
- **Settled by Mend** lists each decision with its reason and what it changed, twenty a page.
  **Change** gives a question another answer, undoes the decision, makes the task yours, or turns what you want instead of finished work into a new task.
- A **Mend digest** sums up one ended day of this device's Mend log: its mendings, its repairs and decisions, done or refused, each decision Mend made, its other first entries and the Tasks Mend filed ([ADR 0315](../adr/0315-the-person-reads-what-mend-did-in-the-mend-log-and-one-digest-a-day.md)).
  **See or change its decisions** opens **Settled by Mend**. Its title and **Open the Mend log** open the [Mend](mend.md) tab in the advanced dashboard; dismissing it reads it, and it does not come back.
- The simple dashboard has the tab too.
  In the desktop app, the tray's and the floating button's count opens it.
- When the list cannot be read, or takes longer than 30 seconds, the tab and Home's preview say why with **Retry**, and try again every 15 seconds.
  Reading it never reaches the network: whether a blocker's work is in a task's base is checked against this device's refs, with one git call per project for its branches and each commit checked once until the base moves.
