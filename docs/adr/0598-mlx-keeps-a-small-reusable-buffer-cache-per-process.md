---
title: ADR 0598 — MLX keeps a small reusable buffer cache per process
description: Cap MLX's freed-buffer cache at a configurable 256 MiB when an embedding or local text model loads.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: Embedding and local text model loading through imprint/mlx_runtime.py on Apple Silicon
- Related: [ADR 0404](0404-apple-silicon-models-run-on-mlx.md), [ADR 0466](0466-a-process-frees-the-embedding-model-when-it-stops-embedding.md)

## Context

Task T-0qzwd found that MLX's default buffer-cache limit on Outland's 16 GB Apple M3 was 16.3 GB.
Each embedding process owns a cache, so active upkeep and several agent servers can retain freed buffers at the same time.
The Task's 2026-12-19 investigation reported a 4.7 GB upkeep process and 10.7 GB of swap in use; an explicit 256 MB cache retained the same 1,003 tokens/s in that experiment.
The idle release in ADR 0466 helps between calls but does not bound cached buffers while upkeep keeps embedding.

## Decision

Before loading either embedding or local text model weights, set MLX's process-wide reusable buffer-cache limit from `model.mlx_cache_mb`, default 256 MiB.
`IMPRINT_MLX_CACHE_MB` overrides the stored setting through the usual configuration precedence.
The setting accepts whole MiB from 0 through 65536, with 0 disabling caching.
Apply it once per model construction, including MLX CPU execution, rather than resetting or clearing the cache per embedding call.
A later model load reads the current setting; restart processes to apply a changed value to models already loaded.

## Rejected alternatives

Keeping MLX's default retains substantially more freed buffers in every busy process and leaves the measured memory pressure unresolved.
Clearing the cache after every call would discard reusable buffers even when they fit the small budget; keeping a bounded cache preserves reuse across calls.

## Consequences

Several embedding processes no longer each retain a cache whose allowance approaches the machine's RAM.
The limit is shared by MLX models within a process and does not limit active weights, inference allocations or total process RSS.
MLX reclaims excess cached buffers on a later allocation, so measured cache usage may briefly exceed the requested limit.
The setting changes no embedding vectors, identity or stored data and requires no reindex.
Windows and Linux retain their existing runtimes, and Echo's separate speech worker is outside this decision's scope.

## Invalidation conditions

If representative embedding or local text workloads lose more than a few percent throughput because of buffer allocation, remeasure and revise the default for those workloads.
If MLX changes its allocator so this limit no longer bounds retained freed buffers, revisit this integration before updating the runtime.

## Validation

The mocked `mlx.core` tests cover the default, configuration and environment overrides, disabling caching, loader ordering, local text loading and the absence of per-embedding resets.
On 2026-12-23, three paired fresh-process runs on Outland's Apple M3, 16 GiB RAM and macOS 26.7.3 compared the unmodified base with this cap, using the locked MLX 0.32.5 and MLX LM 0.32.2.
Each process embedded 24 synthetic texts of 128 to 2048 tokens, 22,016 tokens total, after a short warmup; the second pair reversed the order.
Upkeep exercised its real provisional-vector step with background rests, the default GPU batch of eight and a disposable in-memory Qdrant collection, preserving the person's live data.
Throughput below divides all three runs' tokens by their total synchronous embedding time, excluding storage and rests.
RSS is the median of the three macOS process peak RSS readings; cache is the median maximum observed immediately after an embedding call.

| Workload | Tokens/s before | Tokens/s after | Peak RSS before | Peak RSS after | Cached buffers before | Cached buffers after |
| --- | --- | --- | --- | --- | --- | --- |
| Direct embedding, one text per call | 1,325.58 | 1,331.35 (+0.44%) | 825.03 MiB | 1,104.05 MiB | 1,690.80 MiB | 263.75 MiB |
| Upkeep, batch of eight | 520.23 | 528.42 (+1.58%) | 1,483.11 MiB | 1,277.42 MiB | 866.95 MiB | 256.00 MiB |

Task T-0qzwd records every run and the method, including an exploratory batch-one upkeep comparison whose aggregate throughput fell 14.95% because of one slow capped run (median paired change -2.81%).
The shared Mac was busy and already using about 12 GiB of swap, so these measurements establish the cache reduction and comparable primary throughput rather than proving that system swapping stopped.
RSS is not total Metal allocation or process footprint, and observed cache may temporarily exceed the configured budget.
The affected Python tests, configuration help and validation checks, and ADR structure checks passed natively on this Mac.
Windows and Linux native execution, local text throughput and Echo are not measured by this Task.
