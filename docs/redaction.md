---
title: Secret redaction
description: How Istaryo replaces credentials with placeholders before memories and facts are stored or synced and before text is sent to background models, the opt-in Privacy Filter model, and istaryo scrub, whose result reaches every synced device.
---

Istaryo replaces credentials, payment card and bank account numbers and Romanian personal numbers with placeholders before text is stored, embedded or synced, and before it is sent to a model for tagging or session summaries. A secret becomes `[REDACTED:<kind>:<length>]`, for example `export OPENAI_API_KEY=[REDACTED:openai-key:164]`. The length is that of the text it replaced. Neither the value nor a hash of it is kept. [ADR 0060](adr/0060-redact-secrets-before-memories-are-stored.md) records the design and its trade-offs.

## Where it applies

Every write passes through one redaction step before the memory's ID and embedding are computed:

- `istaryo ingest`, `refresh`, `learn` (conversations, auto-memory files, desktop exports), `ingest-url`, `refresh-urls`;
- the MCP `store`, `ingest_url`, `ingest_content` and `kg_edit` tools, and the dashboard chat's tools;
- session summaries and their facts, browser captures;
- the searchable copy of a [Note](notes.md);
- sync imports, live or from a snapshot bundle, whatever the sending device did.

A synced record that redaction changes is stored under the ID of its redacted content, and its vector is computed again from the redacted text; the sender's vector encoded the secret. Records redaction leaves unchanged keep the sender's ID and vector.

The same step keeps one version of each memory: the most redacted one (see [Scrubs reach every device](#scrubs-reach-every-device)).

Complete source snapshots are redacted before splitting into spans. Export/import and `scrub` also apply the current policy to snapshot text and extracted metadata. Existing stricter chunk redactions carry into the full source. A chunk's `[path]` prefix is derived from the source's path, not read from the source, so redaction leaves it as it is: the path is stored as-is in the source fields anyway, and a prefix the Privacy Filter marked while reading a single chunk would no longer match its source. See [source memory](source-memory.md) and [ADR 0081](adr/0081-verifiable-redacted-source-snapshots.md).

## Text sent to models

The opt-in LLM tagger (`tagger.llm`) and the session summarizer (`summarizer.enabled`) redact their whole prompt before it reaches any provider: Anthropic, OpenAI, Gemini, Ollama, vLLM, a [model connection](configuration.md#model-connections) or the local model. With Privacy Filter on, it runs on the prompt too. Tags, types and summaries are therefore derived from redacted text, and no secret fragment can come back as a stored tag.

The local model reads a [Note](notes.md#the-local-model) with its secrets hidden too.

Two paths send text unchanged:

- **Recall's local planning.** Its evidence is already-redacted memory, and its model runs on this computer.
- **Dashboard Chat, and Echo when it uses the same model.**
  What you type or say goes to the provider or connection you chose, as you put it.
  The provider receives memories as stored, so older memories may still contain secrets until you [scrub](#data-stored-before-istaryo-scrub) them.
  New memories pass through the usual redaction step.
  Chat redacts both the input and the output of the running summary of a long conversation ([ADR 0141](adr/0141-chat-summarizes-what-no-longer-fits-and-can-look-back.md)).

When [a Chat message has attachments](adr/0570-chat-keeps-attachments-with-the-message.md), Chat redacts the text files, the extracted document text and the files' names before the model or a history lookup sees them.
Names and document text are redacted as given, before Chat makes a name safe or shortens either, so a cut can't leave part of a secret that no rule recognizes.
What you typed still goes as written.
The original files stay on disk with the chat until deletion and can contain secrets.
The chat keeps, shows and downloads a file under its redacted name, and stores the extracted text of a document redacted.
Files attached before this order was introduced keep the name and text saved then.
Chat cannot redact pixels.
It sends pictures unchanged only to the person's selected remote model, with just their names in summaries and history searches.
Chat never indexes the pictures or puts them in memory.

Files sent [with a message to a hosted session](agents/hosted-cursor.md#images-and-files) are handled the same way ([ADR 0596](adr/0596-a-hosted-session-takes-images-and-files-with-a-message.md)).
The text of files and documents, and every file name, is redacted before the agent gets it, and before a long text or name is shortened; what you typed goes as written.
Pictures go unchanged to the agent you sent them to, when its client takes images, and to nothing else: the conversation's record, memory and a Task's copy hold only their names.
When an agent refuses a message and quotes a picture in its reason, Istaryo takes the picture data out before recording it.
The original files stay on disk and can contain secrets until 30 days after the session ended.

Files sent [with a message to a session started in a terminal](agents/live.md) are written to disk for the agent to open ([ADR 0601](adr/0601-a-session-in-a-terminal-gets-a-messages-files-as-paths.md)).
Text files, the text read from documents, and every file name are redacted before they are written, and Istaryo does not keep the files as you sent them.
Pictures are written unchanged.

A Note's own words, secrets included, stay in `person_notes.sqlite3` on their device, which only their dashboard reads ([ADR 0441](adr/0441-notes-are-the-persons-documents-with-a-redacted-searchable-copy.md)).
`istaryo scrub` does not change them.

Whole secret files (`.env*`, SSH keys, `.key`/`.p12`/`.pfx`) are still skipped by ingest, as before.

## What the rules find

Deterministic rules always run. They aim at credentials in known formats or named by the text around them, account numbers and Romanian personal numbers, and avoid ordinary code: git SHAs, UUIDs, lockfile hashes and base64 data are left alone.

| Kind | Matches |
| --- | --- |
| `private-key` | PEM private key blocks (RSA, EC, OpenSSH, PGP, PKCS#8), including blocks cut by a chunk boundary and keys inside JSON strings |
| `aws-access-key` | AWS access key IDs |
| `github-token` | GitHub personal, OAuth, app and fine-grained tokens |
| `gitlab-token` | GitLab personal, deploy, runner, pipeline and other tokens |
| `openai-key`, `anthropic-key`, `huggingface-token` | API keys of those services |
| `slack-token`, `slack-webhook` | Slack bot/user/app tokens and incoming-webhook URLs |
| `stripe-key` | Stripe secret, restricted and webhook-signing keys (publishable keys are not secret) |
| `google-api-key`, `google-oauth-secret` | Google API keys and OAuth client secrets |
| `npm-token`, `pypi-token`, `sendgrid-key` | Package registry and SendGrid tokens |
| `atlassian-token`, `grafana-token`, `vault-token`, `newrelic-key` | API tokens of those services |
| `jwt` | Signed JSON Web Tokens |
| `password` | The password in `scheme://user:password@host`, and a literal that is not a single plain word, assigned to a password-named key or named as a password by its place: an XML element, `--password`, `curl -u`, `mysql -p`, `sshpass`, SQL's `IDENTIFIED BY`, a sentence such as "the password for root is …" ([ADR 0679](adr/0679-more-kinds-of-secrets-are-redacted.md)) |
| `password-hash` | bcrypt, Argon2, crypt and PBKDF2 hashes of passwords |
| `secret` | A long, random literal (letters and digits, 12+ characters) assigned to a key named like `secret`, `token`, `api_key`, `client_secret`, `access_key`, `license_key`, or the signature in a signed link |
| `cookie` | A long, random value in a `Cookie` or `Set-Cookie` header |
| `basic-auth`, `bearer-token` | `Authorization: Basic` credentials, a container registry's `auth`, and long random bearer tokens |
| `card-number`, `card-code` | A payment card number with the right check digit: of Visa, Mastercard or American Express anywhere, of any network after a name such as `card number`; and the card code after a name such as `CVV` |
| `iban` | A bank account number (IBAN) with its country's length and the right check digits |
| `cnp` | A Romanian personal number (CNP): 13 digits with a possible birth date and the right check digit, or any 13 digits right after the name `CNP`, also spaced ([ADR 0635](adr/0635-romanian-personal-numbers-are-redacted.md)). A number named or measured as a time, such as `"timestamp": …` or `… ms`, stays ([ADR 0643](adr/0643-a-number-named-as-a-time-is-no-personal-number.md)) |

A credential-named key followed by a reference instead of a value, such as `password = os.environ["DB_PASSWORD"]`, `token: ${{ secrets.GITHUB_TOKEN }}` or `api_key: <your key>`, is not redacted. Several token formats follow [gitleaks](https://github.com/gitleaks/gitleaks)' rules (MIT).

A token in one of the formats above starts with a prefix of its own, so it is found inside words too: glued to the text before or after it, as in a file name like `backup-ghp_….txt`, `notes_sk-proj-…` or `keyAKIA…`.
Some prefixes also occur inside ordinary words, such as `sk-` in `task-` and `ghs_` in `laughs_`.
For these ambiguous prefixes after a letter or underscore, the rules leave ordinary identifiers alone when the rest reads as words in camel case, with dashes or underscores, or with short version numbers.
For example, `flask-admin-dashboard-configuration` and `risk_test_processPaymentV2` stay as they are.
Tokens can consist entirely of letters. A GitHub personal token starting with `ghp_` is still redacted even when its body has no digits.
The `password`, `secret`, `cookie`, `basic-auth` and `bearer-token` rules look for the name or place of a credential rather than a prefix, and keep their boundaries.

## Privacy Filter (opt-in)

```bash
istaryo config set redact.privacy_filter true
```

The setting is also on the dashboard's Settings page, under Redaction. It adds [OpenAI Privacy Filter](https://huggingface.co/openai/privacy-filter), an Apache-2.0 token-classification model, after the rules. Istaryo redacts only its `secret` (kind `secret`) and `account_number` (kind `account-number`) categories. Names, emails, addresses, phone numbers, dates and URLs stay, because they are useful memory content.

- The first write after enabling it downloads the pinned q4 ONNX export: 917 MB of weights plus a 28 MB tokenizer, into `data/models/privacy-filter/`. Every file is checked against a pinned SHA-256. A gated download uses `huggingface.token` like the embedding model. Releases before [ADR 0122](adr/0122-the-sending-device-filters-on-its-gpu.md) used the q4f16 export (809 MB); its files stay in that folder and can be deleted.
- It runs with ONNX Runtime on the CPU with `model.threads` threads (by default half the logical CPUs). On an i9-13900HX with 4 threads it takes about 2 s for a 1,000-character chunk and 5.5–6 s for a 4,000-character one, and adds about 1.4 GB of memory.
- It runs on a GPU where setup installed ONNX Runtime's build for it: CUDA on NVIDIA (Linux and Windows x64), MIGraphX on AMD with ROCm (Linux x64), DirectML on Windows; Apple silicon's standard build includes Core ML ([installation](installation.md#privacy-filter-on-a-gpu)). The first time the model loads on such a device it labels a few fixed texts on the GPU and on the CPU, and keeps the GPU only when the labels are identical and the GPU is at least 1.5 times faster; some providers run only part of the model and hand the rest to the CPU, which can be slower. The verdict is kept in `data/models/privacy-filter/<revision>/providers.json`, per model, provider and ONNX Runtime version; delete the file to check again. A GPU that fails later falls back to the CPU until the process restarts. OCR and audio stay on the CPU. Long-running processes, such as the MCP server and the dashboard, keep the model loaded after their first write. Ingest and learn become noticeably slower. Each new process verifies and loads the model once, which takes a few seconds; the Stop hook pays that on every run.
- If it is enabled and cannot download, verify, load or run, the write fails with an error naming the setting, and nothing is stored. Istaryo never stores text less redacted than you chose. Fix the download, or turn the setting off: `istaryo config set redact.privacy_filter false`.
- The model reads context, so it catches credentials the rules cannot name. It can also mark a hash or an identifier as a secret: in Istaryo's tests it marked a UUID and a SHA-256 digest that the rules leave alone. On ordinary code it rarely marks anything.
- Devices that share a workspace may differ: a device with it on wins (see below).
- A device whose filter runs on a GPU filters the memories it sends to paired devices and marks the ones the filter leaves unchanged. A receiver with the same filter on skips the model for those and still applies the rules ([sync](sync.md#secret-redaction)).

ONNX Runtime, which runs the filter, has telemetry of its own that contacts Microsoft as the library loads.
Istaryo turns it off in each of its processes with `ORT_DISABLE_TELEMETRY=1`.

## Data stored before: `istaryo scrub`

Memories and facts stored before redaction existed, or under fewer rules, keep their secrets until they are scrubbed:

```bash
istaryo scrub                  # count memories and facts with secrets, by kind; changes nothing
istaryo scrub --apply          # redact them; changed memories are embedded again
istaryo scrub --workspace team --apply
```

Releases up to v1.1.0 did not find a token glued to a word, such as `notes-ghp_…` or `xAKIA…`.
Scrub runs today's rules, so its next run finds those too: `istaryo scrub` counts them, and one `istaryo scrub --apply` on any device redacts them everywhere (see [Scrubs reach every device](#scrubs-reach-every-device)).

A scrubbed memory moves to the ID of its redacted content and keeps its project, source, tags, type, timestamps, `tagged_at` and device provenance. Facts are updated in place. The output lists counts and kinds, never values. Scrub takes the queue lock like `retag`; the dashboard offers it under Commands → Maintain, as a dry run unless **Redact them** is on. With Privacy Filter enabled, scrub runs it over every memory, which takes the per-chunk time above for the whole workspace.

`istaryo sync import <bundle>` scrubs the restored workspace automatically, because a snapshot bundle is a raw copy of storage that may predate redaction. It holds the queue lock while it restores and scrubs.

## Scrubs reach every device

Scrub once, on any device. Two memories at the same place (project, source and chunk position) are versions of one memory when one is the other redacted further. Each placeholder records the length of the text it replaced, which is what makes the comparison exact. Every write keeps the most redacted version:

- **A device that receives a further-redacted version** stores it and deletes the version it held. It does not need to scrub.
- **A device that receives, or writes again, a less redacted version of a memory it already holds more redacted** keeps what it has and stores nothing.

So after device A scrubs:

1. Device B receives A's redacted memories at its next sync and drops its own copies.
2. Device C, which has not synced with A, cannot bring the old copies back: B keeps the redacted versions when C sends them.
3. C receives the redacted versions from B and drops its old copies too.

Facts behave the same way: a fact's versions share their creation time.

The same holds when devices redact differently, with Privacy Filter on one of them or a newer release with more rules. The device that redacts more wins on every device its memories reach, including when a looser device re-indexes the same file. Devices with the same release and settings produce the same text and IDs, and sync deduplicates as usual.

In a workspace synced both ways, one scrub is enough. A memory that only one device ever held can be cleaned only by that device. A device on an older release, before versions existed, keeps both copies.

## Limitations

- Each placeholder shows how many characters the secret had. Nothing that could confirm a guess of the secret is stored.
- Source keys and URLs are not redacted; refresh needs them to re-fetch.
- Recall prompts and what you type in dashboard Chat are sent as written; files attached to a Chat message or to a message to an agent session are redacted (see [Text sent to models](#text-sent-to-models)).
- An embedded token with an ambiguous prefix can be mistaken for an identifier when its body also looks like ordinary words.
  Separate it from the preceding word with a space, dot or slash and the identifier check no longer applies.
- A password that neither a name nor its place marks as one, or a token in a format the rules do not know, passes the rules. Privacy Filter narrows that gap, but it is a redaction aid, not a guarantee.
