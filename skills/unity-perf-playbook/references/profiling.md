# Profiling & Interpretation Playbook

> This document defines a tool-agnostic protocol for performance data capture, interpretation, and acceptance. It applies to Unity Profiler, Frame Debugger, RenderDoc, Systrace/perfetto, Instruments, GPU vendor frame-capture tools, and the general toolchain. No commercial diagnostics dependency.

## 1. Capture-Purpose Classification and the Comparability Checklist

### 1.1 Two capture purposes

| Dimension | Diagnostic capture | Acceptance capture |
|---|---|---|
| Goal | Find the call chain and root cause | Decide whether the problem improved and whether targets are met |
| Build | Development Build + Profiler + allocation call stacks + custom ProfilerMarkers | A Release build close to actual shipping, with real quality and gameplay load |
| Numeric authority | Absolute values are not acceptance evidence (instrumentation has overhead) | Valid as acceptance and gate evidence |
| Discipline | Deep Profile off by default; add a few markers when fine call chains are needed; record instrumentation overhead — don't mistake capture cost for game cost | Measure with the shipping configuration first; uncapped (frame-rate cap lifted) captures are only for extra analysis headroom or bottleneck separation, not a replacement for shipping-config results |

During diagnostic capture, keep paired normal/bad frame samples with frame numbers, timestamps, scene, and interactions recorded, for side-by-side comparison. Editor results are for localization only; when the target is mobile/console/standalone Player, re-measure in the matching environment.

### 1.2 Comparability checklist (must match before/after and be written into the record)

- Device: model, SoC/GPU, memory, OS version, refresh rate, power and battery-saver modes.
- Build: Unity version, render pipeline and key package versions, build type, script backend (Mono/IL2CPP), target ABI/graphics API.
- Load: scene, save data, random seed or replay script, interaction sequence, camera path, object counts.
- Quality: resolution, Render Scale, quality tier, VSync, targetFrameRate, dynamic resolution toggle.
- State: cold/hot start, asset cache, Shader/PSO cache, network and download state.
- Capture: capture modules, Profiler connection method, Deep Profile/allocation-call-stack toggles.
- Environment: ambient temperature, device thermal state, background tasks, battery level, debugger attached or not.

When any key factor changes, don't compute an improvement percentage directly — either re-capture the baseline or explicitly mark "not comparable".

## 2. On-Device Capture Procedure and Statistical Conventions

### 2.1 Standard procedure

1. **Write the test case and pass criteria first**: a repeatable interaction script or replay, fixed scene and starting state, explicit budget and pass criteria convention. E.g. "combat replay A, p95 frame interval ≤ the budget for the target frame rate, no functional regression". The budget comes from the project; without a project budget use `1000 / targetFrameRate` to convert the frame-interval baseline.
2. **Fix the device environment**: close unrelated background apps and system auto-updates, fix brightness, network, power, and battery-saver mode; record initial battery and thermal state.
3. **Warm up**: run through the gameplay path to warm asset caches, JIT/driver compilation caches, and PSO caches. Test cold-start problems as cold starts — warmed data doesn't substitute.
4. **Formal capture**: each round captured independently; at least 3 independent runs per version/candidate; each round long enough to cover the full symptom cycle (one combat, one loading segment, one sustained gameplay stretch) — a few frames don't represent a whole session.
5. **Record the same metric set each round**: frame interval, memory (platform conventions in §3), CPU cost, optional power and temperature; thermal tests also need enough steady-state time and matched initial thermal states.
6. **Single-variable principle**: change one major variable at a time; when several must change together, label the result a combined change and don't attribute gains to individual items.
7. **Archive**: keep raw CSVs/traces, frame captures, build numbers, and code commits — not just summary tables.

### 2.2 Statistical conventions

Per-frame data must report at least: **avg, median, p95, p99, peak (max)**, plus the **budget-exceeding frame ratio** and the over-2×-budget frame ratio. Percentiles use linear interpolation; check units (seconds vs milliseconds) before computing.

Recommended CSV header (adapt to tool column names, but frame number and frame interval columns are mandatory):

```csv
scenario,frame,time_s,frame_ms,managed_bytes,unity_allocated_bytes
```

Interpretation discipline:

- **An avg improvement must not mask a p99 regression**; conversely, p95/p99 improvements don't prove all stutter is gone. Stutter problems lead with percentiles; throughput problems use avg as secondary.
- Summarize multiple runs separately and observe run-to-run stability; **runs with different sample counts spliced together can't masquerade as independent replicates**.
- Frame intervals come from whole-frame timing (including waits and scheduling), not CPU or GPU single-item cost — don't read them directly as rendering cost.
- Long tests (10+ minutes repeating the same load) check whether memory and frame-interval curves rise monotonically, for leak and thermal-accumulation investigation; short stable-state tests don't substitute.
- Statistics prove the change in that test case only — not automatically the root cause, and not extrapolated to all scenes and devices.

### 2.3 Lightweight frame-interval capture

Without Profiler connectivity, a minimal runtime collector (preallocated arrays, CSV dumped at the end) supports repro and before/after comparison. It suits fast regression and **does not replace** the Profiler, Frame Debugger, RenderDoc, or platform GPU capture tools.

## 3. Platform Metric Conventions (iOS vs Android)

Align conventions before cross-platform comparison, or the numbers aren't comparable.

### 3.1 Memory conventions

- **iOS: Footprint is authoritative**. Footprint = Dirty + Compressed, Apple's recommended metric; hitting the Limit triggers memory warnings up to the OOM kill; Resident = Footprint + Clean, and Clean pages get reclaimed first — so read pressure from Footprint, not Resident. In the VM tracker, IOKit-class regions correspond to graphics-driver memory (RT/textures/meshes); large anonymous allocation regions approximate the managed heap. Note that system-version convention changes (whether kernel space counts) make "the same machine" readings jump.
- **Android: PSS is authoritative**. Four metrics, VSS ≥ RSS ≥ PSS ≥ USS; PSS prorates shared pages — not perfectly exact but the most balanced convention. On the Unity side, Profiler Reserved/Used is the engine view; system PSS is the process view.
- **Engine ↔ system convention conversion reference**: the system-convention increase is about 1.5–2× the engine-recorded increase (e.g. loading a 4MB texture: engine +4MB, system +6–8MB); system exceeding engine Reserved is normal, and approaching 2× suggests oversized third-party native libraries; **engine memory flat while the system metric keeps rising → hunt leaks outside the engine** (third-party libs, script VMs, native plugins).
- Known system pitfalls: newer Android throttles process-memory queries (sampling about once per 5 minutes by default); on some models PSS is anomalously below engine Reserved — on such devices trust the engine convention.

### 3.2 GPU timing availability

- **iOS**: the platform's Instruments GPU framework and Metal System Trace give GPU time and counters directly; a mature frame-capture toolchain; GPU timing is generally obtainable.
- **Android**: GPU timing depends on vendor extensions — Arm/Mali, Qualcomm/Adreno, PowerVR/Vivante each have counters and capture tools, none portable across SoCs; on some models the Profiler gets no reliable GPU time and only platform or vendor tools can. **On Android with no GPU-timing evidence, always write "GPU pending confirmation"** (see §5).
- GPU counter/clock readings are meaningful only within the same device and architecture — different GPU architectures have different per-cycle throughput; no cross-device direct comparison.

### 3.3 Frame rate and VSync semantics

- **Where VSync waits land differs**: under multithreaded rendering it usually appears as a Present wait marker on the render thread/Gfx; single-threaded or certain configurations fold it into the submission/BuildBatch stage. On high wait values, first separate tool and pipeline configuration, then look at the "next link" of the wait.
- **VSync is usually unturnoff-able on most Android devices**, so waits mix into frame intervals; uncapped capture on Android often needs extra means (driver switches/specific APIs) — when unobtainable, analyze with the shipping configuration.
- On high-refresh devices (90/120Hz), mismatched targetFrameRate and actual refresh cause regular frame drops — confirm the VSync/targetFrameRate combination semantics before calling it a "dropped frame".
- iOS low-memory callbacks are unreliable: warnings get deferred when the main thread is busy, and the system may kill before the callback; Android 14+ foreground apps no longer receive some low-memory callbacks. Low-memory signals on both platforms are leads, not criteria.

## 4. Measurement Pitfalls Checklist

| # | Pitfall | Symptom | Discipline |
|---|---|---|---|
| 1 | **Wait markers ≠ work** | High time on WaitForTargetFPS, Gfx.WaitForPresent, PresentAndSync, WaitForGPU etc. only means waiting | Waits are "pointers", not "lesions": high WaitForTargetFPS → check frame-rate caps/VSync; high Present/WaitForGPU → check GPU; BuildBatch-class waits → check the previous frame's submission. Follow the next link of the wait; don't book the wait itself as cost |
| 2 | **CPU/GPU masking each other** | When the CPU is heavy, the render thread reaches the sync point after the GPU already finished — unobtrusive wait markers ≠ no GPU pressure; when the CPU is extremely heavy, GPU waits may not be measurable at all | Under high CPU pressure add uncapped captures or reduce load and re-measure; GPU conclusions come from frame rate + clocks + target frame rate jointly, not one wait value |
| 3 | **Splicing numbers across tests** | Test A's avg paired with test B's p99, old-build GPU numbers with new-build CPU numbers | **Numbers from two independent tests can't be mixed**; before/after comparison must come from two complete same-condition captures — recapture whichever side is missing |
| 4 | **Instantaneous vs steady state** | Just-entered-scene peaks, residency that never falls back after loading, pre-GC allocation peaks read as the norm | Separate three conventions: peak, steady state, loading peak; record both max residency and loading peak in comparisons — don't optimize steady state while raising the instantaneous peak |
| 5 | **Editor ≠ device** | Editor full loads / doubled editor asset copies / inflated memory (editor Profiler memory often ~×2) / no device quality path | **Editor results localize only**; memory, loading, and GPU conclusions must be re-measured on device; some stats have known Editor distortions (shadows, AnimationClip sizes etc.) — check version behavior before citing |
| 6 | **Concluding from one tool/one marker** | Qualifying from one tool's Batches or one marker | Batches/DrawCall/glDraw submission counts are three conventions (driver-level submissions vs batch counts can differ several times over) — no cross-tool direct comparison; "Other"-class memory needs engine + system cross-validation |
| 7 | **Deep Profile overhead as real cost** | Numbers inflate several times with Deep Profile on | Off by default in diagnostic builds; when on, record the overhead and treat values as order-of-magnitude only |
| 8 | **Report/node time ≠ whole-frame hitch duration** | A single module peaking at 800ms ≠ the player feeling 800ms of stutter | Compare against the whole-frame timeline and game phases for that frame; report headers/summary areas may be template remnants — read the body timeline |
| 9 | **Device tiering without strata** | One flagship measuring 60fps and declaring victory | **Tier iOS by Device Model, Android by GPU model** (same GPU on different SoCs behaves similarly; not extrapolatable across GPUs); fix one standard test device per tier; **for tiers passing on frame rate, take the highest quality tier satisfying the condition** as that tier's conclusion |

Addendum: when measuring script performance (Lua/hot-update/bytecode solutions), mind debug symbols and line-number info — bytecode with all-zero line numbers makes stacks unattributable; use symbol-carrying builds for performance tests.

## 5. Bottleneck Interpretation Flow Decision Tree

### 5.0 General discipline

1. **Confirm the measurement is valid first** (build type, connection method, statistical conventions, comparability checklist), then confirm whether the optimization took effect, and only then tune parameters; toggle one item at a time, same device same procedure, on/off comparison re-measured.
2. In the same scene, take **paired normal/bad frame samples** and localize by self time and call counts — not one marker alone.
3. Read deep call stacks **in reverse, top 1–3 frames**, to surface the most expensive deep sub-function.
4. **Without GPU-timing evidence, always write "GPU pending confirmation"**.

### 5.1 Layer one: frame interval → three branches

```
Frame interval over budget
├─ Main thread high? ──────→ CPU Bound branch (5.2)
├─ Render thread high? ────→ First separate "working" from "waiting on a Job"
│                           (Present wait → GPU branch; WaitingForJob → find the
│                            owning Job: skinning/cloth/UI rebuild etc.)
└─ Main thread low but FPS low? → GPU Bound / VSync / frame-cap branch (5.3)
```

Wait-segment fluctuation rule: with VSync on, waits appear in Present/WaitForTargetFPS-class markers; off, they may fold into the submission stage. Either one being high isn't itself the bottleneck — follow the "next link" of the wait.

### 5.2 CPU Bound branch

- Drill from rendering-related cost through Camera.Render into four stages: **culling stage** (Culling share reference 10%–20%, watch above 20%) / **submission stage** (Batch, SetPass, material switches; mind convention differences, see 4-6) / **wait stage** / **fixed-cost stage** (shadows, post FX, RT switches).
- Script side: CPU-time Top call stacks (reverse order), separating self time from total time.
- GC issues: allocation rate and pause frequency — "allocating every frame" triggers GC more easily than "one big peak".

### 5.3 GPU Bound branch

- **Judgement needs an evidence chain**: GPU timing (vendor/platform tools) or indirect evidence (GPU Clocks × target frame rate estimated against the GPU frequency ceiling's ratio; frame-rate response across quality tiers). Reference convention: required compute ≥ ~80% of the frequency ceiling is near bottleneck.
- Reverse criterion: an extremely heavy CPU masks GPU waits; **CPU optimization does nothing for GPU Bound frames** (wait value = GPU total − CPU time; they trade off).
- Hard evidence via capture tools first (Frame Debugger/RenderDoc/platform GPU capture): per-pass time, Overdraw (full-screen Blits/transparent layers are the usual suspects), fragment count vs resolution.
- Supporting signals: fill multiplier (fragment count ÷ pixel count) above 3 overall or 5 on a single frame needs attention; a low visible-primitive share means insufficient culling.

### 5.4 Memory & loading branch (quick reference)

- **Memory keeps rising / crashes**: ① is the trough of the system metric (PSS/Footprint) lifting ② do asset counts actually drop around unloads (UnloadUnusedAssets not dropping = a no-op) ③ is the gap between engine Reserved and the system metric widening (widening = memory the engine doesn't track is growing — check third-party/native).
- **Loading / first hitch**: split download, cache lookup, disk read, decompression, deserialization, object creation, Awake/OnEnable, first-frame render, Shader/PSO preparation; time each stage; report cold/hot starts separately.

## 6. Heat, Throttling, and Dynamic Quality

### 6.1 Thermal state recording

- Record each round: initial thermal state (how long the device sat cold, body temperature or the system thermal-state API), ambient temperature, screen brightness, power state.
- Long tests synchronously record **frame interval, GPU clocks/frequency, and power/temperature curves** and watch the four moving together; frame rate falling while clocks stay stable is mostly load change, not throttling.

### 6.2 Sustained high load vs thermal throttling

The same "frame-rate decline" has two completely different etiologies with opposite treatments:

| Trait | Sustained high load | Thermal throttling |
|---|---|---|
| Timeline | Low from minute one, then flat | Normal for the first minutes, monotonic decline over time |
| GPU/CPU clocks | Stable | Falling as temperature climbs |
| Re-test after cooling | Still low | Back to the initial level |
| Treatment | Reduce work (triangles/passes/Overdraw/scripts) | Reduce power (resolution, frame target, brightness, heat sources) |

Don't write correlation as one-way causation: heat may cause high load, or accompany post-throttle state.

### 6.3 Thermal headroom (thermal budget)

- Reference practice: **a scene targeting 30fps should render around 40fps on a cold device**, i.e. ~35% compute headroom to absorb throttling (reference value; re-calibrate per project). A project at exactly 30fps cold will inevitably fall into the 20fps zone minutes in.
- Criterion: the ratio of tail-segment p95 frame interval to head-segment in long tests; tail degradation beyond ~15% (engineering criterion reference; calibrate per project) means insufficient headroom — either cut load or accept it with dynamic quality as the backstop.

### 6.4 Dynamic quality degradation strategy

- **Degradation order** (least noticeable, biggest recovery first): resolution/Render Scale (can pair with super-resolution reconstruction, see rendering.md §3.4) → shadow distance and resolution → post FX toggles → particle density/effect tiers → model LOD/texture downgrade.
- **Hysteresis**: the upgrade threshold must sit above the downgrade threshold (e.g. dropping below 28fps triggers a downgrade; returning above 34fps for N sustained seconds upgrades), or oscillation near the threshold hurts the experience more than a stable lower tier.
- **Recovery condition**: upgrades allowed only after temperature falls back — don't read instantaneous frame rate alone; observe a timeline stretch after upgrading to confirm no second downgrade.
- Record every tier-switch event (time, trigger value, recovery value) and overlay with the temperature/frame-rate curves when interpreting.

## 7. Acceptance and Regression Gates

### 7.1 Before/after acceptance

1. **Same-condition recapture**: baseline and post-change captured per the §1.2 comparability checklist — same device, scene, quality, build type, thermal state, ≥3 rounds each; when comparability fails, recapture the baseline or mark "not comparable" — no cross-round splicing (4-3).
2. **Three-metric judgement**: compare avg, p95, p99 item by item — an avg improvement must not mask a p99 regression; all three must pass, and any significant regression in one must be explained.
3. **Budget-exceeding frame ratio**: the share of frames over budget and over 2× budget are the primary stutter-perception metrics; list per round.
4. **Stability**: check run-to-run variance — post-change dispersion shouldn't be visibly worse than the baseline's.

### 7.2 Function and quality regression checks

Passing performance numbers ≠ passing acceptance; confirm within the same capture batch:

- Functional regression: the replay path executes fully, no errors/freezes/logic frame skips, UI and interaction normal.
- Quality regression: resolution and Render Scale not silently swapped by dynamic degradation, quality tiers consistent, screenshot/frame comparisons at key frames show no visible degradation (especially when shadows/post FX/particles were turned off for performance — confirm it's an intentional downgrade, not a regression).
- Memory regression: compare both peak and steady-state conventions — avoid "steady state improved, peak worsened".

### 7.3 CI gate ideas

- **Static candidate gate**: the first full scan establishes a baseline list, human-reviewed and accepted; afterwards only new candidates may fail; new candidates from refactors are reviewed then folded into the baseline, not blindly bypassed.
- **Asset audit gate**: editor-side audit tools default to report-only; enable "warning = failure" mode after the project confirms thresholds.
- **Performance budget gate**: fixed device/emulator + fixed replay script running frame-interval capture; CI computes avg/p95/p99 and budget-exceeding ratios, failing over budget. Establish the variance range on a trustworthy device before setting budgets; don't use a single Editor run or static-scan hit counts as release performance conclusions.
- Gate failure output: raw CSV path + summary JSON + diff against baseline — traceable down to the frame.