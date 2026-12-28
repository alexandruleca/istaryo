---
title: ADR 0679 — More kinds of secrets are redacted
description: The always-on rules also hide credentials named by an option, a header, a command or a sentence, password hashes, and payment card and bank account numbers with the right check digits.
---

- Status: Accepted
- Date: 2026-12-28
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0635](0635-romanian-personal-numbers-are-redacted.md), [docs/redaction.md](../redaction.md#what-the-rules-find)

## Context

ADR 0060 finds a password or a key by its format, or by the name it is assigned to with `=` or `:`.
Configuration files, command lines and logs also write credentials in other ways, and account numbers have formats of their own.
None of these values is useful in a memory, and a search can hand it to a remote model.

## Decision

`redaction.rule_spans` finds more, always on:

- **By name:** more key names (`DB_PASS`, `parola`, `license_key`, `app_key`), values of up to 8,192 characters, and values in XML, in `name`/`value` pairs, in PHP's `define`, after `--password` and in JSON inside a JSON string.
- **By place:** the password in common command lines, SQL statements and Oracle connection strings, in a sentence such as "the password for root is …", in cookies, signed links and a registry's `auth`.
- **By format:** Atlassian, Grafana, Vault and New Relic tokens, password hashes (bcrypt, Argon2, crypt, PBKDF2), and a private key in base64 once more. The new kinds are `atlassian-token`, `grafana-token`, `vault-token`, `newrelic-key`, `password-hash` and `cookie`.
- **Account numbers:** the kinds `card-number`, `card-code` and `iban`. A card number must pass the Luhn check. Without a name it also needs the length and first digits of Visa, Mastercard or American Express; after a name such as `card number` or `PAN`, 13 to 19 digits are enough. An IBAN needs its country's length and check digits. A card code is hidden only after its name.

A value found by its place must look like a password or a random token, as ADR 0060 asks of an assigned one. In a sentence it needs digits, lowercase letters, and capitals or signs, and stands right after "is", "este", "=" or ":".
The name of a method, such as Argon2id, stays, and so do code that computes a cookie's value and a variable such as `shadowPass` that another one is assigned to.

Memories stored before are cleaned with `istaryo scrub --apply`, as for any new rule.

## Rejected alternatives

- **OpenAI Privacy Filter for these.** It is opt-in, adds about 945 MB and seconds per chunk, and marks hashes and identifiers too.
- **Any 13 to 19 digits that pass the Luhn check.** One in ten numbers does: order numbers, message IDs and times in microseconds.
- **A standalone `pass:`.** Test output prints it before a test's name.
- **Any word with digits and capitals after "password" in a sentence.** It hid Argon2id, OAuth2Client and LoginV2Form in ordinary notes, and what is redacted cannot be brought back.
- **A setting for account numbers.** The other rules have none, and devices that share a workspace would disagree about the content.

## Consequences

- About one in ten other 16-digit numbers that begin like a card is hidden too, unless it is named as a time.
- Test card numbers and example IBANs in documentation and tests are hidden, since they pass the same checks.
- The rules take about 1.4 times as long as before. Over 2,892 files of this repository that is 5 ms more per file, little next to embedding them.
- A password that is one plain word stays when nothing but a sentence names it.

## Invalidation conditions

- If numbers people need are hidden more than rarely, then require a name before every card number.
- If a rule by place hides ordinary text more than rarely, then drop that rule and keep the others.

## Validation

On 2026-12-28, on Windows 11 with Python 3.12, `tests/test_redaction.py`: each form with a synthetic secret, forms that must stay, a second redaction that changes nothing, and long hostile texts for each new rule within the time limit.
The whole Python suite on Linux, in one tree with other changes. Over the files of this repository, the new rules mark only example values in tests and evaluation tasks.
Over 24,000 files of public packages (166 MB) they first marked 190 more places than before, among them translations, minified code and render passes. With the limits above, 9,000 of those files show two outside of translations and tests of IBANs, both in code.
