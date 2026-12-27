---
title: ADR 0636 — EmbeddingGemma 2 can replace Qwen for search
description: One setting chooses EmbeddingGemma 2's text model, pinned and worded as its card asks, on llama-cpp-python 0.3.38; Qwen3-Embedding-0.6B stays the default.
---

- Status: Amended
- Date: 2026-12-27
- Amended by: [ADR 0658](0658-windows-without-a-gpu-keeps-llama-cpp-python-0-3-36.md) — Windows without a GPU stays on 0.3.36, and does not offer this model
- Related: [ADR 0035](0035-prebuilt-llama-wheels-and-chat-provisioning.md), [ADR 0086](0086-embeddings-run-on-llama-cpp-without-cuda.md), [ADR 0358](0358-a-verified-embedding-gguf-is-hashed-again-only-when-it-changes.md), [ADR 0364](0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md), [docs/embeddings.md](../embeddings.md#embeddinggemma-2)

## Context

EmbeddingGemma 2 came out in October 2026. Its text part has 271M parameters and a 310 MB Q8_0 GGUF, against 596M and 639 MB for the default model.
Its authors report more on code (MTEB Code 78.7 against 75.4) and less on multilingual text (61.4 against 64.3).
A person who wants the smaller model could not use it:

- llama-cpp-python 0.3.36 does not know its architecture, `gemma-embedding2`. Release 0.3.37 is the first that does.
- It expects its own wording around queries and around documents. Istaryo worded only queries, and only as Qwen wants.
- Its hidden size is 512 and its vectors have 768 numbers. The binding reads as many numbers as the hidden size, so a third of each vector would be missing.

## Decision

`model.name` set to `ggml-org/embeddinggemma-2-GGUF` is enough. Qwen3-Embedding-0.6B stays the default.

- `model_profiles.pinned_embedding` holds the revision, file and SHA256 of both models. The image and sound encoders are not downloaded.
- The family `embeddinggemma2` has 768 dimensions, cut to 128 at least, and mean pooling.
- Queries read `task: search result | query: ...` and documents `title: none | text: ...`. The document wording is part of the embedding identity, and is left out of it for models without one, so stored vectors keep theirs.
- `llama_runtime` makes the binding read the width the model reports (`llama_model_n_embd_out`).
- Both llama.cpp builds move to 0.3.38, the newest release, with upstream's published checksums.

## Rejected alternatives

- **Making it the default.** Every existing workspace would need a rebuild, for a model weaker on general text.
- **The ONNX export.** Istaryo no longer runs embeddings on ONNX Runtime (ADR 0086), and that export wants image and sound inputs.
- **`task: code retrieval` for queries.** Memories are mostly prose, and one collection needs one wording. `model.query_instruction` allows it.
- **Smaller quantizations (176 to 249 MB).** Nothing here measured what they lose.
- **Keeping the first 512 numbers.** It is a valid cut, but one nobody chose, and `model.dim` offers it openly.

## Consequences

- The similarity cut-off of ADR 0364 was measured on Qwen. EmbeddingGemma 2 keeps the earlier rule, so a question no memory answers shows five results and costs 676 tokens where Qwen's costs 248.
- No cut-off ships for it. On the small corpus the gate would choose 0.75, and 0.675 lost no answer; but right answers to Romanian questions scored as low as 0.63.
- Thresholds that group similar statements were also chosen on Qwen's vectors.
- Apple Silicon runs embeddings on MLX and does not offer this model.
- The model is Apache-2.0; its card also asks users to follow Google's prohibited use policy.
- Qwen, the tagger and the local chat now run on 0.3.38 too.

## Invalidation conditions

- If an evaluation on Istaryo's own data shows it at least as good as Qwen, reconsider the default.
- If the binding reads the output width itself, remove `read_whole_vectors`.
- If the relevance gate is run with this model on a scaled corpus that also asks in other languages, ship the rule it selects.

## Validation

On 2026-12-25, `tests/test_models.py` `Gemma2Tests`: the settings that follow from the name, both wordings, the cut, the checksum, the width, and that the default model's identity is unchanged.

The real model, the same day, on Windows 11 on the CPU, with this change on top of v1.4.0:

- The pinned file downloaded and its checksum matched. Vectors have 768 numbers, and a text embeds the same alone and in a batch. A short note takes about 40 ms; the process holds 576 MB, 816 MB after a very long text.
- `evals.memory.harness run --sizes 0`, with stand-ins for the Linux-only memory and port checks: the quality gates pass. Beside Qwen's recorded run (`20261205T130515Z-confirm-2`, another machine), hybrid nDCG@10 is 0.954 against 0.973, recall@5 1.000 for both, the answer visible for every answerable question for both, and the current version of a changed fact comes first in 0.50 against 0.75 of the cases.
- 24 invented notes and 26 questions, semantic ranking alone: the right note came first for 12 of 13 Romanian questions about Romanian notes, 4 of 4 English questions about Romanian notes, 2 of 4 Romanian questions about English notes, and 2 of 5 Romanian descriptions of code. `code retrieval` and `question answering` as the query task, and 512 dimensions, did worse.

On 2026-12-27, on the same laptop's integrated GPU (AMD Radeon 860M) with the Vulkan wheel the lock file names: over 15 invented texts of three lengths, the GPU's vectors had a mean cosine of 0.9999 to the CPU's (minimum 0.9998), and three queries ranked the same five texts first.

The same day, Qwen's vectors for 40 passages of these docs and 8 questions, from the CPU wheel of 0.3.36 with the code before this change and from 0.3.38 with this change, on the CPU:

- The mean cosine is 0.9997 (minimum 0.9993), as much as between the CPU and the GPU on 0.3.38 (0.9997, minimum 0.9995). A similarity moved by 0.011 at most.
- All 8 questions ranked the same passage first. Seven had the same ten passages on top, and the eighth nine of ten.
- With passages embedded on 0.3.36 and questions on 0.3.38, as after an update, all 8 had the same ten. Stored vectors stay usable.

Not verified: larger corpora, Qwen on the same 26 questions, the tagger's and the chat's models on 0.3.38, Linux with the real models, and a whole setup from the new lock files.
