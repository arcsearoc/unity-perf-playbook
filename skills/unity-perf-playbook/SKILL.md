---
name: unity-perf-playbook
description: Engine-agnostic Unity performance optimization playbook — bottleneck-triage decision tree, domain references (rendering CPU/GPU, UI, memory, loading, GC/scripts, animation, physics, Jobs/DOTS, SIMD & cache behavior), threshold tables, and on-device capture & interpretation protocol. Use when the user reports stuttering, frame drops, frame-time spikes, GC alloc or memory leaks/growth, UI rebuild cost, slow loading, first-use shader hitches, thermal throttling, device-tier benchmarking, cache misses or SIMD vectorization work, or asks to profile, review, or sign off Unity performance. Do not use for other engines (Unreal/Godot), pure art-side shader authoring, or non-performance feature work.
---

# Unity Performance Playbook

> **Locale status**: this file is the English source (v1.1.0). Available locales: `locales/zh/`, `locales/ja/`, `locales/es/`, `locales/ko/`, `locales/pt-BR/` — each a full translation of v1.1.0 with its own `entry.md` + 11 references, marked with its source version. Locale entries note the source version; if one lags the current `VERSION`, its content may lag the source — note this in the report when it matters.

## Overview

**Engine-agnostic** performance optimization methodology: mechanisms, patterns, interpretation rules, and reference thresholds only — no project case studies, no binding to any specific commercial diagnostics product. Every number is a **reference value** — it must be re-validated against the project's target device tier, quality level, and Unity version before use (see Threshold Discipline).

## Language Routing

Match the user's language (or stated preference) to a locale folder and, when present, load that locale's `entry.md` and its `references/` **in place of** the English ones below:

| Language | Locale dir |
|---|---|
| 中文（简体） | `locales/zh/` |
| 日本語 | `locales/ja/` |
| Español | `locales/es/` |
| Português (Brasil) | `locales/pt-BR/` |
| 한국어 | `locales/ko/` |
| English / no match | this file (default) |

Locale invariants: identical file sets, section numbers, table row counts, and cross-references (`xxx.md §N`); only the prose language differs. Technical terms — API names, profiler markers, thresholds — stay English in every locale (see `docs/glossary.md` in the repo). If a locale's entry is marked older than the current `VERSION`, its content may lag the source; note this in the report when it matters.

## Core Principles

- **Reproduce first, localize second, modify last.** Never derive a root cause directly from Draw Call counts, GC.Alloc, Update counts, or a single profiler marker.
- **Record observations, hypotheses, and verified conclusions separately.** No measured numbers, no claims of wins, memory savings, or frame-rate gains; if the project cannot be run, write "not verified on device".
- **Read-only by default.** Modify code only after the user permits it; minimal patches — no opportunistic refactoring of gameplay or asset architecture.
- **Vary one major variable at a time.** Fix device, scene, quality level, build type, capture method, and thermal state.
- **Use ms and bytes.** Report sample count, avg, p95/p99, peak, and budget-exceeding frame ratio; use FPS only to convert the target budget.
- **A CPU wait marker alone does not prove a GPU bottleneck.** WaitForTargetFPS/Present/VSync are waits, not work; GPU conclusions require GPU timing or vendor frame-capture evidence.
- **Reference thresholds are not facts.** Threshold tables are experience-based references; the project baseline must come from the project's own measurements.
- **Keep the raw evidence.** Cite the file paths and line numbers actually read, trace/screenshot names, CSV paths, and repro steps; never cite material seen only in summary.
- **Verify per version.** Unity, SRP, Adaptive Performance, platform, and graphics API behavior change across versions; prefer the docs and package source of the version the project actually ships. Historical articles only provide leads.

## Iron Laws

Hard limits — not overridden by "the user feels it's fast enough", "it's obviously the cause", or "articles say so". **Breaking any one is a process failure** and must be acknowledged explicitly in the report, never silently bypassed.

1. **Async APIs do not mean zero main-thread cost.** Split the load path into download, disk, decompression, deserialization, `Awake`/`OnEnable`, and first-frame rendering — measure each separately.
2. **Manual `GC.Collect`, `UnloadUnusedAssets`, bulk import-setting changes, or a global render-pipeline swap are not default patches.** Each requires separate justification and measured side effects.
3. **Pooling must not trade memory leaks for GC.** Define capacity caps, get/return resets, event unsubscription, resource references, and scene-transition strategy.
4. **Better frame time with broken gameplay is still a failure.** Verification covers function, quality, memory, and loading regressions; insufficient samples or mismatched scenes are marked "not comparable", not "passed".
5. **Missing report fields are written out explicitly.** No baseline, samples, or device data → write "unknown / unverified" plus the steps to fill the gap; no vague wording to paper over it.

## Task Contract

Record the following; ask a follow-up only when a missing item would change the next step — otherwise state the assumption and continue with read-only analysis.

- Symptom & expectation: sustained low FPS, spikes, loading, memory, heat, or power; target frame rate / memory budget.
- Environment: Unity and package versions, render pipeline, platform, device, Development/Release, Editor/device.
- Repro: scene, interaction path, time point, always-reproducible or not, cold or hot start.
- Permissions: read-only analysis, patches allowed, sampling code allowed, CI allowed.
- Acceptance: user-perceivable problem, performance budget, function and quality constraints.

## Bottleneck Triage Decision Tree

```
User reports "stutter / slow / hot"
│
├─ 0. Ask three things first: which device tier? which scene/interaction triggers it?
│     sustained or spiky?  Not reproducible → pin down a minimal repro case before
│     talking optimization.
│
├─ 1. Capture baseline (normal frame vs bad frame, same scene)
│     frame interval avg/p95/p99/peak + budget-exceeding frame ratio;
│     fixed device/quality/build type/thermal state.
│
├─ 2. Main thread (CPU) high?
│     ├─ yes → drill by self time: script Update/events? UI rebuild? loading/IO? physics?
│     │        → route by domain: rendering(CPU) / ui / memory / loading / anim /
│     │          physics / scripts-gc / jobs-dots
│     └─ wait-type markers high (WaitForTargetFPS / Present / Gfx.WaitForPresent)
│           → it is a wait, not work; go to 3 for the GPU side, or check target
│             frame rate / VSync settings.
│
├─ 3. GPU high? (needs GPU timing or vendor frame capture — not inferred from CPU waits)
│     ├─ fragment/bandwidth-bound (Overdraw, transparent layers, post FX, hi-res RTs)
│     │     → rendering.md GPU sections
│     ├─ vertex-bound (vertex count, skinning, shadow casters, duplicate passes)
│     │     → rendering.md / anim.md / physics.md
│     └─ Clocks × target frame rate exceeds device budget
│           → tiered handling by cycles budget (thresholds.md §2)
│
├─ 4. Memory/loading type (OOM, peak, slow load, first-use hitch)
│     → memory.md / loading.md; GC spikes/leaks → scripts-gc.md
│
├─ 5. Heat/throttle type (gets slow the longer you play)
│     → profiling.md thermal section: sustained high load vs thermal throttling;
│       dynamic quality degradation needs an order and hysteresis.
│
└─ 6. Interpret after capture (measurements → next step, not the user's complaint)
      ├─ p99 over budget but avg normal → spike type: scripts-gc.md GC section
      │     + loading.md warmup section
      ├─ uniformly high frame interval → sustained load: back to 2/3, drill CPU or GPU side
      ├─ GPU Clocks × target frame rate over device budget → thresholds.md §2 tiers
      └─ high budget-exceeding ratio but normal avg/p95 → sporadic-event type:
            align the timeline and check one-off costs (loading/GC/shader compilation)
```

Interpretation details, platform metric differences, and the measurement-pitfalls list: [profiling.md](references/profiling.md). When data looks wrong, first rule out environment factors — Editor, Deep Profile, temperature, build type, metric definitions — then call it a bottleneck. Real samples that fall outside the branches above are recorded as **out-of-framework data**: logged separately, not used for that step's routing decision, but kept in the delivered conclusions with a note.

## Delivered Conclusions

After optimization work, deliver in this order:

1. One-sentence root-cause status: confirmed / high-probability hypothesis / candidate only.
2. Strongest evidence and its blast radius.
3. What actually changed, and behavioral risks.
4. Before/after data under identical conditions; no data → state "unverified" explicitly.
5. The next minimal action — not generic "keep optimizing".

## Domain Routing

| Symptom / task | Read first | Then |
|---|---|---|
| Main-thread CPU high, Update/script hotspots | [rendering.md](references/rendering.md) CPU sections | [scripts-gc.md](references/scripts-gc.md) |
| GPU high, fill rate/bandwidth, Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) platform metrics |
| UI stutter, rebuild, atlases, scrolling lists | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) batching sections |
| Memory growth, leaks, textures, loading peaks | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) GC section |
| Slow loading, AB splitting, first frame, warmup | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| High GC Alloc, Mono heap, Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| Large-scale homogeneous compute, Job/Burst, IL2CPP backend | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| Animation cost, skinning, many characters | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) batching & instancing |
| Physics cost, cloth, vehicles, netcode sync | [physics.md](references/physics.md) | — |
| Heat, throttling, dynamic quality | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| Setting thresholds, benchmarking, acceptance comparison | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| Cache-friendliness design: AoS/SoA, traversal order, prefetch, SIMD branch divergence & vectorization | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 | [jobs-dots.md](references/jobs-dots.md) §3.1, §7 |
| High texture cache miss, TextureArray selection & failure modes, cache-miss tooling | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §2, §3 | [thresholds.md](references/thresholds.md) §10 L1 miss thresholds |
| Spherical harmonics: PRT/light probes/SH lighting principles and EvaluateSH9 vectorization | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §4 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 SIMD layer |

## Threshold Discipline

1. Every number in [thresholds.md](references/thresholds.md) is an **experience-based reference value** — not a project fact, not an engine guarantee.
2. Before citing any threshold, re-validate it against the project's **target device tier, quality level, and Unity version**; different tiers (low/mid/flagship) map to different rows.
3. Thresholds **generate hypotheses and order the checks**; they are not conclusions. Conclusions require the project's own measurements.
4. Acceptance criteria come from the project's self-measured baseline: same-condition before/after comparison of avg/p95/p99/peak plus function and quality regressions — not the mean alone.

## Resource Index

- `references/thresholds.md` — cross-domain threshold reference tables (rendering CPU/GPU, UI, memory/loading, GC/Mono/Lua, animation, physics), with report-interpretation red lines, CI gate definitions, metric-dedup notes, L1-miss supplements; every row carries a re-validation note
- `references/profiling.md` — on-device capture protocol, platform metric differences, measurement-pitfalls list, bottleneck interpretation flow, thermal throttling & dynamic quality, acceptance & CI gates
- `references/rendering.md` — rendering CPU/GPU: four-stage breakdown, culling systems & impostors, batching vs instancing trade-offs, SRP, Overdraw/transparency/post FX, GPU architecture & bandwidth, shadows & lighting
- `references/ui.md` — UGUI/FairyGUI/NGUI: rebuild mechanics, Canvas partitioning, atlases, ScrollRect, masks, text
- `references/memory.md` — memory metric taxonomy, texture memory & compression formats, audio memory trade-offs, asset lifecycle & reference counting, object pooling, asset audits
- `references/loading.md` — AssetBundle splitting & dependencies, config-table strategy, load-pipeline breakdown & async, open-world mesh streaming
- `references/scripts-gc.md` — GC/Mono/Lua: allocation hotspots, leak patterns, bridging overhead, ffi/JIT, prefetch & batching for GC traversal
- `references/jobs-dots.md` — Job/Burst/DOTS execution model & decision preconditions, cache-friendly data layout, AoS/SoA boundary conditions, IL2CPP/AOT engineering
- `references/anim.md` — animation cost composition, patch-level skinning optimization & three architecture routes (texture skinning/instancing/DOTS), Animator state machines, particles
- `references/physics.md` — physics cost factors, catch-up amplification, cloth/destruction/vehicles, physics × netcode sync
- `references/cache-miss-and-simd.md` — SIMD optimization patterns (traversal order, warp/SIMT branch divergence, numThreads rounding, float4 alignment, DOTS formula), cache-mechanism conclusions & TextureArray failure modes, cache-miss tooling selection table (VTune/uProf/perf/Valgrind/UWA/PerfDog/Streamline/C# ecosystem) + §4 spherical harmonics & EvaluateSH9 vectorization