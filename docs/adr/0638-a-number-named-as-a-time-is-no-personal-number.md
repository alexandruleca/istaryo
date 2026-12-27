---
title: ADR 0638 — A number named as a time is no personal number
description: Thirteen digits that pass as a Romanian CNP stay when the name before them, or the unit after them, says they are a time in milliseconds.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0635](0635-romanian-personal-numbers-are-redacted.md) — which numbers without the name `CNP` are hidden, and how often a timestamp is
- Related: [docs/redaction.md](../redaction.md#what-the-rules-find)

## Context

ADR 0635 says a millisecond timestamp seldom looks like a CNP. That is true of a year as a whole and wrong on some days.
Digits 4 to 7 of such a timestamp must read as a month and a day. That happens for about 13 days in every 116: 16 to 28 January 2027, then in May, in September and at the end of December.
In those days about 3% of all timestamps also pass the check digit, against 0.4% over 2027. Logs, tool results and API replies kept in memories would lose them.

In 1.4 GB of local agent transcripts, nearly all of the 3,858 millisecond timestamps stand right after a name such as `timestamp`, `startTime`, `sentAtMs` or `created_at`.

## Decision

A 13-digit number without the name `CNP` stays when either is true:

- **It is named as a time.** The name before it ends in `timestamp`, `epoch` or `millis`, ends in `At`, `Time`, `Ms` or `Ts` (or `_at`, `_time`, `_ms`, `_ts`), or is one of a few whole words, such as `time`, `mtime`, `created` or `expires`. A sign such as `:`, `=`, `(` or `>` stands between them.
- **It is measured as one.** ` ms`, ` milli…` or `/ 1000` follows it.

After the name `CNP`, any 13 digits are hidden, as before.
Names that mean something else next to a person do not count: `date` (Romanian for *data*), `MS` (the county of Mureș) and words that only end in the same letters, such as `victime`.

## Rejected alternatives

- **Leave numbers near today's date.** Two devices, or two days, would then disagree about the same text, and people born on those days in 1980 would be exposed.
- **Require a name near every CNP.** Tables and forms give the number in a column of its own (ADR 0635).
- **Check the county code.** It would halve the false hits. Published lists of the codes disagree, and a code missing from ours would leave a person's number in the clear.
- **Take several close numbers for a log.** A number next to its own corrected version looks the same.

## Consequences

- A timestamp with no name, for example at the start of a log line or in a file name, is still hidden in about 3% of cases on those days.
- A CNP written after a name for a time stays in the clear. Nothing found so far writes one there.
- Text that is already redacted stays so.

## Invalidation conditions

- If a real CNP is found under a name for a time, drop that name.
- If unnamed timestamps are missed in practice, look at the whole line for more evidence.

## Validation

On 2026-12-27, on Linux: `tests/test_redaction.py` with 17 named or measured times that stay and 14 places that stay hidden.
Of 60,000 random timestamps between 16 and 28 January 2027, 3.0% were hidden without a name and none after `"timestamp":`. Over all of 2027 it was 0.4% and none.
