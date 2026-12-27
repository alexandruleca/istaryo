---
title: ADR 0658 — Windows without a GPU keeps llama-cpp-python 0.3.36
description: Upstream built 0.3.38's Windows CPU wheel for processors with AVX-512, so Windows without a GPU stays on 0.3.36, and a failed start of llama.cpp is remembered instead of tried again.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0636](0636-embeddinggemma-2-can-replace-qwen-for-search.md) — Windows without a GPU stays on 0.3.36, and does not offer this model
- Related: [ADR 0035](0035-prebuilt-llama-wheels-and-chat-provisioning.md), [ADR 0049](0049-llama-gpu-offload-through-vulkan-wheels.md), [ADR 0333](0333-the-python-suite-runs-in-parallel-workers-in-ci.md)

## Context

ADR 0636 moved every llama.cpp build to 0.3.38.
The first CI run with it on Windows stopped after its limit of 90 minutes ([run 52124052635](https://github.com/alexandruleca/istaryo/actions/runs/52124052635)).
Three of the four test workers waited in `llama_backend_init`, called from the settings page's list of GPUs.
The last green runs used 0.3.36.

The disassembled `ggml-cpu` library of each wheel shows why. AVX-512 instructions in it:

| Wheel | Instructions that use a 512-bit register |
|---|---|
| Windows CPU, 0.3.36 | 0 |
| Windows CPU, 0.3.38 | 8,538 |
| Windows Vulkan, 0.3.38 | 0 |
| Linux x64 CPU and Vulkan, 0.3.38 | 0 |

The CI machine's processor has no AVX-512, as many Windows computers have none.
On a processor with it, the same wheel starts and the same tests pass.

On such a computer without a GPU, search, tagging and the local chat would not run, and Settings would wait forever.

## Decision

- `requirements/llm.txt` pins 0.3.36 for Windows x64 without a GPU. Its GPU build and both Linux builds stay on 0.3.38.
- `llama_runtime._start` starts llama.cpp for the list of GPUs and for each model. When a start fails, every later one in the process gets the same error at once.
- EmbeddingGemma 2 needs 0.3.37. With an older build, loading it says so before anything is downloaded.
- CI starts llama.cpp once before the Python tests, with a limit of two minutes.

## Rejected alternatives

- **The Vulkan wheel for every Windows computer.** It needs `vulkan-1.dll`, which comes with a GPU's driver.
- **0.3.36 everywhere.** EmbeddingGemma 2 would run nowhere.
- **A wheel built here**, as ADR 0090 did for macOS. It is the way to give these computers a newer version. It was not worth delaying a release for one optional model.
- **0.3.37.** Upstream published no CPU wheel for it.

## Consequences

- Windows without a GPU runs the build that every release up to v1.9.1 used.
- It cannot use EmbeddingGemma 2.
- Devices on 0.3.36 and 0.3.38 share vectors: ADR 0636 measured a mean cosine of 0.9997 between them.
- A processor that also lacks AVX2, which 0.3.36 needs, gets an error instead of a page that never loads.

## Invalidation conditions

- If upstream publishes a newer Windows CPU wheel without AVX-512, pin it after the check in [building](../building.md).
- If a default model needs a newer version, build the wheel here.

## Validation

On 2026-12-27:

- The counts above come from `objdump` on the wheels with the pinned checksums. The two Linux ARM wheels, 0.3.36 and 0.3.38, use no SVE, dot-product or matrix instructions either.
- Unit tests cover the remembered error, for the list of GPUs and for a model, and the message for EmbeddingGemma 2.
- That the second start waits for the first is read from the stacks of the stopped workers and from llama.cpp's source. It was not reproduced outside CI, as the other Windows computer has AVX-512.
