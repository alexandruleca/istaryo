---
title: ADR 0509 — The measured relevance cut-off holds for the shipped checkpoint on MLX too
description: A Mac that embeds with the shipped Qwen3-Embedding-0.6B checkpoint on MLX gets ADR 0364's cut-off, similarity 0.475 or lexical score 2, as llama.cpp does, because on ADR 0364's evaluation the two runtimes give one similarity scale once MLX reads its vector at the checkpoint's own end token; a provisional vector keeps the earlier rule.
---

- Status: Accepted
- Date: 2026-12-19
- Amends: [ADR 0364](0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md) — which vectors the cut-off holds for
- Related: [ADR 0404](0404-apple-silicon-models-run-on-mlx.md) (embeddings on MLX on Apple Silicon), [ADR 0437](0437-synced-memories-of-the-other-embedding-runtime-keep-their-vector-until-upkeep-re-embeds-them.md) (provisional vectors of the other runtime), [docs/embeddings.md](../embeddings.md#apple-silicon-upgrades), [docs/mcp.md](../mcp.md)

## Context

ADR 0364 limited its cut-off to the vectors it was measured on, Qwen3-Embedding-0.6B Q8_0 on llama.cpp, and `config.shipped_embedding()` recognised them by `model.name` and `model.file`.
Since [ADR 0404](0404-apple-silicon-models-run-on-mlx.md) an Apple Silicon Mac embeds with the same checkpoint's weights on MLX (`mlx_runtime.EMBEDDING`, `Qwen/Qwen3-Embedding-0.6B` at revision 97b0c614), so its `model.name` names another repository and its `model.file` is empty.
Every Mac on default settings therefore got the old rule, similarity 0.2 or any shared word, and showed weak matches that Windows and Linux hide (T-nd7ys, found when the macOS CI job failed on `test_search_without_embeddings`).

ADR 0364 rejected one cut-off for every model because each model has its own scale, so whether MLX shares the GGUF's scale was measured rather than assumed.
The 11,135 texts of ADR 0364's evaluation (memory lifecycle, dataset `lifecycle-v2`, LongMemEval-S distractors, sizes 0, 1,000 and 10,000) were embedded on one M3 Mac with each runtime, and `python -m evals.memory.gate` ran on the recorded rankings of each:

- **GGUF on the Mac reproduced ADR 0364.** The best match of an in-domain question no memory answers lay between 0.38 and 0.69 (median 0.56), as in ADR 0364, and the gate selected 0.475 with lexical score 2 again, from 81 rules that lose no dev answer.
- **MLX as v0.80.0 ships it lay on another scale.** The best match of an answerable question lay between 0.73 and 0.94 (median 0.83), of an in-domain question no memory answers between 0.65 and 0.84 (median 0.75), and of a general question between 0.58 and 0.88. Of the candidate rules from 0.20 to 0.60 that keep every dev answer, none abstained on a single dev in-domain negative, so the gate kept the old rule, and 0.475 with lexical score 2 showed exactly what the old rule showed at every size. Over the 983,094 query–document pairs, MLX similarities averaged 0.52 against the GGUF's 0.14 (Pearson r 0.51), and 77% of the pairs fell on different sides of 0.475.
- **The cause was a defect, not the runtime.** MLX read each vector at `<|im_end|>`, the chat template's end token, instead of `<|endoftext|>`, which the checkpoint's own tokenizer and llama.cpp append. T-q3zp1 fixed it, gave the fixed MLX vectors the GGUF's embedding identity, and retired the old ones: a Mac's workspace is converted with its vectors marked provisional until a paired device sends its copy or upkeep re-embeds them ([Apple Silicon upgrades](../embeddings.md#apple-silicon-upgrades)).
- **MLX read at `<|endoftext|>` lay on the GGUF's scale.** The same text's two vectors had a cosine of 0.9995 on average (documents, minimum 0.9985) and 0.9996 (queries). Over the 983,094 pairs, the similarities differed by 0.002 on average and at most 0.015 (Pearson r 0.9996); 36 pairs (0.004%) fell on different sides of 0.475, and 98% of the queries kept the same first result. The gate selected 0.475 with lexical score 2 from these vectors too.
- **A converted workspace before its vectors are replaced lay on neither scale.** With queries embedded by the fixed MLX and every stored vector still the retired one, the best match of an answerable question fell to between 0.34 and 0.71 (median 0.57). ADR 0364's rule then lost the answer to 1 of 20 dev and 3 of 21 test questions at every size; the old rule lost none, apart from one test answer at 10,000 that both lost.

## Decision

The cut-off holds for the shipped checkpoint on either runtime: Qwen3-Embedding-0.6B Q8_0 on llama.cpp, and the same checkpoint's weights on MLX read at the checkpoint's end token, each at its pinned revision, with 1,024 dimensions, last-token pooling and the default query instruction.
`config.shipped_embedding()` holds when the checkpoint search embeds with, as `config.embedding_identity()` names it (runtime, repository, revision and file), is the shipped one, which the fixed MLX checkpoint shares with the GGUF, instead of comparing the name and file alone.
Another revision, any other MLX model, the retired MLX vectors, and any other dimension, pooling or instruction keep the old rule.

A row whose stored vector is provisional (`vector_provisional`, another identity's vector kept until upkeep re-embeds it) is held to no more than the old rule, 0.2 or any shared word, whatever the configured cut-off (`retrieval.relevant`, `retrieval.UNMEASURED_CUT_OFF`).
Its similarity compares vectors of two identities, a scale nothing was measured on.

The rest of ADR 0364 is unchanged: the predicate, its values and how they were selected.

## Rejected alternatives

- **Keeping the old rule on Macs.** It hides nothing on any runtime (ADR 0364), and the measurement above put the shipped checkpoint's two runtimes on one scale.
- **A cut-off selected on MLX as v0.80.0 ships it.** The gate kept the old rule there, since no rule that keeps every dev answer abstained on any dev in-domain negative, and T-q3zp1 retires those vectors.
- **Matching the name and file of either runtime, as before.** A custom `model.revision` changes the weights while the name and file stay the same.
- **The measured cut-off for provisional vectors too.** On a converted workspace whose vectors were not yet replaced, it hid up to 3 of 21 test answers that the old rule showed (Context). The gate's own pick on those mixed similarities, 0.35 with lexical score 1, was not adopted: the mixed state lasts only until upkeep finishes, and its scale depends on how much of the workspace was already replaced.

## Consequences

- A Mac on default settings, once its vectors are replaced, shows what Windows and Linux show for the same store. On the test split with the fixed MLX vectors, the rule lost no answer at any size and abstained on 3, 3 and 1 of 17 in-domain negatives at 0, 1,000 and 10,000 distractors (GGUF on the same Mac: 1, 1 and 1). Results shown for unanswerable questions fell from 4.65 to 1.91 at size 0 and from 5.0 to 3.04 at 10,000.
- Right after the conversion, nearly every row is provisional and search keeps the old rule; rows take the cut-off one by one as their vectors are replaced. A store whose vectors no paired device holds waits for upkeep, 8 vectors per embedding call on a GPU.
- A page on which every row fails the rule still offers no next page. While provisional rows remain, a provisional row further down could have passed the looser rule; the agent can still ask for the next offset.
- A device set to the GGUF repository at a revision other than the pinned one now keeps the old rule, as a custom MLX model does.
- On a Windows or Linux device, a retired MLX vector received from a Mac not yet updated is provisional too ([ADR 0437](0437-synced-memories-of-the-other-embedding-runtime-keep-their-vector-until-upkeep-re-embeds-them.md)); its row now keeps the old rule there, where it had the cut-off.

## Invalidation conditions

- If the shipped checkpoint's MLX vectors stop matching its GGUF vectors (a mean paired cosine under 0.99 on the evaluation's texts, after an mlx_lm, tokenizer or weight change), give MLX the old rule until the gate selects a rule from MLX vectors.
- If the shipped model changes on either runtime, ADR 0364's first invalidation condition applies to each runtime separately.
- If provisional vectors stop being replaced within a day for most stores (upkeep switched off by default, or re-embedding much slower), measure the mixed state and decide whether it needs a rule of its own.

## Validation

- `tests/test_mcp_output.py` `RelevanceGateTests`: `test_apple_silicon_gets_the_measured_cut_off_for_the_shipped_mlx_checkpoint` imports `config` in a fresh interpreter with `mlx_runtime.enabled()` true and checks `shipped_embedding()` and `relevance_cut_off()` for the shipped MLX checkpoint, for the GGUF, and for another MLX model, another revision, dimension and instruction. `test_only_the_shipped_embedding_gets_the_measured_cut_off` also refuses another revision and the retired MLX identity; `test_a_provisional_vector_is_held_to_the_unmeasured_rule` covers provisional rows, and in `test_search_rows_carry_the_provisional_marker_to_the_rule` a provisional and a measured vector in an in-memory Qdrant store both score 0.3 and only the provisional one is shown. Both fail without the provisional rule. The first failed before the change, and the retired-identity case fails if `shipped_embedding()` accepts the retired identity again.
- The evaluation ran on an M3 Mac (macOS 26.7.3, 16 GB) at this branch's commits, with no cache misses: GGUF Q8_0 on llama.cpp 0.3.36 with Metal (4,301 s for 11,135 texts), MLX as v0.80.0 ships it (2,720 s), and MLX with `<|endoftext|>` (151643) appended, as T-q3zp1 does (about 4,860 s, sharing the GPU with the GGUF run). The mixed run reused those caches: query texts from the fixed MLX, all other texts from the retired one. `evals/memory/harness.py`'s token counter matched a model folder on MLX, which has no model file, once a GGUF was in the evaluation's data folder; it now counts characters there.
- Not run: size 100,000, a partly replaced workspace, and an agent evaluation. Windows and Linux take the same code path for the GGUF as before; their CI runs the tests above.
