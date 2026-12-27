---
title: ADR 0635 — Romanian personal numbers are redacted
description: The always-on rules also replace a Romanian CNP, recognised by its date and check digit or by the name before it, in everything Istaryo stores and in prompts to background models.
---

- Status: Amended
- Date: 2026-12-27
- Amended by: [ADR 0643](0643-a-number-named-as-a-time-is-no-personal-number.md) — which numbers without the name `CNP` are hidden, and how often a timestamp is
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [docs/redaction.md](../redaction.md#what-the-rules-find)

## Context

ADR 0060 redacts credentials and keeps names, addresses and dates, because they are what memories are for.
A conversation about filling in a form was learned, and the personal numbers in it were stored in the clear.
A CNP is not useful in a memory. It is fixed for life, it encodes sex, birth date and county, and it is asked for as proof of identity. A search can hand it to a remote model.

## Decision

`redaction.rule_spans` gets one more rule, always on, with the kind `cnp`:

- **Alone:** 13 digits with a possible month and day and the right check digit. The number is no part of a word, a longer number or a decimal. The `n` of an escaped newline in a JSON string does not count as a word.
- **After the name `CNP`:** any 13 digits, also mistyped, or spaced with single spaces, dots or dashes.

Memories stored before are cleaned with `istaryo scrub --apply`, as for any new rule.

## Rejected alternatives

- **Any 13 digits.** Millisecond timestamps, barcodes and the decimals of coordinates have as many.
- **Only after the name.** Tables and forms give the number in a column of its own.
- **A setting.** The other rules have none, and devices that share a workspace would disagree about the content.
- **OpenAI Privacy Filter.** It adds about 945 MB and seconds per chunk, and nothing here shows that it knows this format.
- **Personal numbers of other countries.** Nobody asked, and each needs its own check to stay precise.

## Consequences

- About one in eleven other 13-digit numbers that hold a possible date passes the check digit and is hidden too. A millisecond timestamp seldom holds one.
- A mistyped number without its name stays.
- A picture or an original file is not changed, and neither is the client's own transcript.

## Invalidation conditions

- If a number a person needs is hidden more than rarely, require a name nearby.
- If people ask for other countries' numbers, give the rules one table of formats with their checks.

## Validation

On 2026-12-26, `tests/test_redaction.py`: numbers built in the test, alone, named, spaced and mistyped, and numbers that must stay.
Over about 8,000 stored fragments of one installation, the check matched only real personal numbers, and once the decimals of a coordinate, which the rule now leaves alone.
