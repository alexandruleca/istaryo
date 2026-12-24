---
title: Hand off your first Task
description: Write a Task on the Board, let an AI agent do it, and check the result.
---

The Board holds the work your AI agents share.
You write what you want and how anyone can tell it is finished; an agent takes it, reports as it goes and brings it back for a check.

![The Board, with Tasks in Backlog, Ready, In progress and Review, and the agents Ada and Cy at work on two of them](../../site/src/assets/shots/board.png)

## Steps

1. Open **Forge** at the top of the window and choose **Board**.
2. Press **New task**.
3. Fill in the **Title**, and in **Project** the project it belongs to.
   Choose one that an agent of yours has already worked in, so that Istaryo knows its folder.
4. Under **Description**, say what you want and why.
5. Under **Acceptance criteria**, write one per line how anyone can tell it is finished, such as "The upload resumes where it stopped".
6. Tick **Ready for agents** and press **Create task**.
7. Get an agent to take it, in one of two ways:
   - Open your agent in that project and ask it to "take the next Task from the Board".
   - Let Istaryo start one: in the **Dispatcher** strip above the columns, switch on **Work**, and **Review** to have another agent check the result.
     Both are off until you switch them on, and the agents they start use your own plan with that AI company.
     This needs a project folder that Git keeps track of, because each agent works on a copy of its own.
     If you are not sure, ask your agent "Is this folder a Git repository? If not, make it one and save a first version."
8. Follow the card from **Ready** to **In progress** and **Review**.
   Click it to read what the agent reports.
9. With **Review** switched on, another agent checks the finished work.
   The card then goes to **Done** by itself, or back to **Ready** with what is missing, and you have nothing to do.
   With it off, the card waits in **Review** for you: look at the result.
   If it is right, set **Status** to **Done**.
   If not, write what is missing under **Comments**, press **Send**, and set **Status** back to **Ready**.

The Dispatcher starts one agent at a time, and ten a day.
To change that, press **More** on the strip, then **Limits**.
**Land**, also off, merges reviewed work into the project for you; until you switch it on, finished work waits on a branch of its own.

## If it does not work

- **Create task stays grey.**
  With **Ready for agents** ticked, the Task needs at least one line under **Acceptance criteria**.
  It always needs a **Title** and a **Project**.
- **Nobody takes the Task.**
  Press **More** on the Dispatcher strip: **Needs a look** says what stands in the way.
  If it says that the folder is not in a Git repository, open an agent there and ask it to make the folder one, as in step 7.
  The button there with the names of your agents says which ones this computer can start, and why another cannot.
- **The agent asks you something.**
  Its question waits under **Needs you**: see [Follow your agents and answer them](answer-your-agents.md).
- **There is no Board.**
  In the simple dashboard, open **Settings**, go to **Forge** and turn on **Board work on this device**.

## More

[Board](../agents/board.md) describes the page, [the Board](../tasks.md) how Tasks and claims work, and [Dispatcher roles](../dispatcher/roles.md) what each switch does.
