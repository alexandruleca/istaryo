---
title: Install Istaryo and connect your agents
description: Install the app on a Mac or a Windows computer and check that Claude Code, Codex, Cursor and your other AI agents use it.
---

You get the Istaryo app on your computer, with your AI agents sharing one memory and one Board.
It takes a few minutes, and Istaryo asks for no account.

![Connected agents in Settings: Claude Code, Codex and Cursor say Connected, and each other agent has a Connect button](../../site/src/assets/shots/connected-agents.png)

## Steps

1. Open the [download page](https://istaryo.com/download/) and download the installer for your computer: Windows, or a Mac with Apple silicon and macOS 14 or later.
2. Open the file and follow the installer.
   It downloads the rest of Istaryo, so stay connected to the internet.
   On a Mac it asks for your password.
   On Windows, if your agents run inside WSL, tick them under **Connect clients in WSL**.
3. Open **Istaryo** from Launchpad on a Mac, or from the Start menu on Windows.
   On a Mac, the first start finishes the setup in a progress window, and needs the internet too.
4. In the welcome, choose **Simple** or **Advanced**.
   Simple shows the everyday pages in plain words, and you can switch at any time at the top of the window.
5. Open the gear at the top right and choose **Settings**.
   In Simple, go to **App** and choose **Manage connected agents**.
   In Advanced, choose **Connected agents** in the list of sections.
6. Read the list.
   Setup has already connected the agents it found, and they say **Connected**.
   For one you installed later, press **Connect**.
   That connects agents on Windows itself or on your Mac.
   For one inside WSL, choose **WSL profiles** in the list of sections, press **Check distributions**, then **Enroll** beside the agent.
7. Close and reopen any agent that was running, so that it picks Istaryo up.
8. If you use Codex in a terminal, open it there and choose **Trust all and continue** when it says **Hooks need review**.
   Istaryo's hooks bring Codex's permission requests to **Needs you**, and Codex runs none of them until you trust them.
   To see what you trust first, choose **Review hooks**.
   Codex asks again when an update changes them.

To see it work, ask an agent "What do you remember about this project?".
It has more to say once you have [added a folder or a document](add-to-memory.md) or worked with it for a while.

## If it does not work

- **Your computer warns about the installer.**
  On Windows, choose **More info**, then **Run anyway**.
  On a Mac, open System Settings, go to **Privacy & Security** and choose **Open Anyway**.
  Do this only for a file you downloaded from the page above.
- **Istaryo does not finish starting.**
  Choose **Try again** on the startup screen.
  **View startup log** shows what went wrong.
- **A row says Still not connected.**
  The line under it says why, most often because that agent is not installed for you on this computer.
  Install it, open it once, then press **Connect** again.
  If you installed it inside WSL, **Connect** does not reach it: use **Enroll** under **WSL profiles**, as in step 6.
- **A row says Could not connect.**
  The reason follows, such as a settings file that cannot be written.
  The other agents are not affected.
- **Codex says Connected, but its permission requests never reach Needs you.**
  **Connected** means that Istaryo is in Codex's settings, not that you trusted its hooks.
  Close Codex, open it again in its terminal and trust them, as in step 8: it asks at each start until you do.
- **You use Linux.**
  The Linux download is an archive that is set up from a terminal; [Installation](../installation.md#quick-install) has the steps.
  On Linux with an Intel or AMD processor, the app then works as these guides describe.
  On Linux with an Arm processor, Echo's voice is not available: the Voice page says **Echo isn't available on this computer**, and it does not offer **Download & set up Echo**.
  You can still [ask Echo in writing](talk-to-echo.md); the voice and Listen Echo steps of that guide do not apply.
  Recording what a Linux computer plays is not confirmed yet.

## More

[Installation](../installation.md) covers updates, removal and the agents in detail, and [Settings](../dashboard.md#settings) describes the Connected agents list.
