---
title: ADR 0634 — A learner does only the work of what is new
description: Learning a conversation again tags and embeds only the exchanges not stored yet and finds the others with a few lookups; the wait after a reply is a setting, and the Stop hook's learner runs below normal priority.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0077](0077-stop-hook-hands-turns-to-one-waiting-learner.md) — the settle period is a setting, and the learner runs at a lower priority
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0081](0081-verifiable-redacted-source-snapshots.md) (a complete source is replaced at once), [docs/queue.md](../queue.md)

## Context

ADR 0077 counted the cost of a run as starting Python and loading the model, because reading a conversation took 0.15 s.
A person who returns to the same few conversations for months has transcripts of 100 to 340 MB. After every reply the learner used a processor core for 80 to 100 s, with nothing new to store. A profile of two of them gave the reasons:

- The type and tags of every exchange were computed, 226 long ones in 57 s and 2,327 short ones in 38 s, and then dropped for those already stored.
- On the CPU chunks are stored one at a time, so each stored one cost a lookup of its own: 25 s for 2,327.
- Checking that the chunks rebuild the source copied the text gathered so far for each chunk: 15 s.

With new exchanges to embed, the learner then used half of the logical processors at normal priority, and the person noticed.

## Decision

- `vectorstore.replace_source` takes `describe`, which gives the type and tags of one redacted chunk. It is asked only for chunks not stored yet.
- With a `batch_size`, `replace_source` first asks for all chunk IDs at once. Stored chunks pass in groups of 256, and only the others in small batches.
- `source_memory.reconstruct` keeps the end of the text, where the next slice can overlap, and joins the whole once.
- `learn.settle_seconds` (0 to 3600) is how long the learner waits after a reply. The default stays 60.
- The Stop hook's learner lowers its priority: below normal on Windows, `nice` 10 elsewhere. Qdrant, which a learner may start, never inherits it: on Windows it is started at normal priority, and elsewhere the learner stays as it is when no server runs yet.

## Rejected alternatives

- **Read only what a transcript gained.** The snapshot is the complete source (ADR 0081), and clients rewrite transcripts. An offset would have to prove that nothing before it changed, for a gain that is small once the tags are gone.
- **A longer wait for everyone.** With short conversations a run is cheap, and another session may need the last turn soon.
- **Windows' background mode, as upkeep uses.** It also limits the memory of a process that holds a model.
- **Fewer threads for embedding.** `model.threads` already sets them, and the work would only take longer.

## Consequences

- Types and tags of new exchanges come from the redacted text, as those of the LLM tagger do.
- A turn can be searched only after the wait. When the computer is switched off during it, the turn is learned after the conversation's next reply.
- The other callers of `replace_source` still tag every chunk; they skip unchanged files before that.
- The whole transcript is still read, prepared and redacted each time.

## Invalidation conditions

- If reading and redacting a transcript becomes the larger part, look at learning only its end again.
- If learners of many conversations wait at once and hold noticeable memory, let one process wait for all.

## Validation

On 2026-12-26: `tests/test_source_snapshots.py` compares the new `reconstruct` with a plain one on random slices and checks which chunks are described and how many lookups a second run makes. `tests/test_session_learn.py` checks the setting and the priority.
Not measured yet on the transcripts above.
