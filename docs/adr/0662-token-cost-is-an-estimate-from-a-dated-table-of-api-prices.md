---
title: ADR 0662 — Token cost is an estimate from a dated table of API prices
description: Istaryo prices observed tokens from a table in the repository with its sources and date, says how much of them it covers first, and never calls the result a bill.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: this device's recorded uses ([ADR 0661](0661-each-token-use-is-recorded-once-with-the-session-and-task-it-belongs-to.md)); the 30-day totals keep showing tokens only
- Related: [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md) (tokens and context, no prices), [ADR 0569](0569-devices-keep-daily-token-use-and-share-it-over-the-live-link.md)

## Context

A token count says little about cost: at the prices read for this record, a token read from the cache costs a fortieth to a quarter of a new one, and an output token two to eight times as much (T-ewh4m).
Most agents run on subscriptions, which are not paid by the token, and a price list goes out of date without telling.

## Decision

- **The table is `imprint/token_prices.py`, part of a release.** It holds US dollars for a million tokens by provider, model and kind: input, cache read, cache write for 5 minutes, cache write for 1 hour, and output. It names the providers' pages it was read from and the day.
- **Only a price the provider states without doubt is in it.** A model whose pages disagree, or that has none, is left out.
- **Prices are for the standard service.** Fast, priority and regional processing cost otherwise, so a use the client marks as such has no price. A model reached through another cloud has none either.
- **A long prompt has its own rate** where the provider has one, by the size of the request. A record that adds several requests up over that size has none.
- **The kinds of cache write stay apart** in what is recorded. A write whose kind the client does not say has no price. Codex does not say it, so its cache writes have none.
- **Coverage comes first.** Every estimate gives the share of the tokens that has a price, then the amount, then what has none and why. An amount for a part reads "from $4.80".
- **It is named an estimate at API prices, not a bill.** A subscription that the client reports is named as one.
- **It is worked out when shown.** What was observed is never written again, so a new table reprices the past as well.

## Rejected alternatives

- **A price list fetched from the network.** Live asks no server and no model, a third party's list has its own errors, and a price could change under the person without a release to point at.
- **The price nearest to an unknown model's.** It would look like knowledge. The amount is smaller without it, and says so.
- **Taking an unknown cache write as the cheaper kind.** The other costs 1.6 times as much, and the guess would hide in the total.
- **Prices by the day of use.** Providers state today's price, not a history, so the table would hold guesses about the past.

## Consequences

- The table ages. Its date shows with every estimate, and a release has to renew it.
- What was used before a price changed is shown at the later price.
- Models without a price here on 2026-12-27: those the providers' price pages no longer list, such as `gpt-5.2-codex`, `gpt-5.1-codex`, `gpt-5`, `grok-code-fast-1` and `grok-build-0.1`, and every model of other providers.
- Grok and OpenCode count thinking apart without saying whether the output has it, so it counts as not priced.
- Codex names its service only when its settings are written into the session. A faster service that it does not name is priced as the standard one.

## Invalidation conditions

- If a provider publishes prices for its clients' use in a form made to be read by programs, read them at release time instead of by hand.
- If Codex begins to say which kind a cache write is, give OpenAI's models both rates.

## Validation

- `tests/test_token_prices.py`: the date and sources, each kind's rate, what has no price and why, long prompts, a new price that leaves the records as they were, a session with its sub-agents, a subscription.
- `imprint/ui/tests/task-cost.spec.ts` and `history.spec.ts`: coverage before the amount, the words, and a report without any price.
- Every price was compared with the providers' own pages on 2026-12-27. A first table made from web search lacked models and held some that the pages no longer list, so read the pages themselves when renewing it.
- Not run: a comparison with a real invoice.
