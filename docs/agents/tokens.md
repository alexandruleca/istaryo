---
title: Agents Tokens
---

**Tokens** shows the tokens your agents used on this device and its linked devices, in the advanced dashboard.
It reads `/api/agents/tokens`, which counts each device's use per local day, client and model, and each device's output rate over its working agents for the last 15 minutes ([Token use](live.md#token-use), [ADR 0569](../adr/0569-devices-keep-daily-token-use-and-share-it-over-the-live-link.md)).
[`tokens/view.tsx`](../../imprint/ui/src/components/agents/tokens/view.tsx) draws it, and Ranyar's **Tokens** page draws the same view from your paired devices' live reports ([Ranyar](../android.md#page-by-page)).

- Three tiles open the tab:
  - **Today** shows today's tokens, then the new input, cached input and output, and the share of input read from the cache.
  - **Last 7 days** shows the same figures for the last 7 days, today included.
  - **Live rate** shows the output tokens per second summed over the agents working now on every device, the average per working agent, and a line for the last 15 minutes.
    Hover the line to read any minute.
- **Tokens per day** has a column for each of the last 30 days, stacked by client.
  Claude Code, Codex, Cursor, Grok and OpenCode keep the same color on every chart, and any other client is counted as **Other**.
  A hosted session's tokens count with its client.
  Hover or tap a column for that day's figures, or focus the chart and use the arrow keys.
  **Show the numbers** opens every day as a table.
- **By device** lists the last 7 days for each device: total, new, cached and output tokens, and the output rate now.
  A linked device that is offline, or whose last report is more than 30 seconds old, is marked offline with its last report time.
  Its last known days still count in the totals, but it adds nothing to the live rate.
  A device on an older release sends no token numbers and shows none.
- **By client** lists the last 7 days for each client, with the share of its input read from the cache.
- **Top models** lists the eight models that used the most tokens in the last 7 days, with their output.
- **What it was for** lists this device's last 7 days in the workspace on show by Task, with what belongs to no Task as **Unassigned** and why ([a Task's tokens](../tasks.md#tokens-of-a-task)).
  The Tasks and the unassigned rows add up to the total.
  It includes sub-agents, which the figures above leave out, so the two differ.
  Each row has an [estimate at API prices](#at-api-prices).
- Counts show short, such as 12.3k and 4.1M; hover one for the exact number.
- The tab reads the numbers again every 15 seconds while it is open.
  With nothing counted yet, it says how token use appears and lists the devices.
- **Home** has a **Tokens** card in the advanced dashboard: today's tokens on every device, the live rate and a column for each of the last 7 days.
  It opens this tab, and it does not show until something has been counted.
- The simple dashboard has neither the tab nor the card.

## At API prices

A Task's drawer, **What it was for** and History show what the tokens would cost at the providers' API prices ([ADR 0662](../adr/0662-token-cost-is-an-estimate-from-a-dated-table-of-api-prices.md)).

- It is an estimate and not a bill.
  A subscription is not paid by the token; when the client reports one, as Codex does, the note names it.
- The note first says how much of the tokens has a price, then the amount, then what has none and why.
  An amount that covers a part reads **from $4.80**, and a dash means that none of it has a price.
- The prices come from a table in the release, [`token_prices.py`](../../imprint/token_prices.py), with the day it was read and its sources.
  It has Anthropic's, OpenAI's and xAI's models, with new input, cache reads, both kinds of cache write and output apart.
- These have no price: a model whose price is not confirmed, or that was reached through another cloud; a request that was not served the standard way; a cache write whose kind the client does not say; and thinking that Grok and OpenCode count apart.
- The amount is worked out when it is shown, so a release with new prices changes past amounts and no recorded tokens.
- A Task can have a [budget](../tasks.md#budget-of-a-task) in tokens or in these dollars.
