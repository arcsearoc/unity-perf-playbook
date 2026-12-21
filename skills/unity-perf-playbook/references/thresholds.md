# Unity Performance Threshold Quick-Reference (General Empirical Values)

> **Usage rule**: every entry is an **empirical reference value, not a project fact** — before citing one, re-verify against the current project's target device tier, quality tier, and Unity version, and establish your own baseline on the target hardware following profiling.md's self-test baseline workflow. The "Nature" column classifies each threshold: mobile measured / industry benchmark / report figure / engineering practice / decision rule.

## 1. Rendering, CPU Side

For optimization measures see rendering.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| DrawCall/Batch | ≤250 | Not stated | Industry recommended threshold | Judge tier together with the low-end DC main-range figure |
| DC main range (scene included) | [0, 150] | Low-end device | Mobile measured | Read the report's main range, not the peak |
| Total DC (scene included) | [0, 200] reference only, not a safe value | Not stated | Measured reference | Correlates with bottleneck type, not absolute |
| Scene triangle peak | < 100k (pass rate only 35.6–55.2%) | Not stated | Industry benchmark | Low pass rate = a "commonly-missed item" |
| Culling time share | Keep within 10%–20% | Not stated | Engineering practice | Abnormally high → check hierarchy/element count |
| CullingGroup listening overhead | 4000 instances ≈ 2ms | Mid-range device | Mobile measured | Linear extrapolation by instance count needs measurement |
| Skinned mesh triangle count | < 1500 tris | Not stated | Engineering practice | Linked to animation skinning cost |
| MOBA-class SkinnedMesh count | 90–110 as the boundary | Not stated | Measured reference | Genre-specific, MOBA-class reference only |
| Particle rendering time | < 3ms; ≤10 DC per skill | Not stated | Mobile measured | Particle-system count threshold see §2 |
| Static batching vertex limit | 65535 (split above) | Not stated | Engine-version behavior (verify against target version) | 32-bit indices are a separate case |
| Splat layers (terrain) | < 3 | Not stated | Engineering practice | Not stated |
| GPU Instancing UBO limit | 16KB → 128 instances | Mid-range-class devices | Mobile measured | UBO size varies by device |
| dPVS visibility runtime cost | 2–3ms and unstable | Not stated | Measured reference | Not stated |
| Transparent/opaque rendering time | Transparent 1–6ms; opaque 2.7–4.4ms | Not stated | Mobile measured | Transparent swings widely, correlates with Overdraw |
| ShadowMap/post-processing time share | Shadow ≈ 7% of rendering, post 13% | Not stated | Report figure | Share-based figures |
| Shader.Parse single-chunk peak | 200ms+ | Not stated | Mobile measured | Multiple sources agree on magnitude |
| Shader.Parse single invocation | 22.5–56.5ms | Industry benchmark (2018) | Industry benchmark | Yearly benchmark, re-verify per current version |
| FixedUpdate.PhysicsFixedUpdate calls | 1–3 per frame preferred; 17 in one frame = default catch-up cap | Not stated | Report figure | The laggier the project, the more physics calls — physics time is a result, not a cause |

## 2. Rendering, GPU Side

For optimization measures see rendering.md; report reading rules see §8 and profiling.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Overdraw (fill multiplier) | Average fill multiplier >3 needs attention (relax to 4 with a skybox); single frame >5 serious | Not stated | Mobile measured | Report figure in the next row |
| Overdraw | ≤ 5 | Not stated | Report figure | Same family, different measure than the row above |
| GPU Bound decision | GPU Clocks × target framerate ≥ GPU max frequency × 80% → judge GPU Bound | Not stated | Decision rule | High CPU pressure masks GPU pressure; an absent wait marker ≠ no pressure |
| GPU cycles budget | Rated frequency × target framerate = theoretical ceiling, then ×80% for thermal budget (e.g. Mali-G76 720MHz@30fps = 24M cycles/frame ceiling, then ×80% for heat; 902MHz@120fps ≈ 7.5M → ×80% ≈ 6M cycles/frame) | Mobile devices (cannot sustain rated frequency) | Decision rule | Clocks not comparable across devices/architectures; fix one standard test device per tier |
| Fragment Shaded reading | 35M–50M/frame ÷ 2.5M pixels (1080×2400) ≈ 14–20 screens → check repeated draws and fullscreen passes | Not stated | Decision rule | Convert to screen counts at the actual resolution |
| Screen-count conversion with upscaling on | Convert by render resolution (not output resolution); count reconstruction pass + history RT bandwidth separately, don't evaluate by output pixels | Not stated | Decision rule | Selection and interactions see rendering.md §3.4 |
| Read Stall / Write Stall | Each < 5% | Not stated | Report figure | High Read → bandwidth pressure; high Write → shrink meshes/control framebuffer |
| Particle system count peak | ≤ 600 (low-end) / ≤ 1000 (mid/high-end) | Not stated | Industry benchmark (report figure agrees) | Same-screen particle count see §4 particle row |
| Playing particle systems (frame peak) | ≤ 50 (mid/low-end, Active basis) | Not stated | Report figure | Read together with "particle rendering <3ms" |
| Visible primitive ratio | 3D scenes ideally ≥50% (about half of most models' faces are culled by orientation); far below = terrain/building large meshes not split | Not stated | Decision rule | Not stated |
| RT spec conventional cap | 1920×1080, ~2M pixels, 32-bit | Not stated | Engineering practice | Clocks normal but bandwidth high → check textures (Mipmap payoff > compression) and RTs |
| Thermal headroom reserve | Reserve 35% performance (a 30fps target must be able to render 40) | Mobile devices (bandwidth bottleneck varies by GPU model, no universal threshold) | Engineering practice | Convert framerate targets for thermal-throttling scenarios |

## 3. UI / UGUI

For optimization measures see ui.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| UI screen open latency (tap → interactive) | < 200ms (prediction baseline) | Not stated | Engineering practice | End-to-end wait including instantiation + data binding + first-frame rebuild; over budget → decompose the load chain per loading.md first, then check rebuild time (UI CPU time, next rows) |
| UI DrawCall (mobile UI peak) | < 40 (red line) | Mobile, screen-switch moment | Mobile measured | DC measure uses Total Batches; don't compare against Profiler DrawCall |
| UI single-screen DC target | 20–30 (<3ms achievable going 64→30) | Not stated | Engineering practice | Beyond that check CanvasBatchIntermediateRenderer.RenderSubBatch |
| Combat UI DrawCall | 40–50 best | Not stated | Report figure | Relaxed tier for combat scenes |
| Vertices per Canvas | < 1000 no split needed; 2000+ split | Not stated | Mobile measured | Calibrate with skill-panel/quest-panel instances |
| UI CPU time | Preferred range 0–5ms (case 0–8.9ms) | Not stated | Mobile measured | PutGeometryJobFence + WaitingForJob high as a pair = sub-thread rebuild wait |
| UI Culling overhead share | 10%–20% | Not stated | Engineering practice | Abnormally high → check hierarchy/element count |
| UI heap memory (UGUI) | ≤ 3MB | Not stated | Mobile measured | 1.3MB heap over 29000 frames is a healthy sample |
| UI heap memory (NGUI) | Total ≤ 30MB, push for 20MB | Cumulative allocation during testing | Mobile measured | NGUI mesh buffers are inherently larger, relax by an order of magnitude |
| Font texture memory | < 10MB (two font sets at +50MB each is a counter-example) | Not stated | Mobile measured | Avoid dedicated font atlases for art/impact text |
| Vertices per text element | > 300 verts breaks batching (DC 2→7 case) | Not stated | Mobile measured | Dynamic batching 300-vertex cap; Outline/Shadow multiply text vertices |
| Cost-effectiveness of moving small sprites into dynamic atlas | Worth it at ~20 DC interleave; not below 10 DC | Not stated | Engineering practice | E.g. 10-player MOBA-class teamfight interleaving |
| Atlas size tiers | Persistent/common 2048/4096; per-feature ≤1024; upgrade to 2048 only at 3×1024 | Not stated | Engineering practice | Part of atlas division conventions; square + power of two (PVRTC hard requirement) |
| Same-screen Atlas count | ≤ 2 | Not stated | Report figure | Not stated |
| Atlas utilization | > 65% | Not stated | Engineering practice | Low effective-pixel share = wasted memory/sampling bandwidth; merge small atlases or tighten atlas conventions |
| Empty Text GC Alloc estimate | Counted at 50 characters | Not stated | Report figure | Report estimation basis |
| NGUI HUD high-frequency text updates | 600 texts on screen, 1%–5% frame updates after throttling acceptable | Not stated | Mobile measured | Throttle updates by movement-distance threshold |

## 4. Memory and Asset Loading

For optimization measures see memory.md / loading.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Reserved Total | 150MB (sub-allocations: textures 50 / meshes 20 / animation clips 15 / audio clips 15 / Mono heap 40 / other 10, MB) | Mainstream Unity games (accounting for 512/768MB low-end Android) | Industry benchmark (2016 figures) | Excludes complex fonts and Text Assets, count separately per project |
| Channel PSS limit | < 200MB | Android channels | Industry benchmark | Channel requirements shift over the years |
| Texture budget | 50MB (case 87MB→50MB) | Not stated | Engineering practice | Prefer strict over loose during development |
| Font memory payoff benchmark | Chinese font assets 50MB→<10MB (font texture threshold <10MB see §3) | Not stated | Mobile measured | Not stated |
| Config table memory | ≤ 20MB (heap residency) | Not stated | Engineering practice | Strategy: serialization choice + object pool + deep capture in Mono mode |
| Streaming Budget | Default 512MB; mid/low-end actual ~200MB; tiers: high 512MB–1GB / mid 200–300MB / low 100–150MB | By device tier | Engineering practice | Same values as the device-tier row |
| WebGL web-game memory | ≤ 256MB (single asset cap ≤1MB) | WebGL | Mobile measured | WebGL-specific tier |
| ES2.0 vs ES3.0 device memory | ~200MB vs ~600MB (measured) | Not stated | Mobile measured | Graphics API tier gap |
| iOS 4GB+ device crash line | 1.8GB (Increased Memory Limit entitlement raises to 2.3GB) | iOS | Industry benchmark | os_proc_available_memory |
| iOS all-device crash share | Macro: RAM 256MB→49–51%, 512MB→53–63%, 1GB→57–68%, 2GB→68–69%, 4GB→77%, 6GB→81%; exceptions iPhone X=50%, XR=63%, 11-series=54–55% | iOS device models | Industry benchmark (historical stats) | Historical data, retest on new models |
| iOS Jetsam crash threshold | Usually <3GB and precise when triggered; stress-test with 3–4GB budget during development | iOS | Mobile measured | Complements the model table above |
| Android 16KB pages | From 2025-11-01 Google Play mandates 16KB-page support for Android 15+ 64-bit apps | Android 15+ | Platform policy | Older engines: minor .so adaptation, no upgrade needed |
| AB granularity cap | ≤1MB (pre-5.3 figure, relaxable after LZ4) | Not stated | Engineering practice | Based on WebStream 4–5× inflation |
| Mini-game single file | 2–5MB recommended (theoretical cap 100MB); 10 concurrent downloads | WeChat mini-games | Platform limit | Overflow is queued |
| Android SerializedFile fixed overhead | 512KB/file; 160 files = 80MB | Android 5.3–5.5 | Mobile measured | Not stated |
| AB merge target | Average 100KB, ~10k files (1GB / 20k files merged is acceptable) | Not stated | Engineering practice | Not stated |
| LZ4 header memory | 2.5MB (a bundle with 7000+ materials) | Not stated | Mobile measured | Not stated |
| AB redundancy floor | 2% (of actual size, Diff Patch criterion) | Not stated | Engineering practice | Not stated |
| Asset count peak | Max count of the same asset in the same frame >1 → suspect redundancy; 2–3 in practice = suspected redundancy | Not stated | Decision rule | Converged from two sources |
| Share of bundles with redundancy | 1/5 (across 411 inspections) | Not stated | Mobile measured (statistical baseline) | Not stated |
| RUUA (UnloadUnusedAssets) single call | 300–2000ms; optimization acceptance 200→50ms (Snapdragon 865) | Not stated | Mobile measured | MMO-class manual trigger interval 5–10 minutes; regular high-frequency calls are a common loading-time culprit |
| WWW WebStream decompression inflation | 4–5× (1MB AB → WebStream 5–6MB, LZMA ratio 20–25%); iOS WWW vs LoadFromFile memory differs 2× | Not stated | Mobile measured | Mitigation = LoadFromCacheOrDownload/CreateFromFile |
| LZ4 vs LZMA memory gap | ~200MB (measured) | Not stated | Mobile measured | Not stated |
| Mipmap extra overhead | ×1.33 | Not stated | Engine-version behavior (verify against target version) | Mipmaps on UI are pure waste; sort by Mipmap to find UI |
| Read&Write enabled | Texture memory ×2 | Not stated | Engine-version behavior (verify against target version) | Not stated |
| ETC2(GLES2)/ASTC+NPOT decode | Degrades to RGBA32, memory ×4 | Not stated | Engine-version behavior (verify against target version) | Cost of a wrong format choice |
| Scene Mesh governance | 200MB scale triggers Memory Pool two rules (pool cap + timeout cleanup) | Not stated | Engineering practice | Not stated |
| Wasted Mono heap | Idle = Reserved − Used; long-term divergence of the blue/purple lines = resident wasted heap (case 40MB) | Not stated | Mobile measured | Avoid one-shot big allocations inflating it |
| UI texture redundancy manual fix payoff | 50–60MB → 20–30MB | Not stated | Mobile measured | Payoff magnitude reference |
| PSS safety line | RAM≤4GB → PSS≤2GB; 4GB devices with PSS>2000MB carry crash risk; PSS≥2000MB session share >30% = warning | Android live monitoring | Live-monitoring figure | Product-level monitoring figure |
| Power red line | Phone average ~3000mW, peak <4500mW (max case 12115mW); GPU bandwidth 7–9GB/s means significant heat | Phone live monitoring | Live-monitoring figure | Heat attribution reference |
| Same-screen particle count | ≤ 400 (same-screen recommendation); art spec: ≤50 per emitter, ≤500 same-screen | Not stated | Engineering practice | A single prefab with 100–200 particle systems is already inadequate (Update ~5ms scale) |
| Camera clipping planes | 0.1–2000 wrecks low-end depth precision | Not stated | Engineering practice | Not stated |

## 5. GC / Mono / Lua

For optimization measures see scripts-gc.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Total Mono heap peak | < 40MB | Mobile games | Industry high-frequency threshold | The high-frequency threshold of the whole table; also see §4 sub-allocation row |
| Mono heap recommended cap (deep-test line) | ≤ 80MB (above → deep-test in Mono mode) | Not stated | Report figure | A different measure from the 40MB red line |
| Mono heap release line (CI) | ≤ 300MB | Not stated | CI release gate | Launch gate, not the daily red line |
| GC trigger interval | ≥ 1000 frames/call (below = allocating too often) | Not stated | Industry benchmark (2018 pass rate only 23.2%) | Manual GC not recommended; doc semantics = return to OS only after six scans find nothing |
| Single heap allocation | >2MB watch / >8MB avoid (fatal); prioritize small per-frame allocations | Not stated | Engineering practice | Big allocations inflate the peak without coming back |
| Top10 allocations combined | < 50MB / 10k frames (average per 10k frames) | Not stated | Industry recommended threshold | Not stated |
| GC fragmentation rate | ~51% (112/219 cases, resident/Reserved ratio baseline) | Not stated | Mobile measured | A baseline, not a red line |
| Allocation rate conversion | 1KB/frame@60fps = 3.6MB garbage/minute | Not stated | Conversion basis | Not stated |
| Coroutine allocation | 10 coroutines@60fps = 9.6KB/s (`new WaitForSeconds` type) | Not stated | Mobile measured | Not stated |
| Lambda closure allocation | 104B/call | Not stated | Mobile measured | IL-level measured magnitude |
| Find closure allocation | 2.5KB/call | Not stated | Mobile measured | Callback capturing a loop variable |
| String concatenation allocation | 5KB/frame (case with other allocations accumulating >90MB/10k frames) | Not stated | Mobile measured | High-frequency hotspot |
| UsedHeapSize conversion | ≈ 10× ManagedObjectSize | Not stated | Report figure | ToLua statistics basis |
| SGen generational parameters | Nursery 4MB / large-object threshold 8KB / >1MB requested from OS and returned after cleanup | Mono 3.2+ (SGen) | Engine-version behavior (verify against target version) | Contrasts with Boehm to explain "the Unity heap doesn't return memory" |
| ReservedUnUsedSize inflation case | 2GB scale (Mono not returning after a big allocation inflates the peak) | Not stated | Mobile measured | Common during config/terrain navmesh loading |
| Memory report fragmentation blind spot | Reports exclude fragmentation; gap vs the real heap can reach 400MB | Not stated | Report figure | Judge thresholds with Profiler.GetTotalReservedMemoryLong |
| Export-method rework and ffi | 903→304ms (~66% saved by export rework); direct ffi calls down to 200ms | PC (i7-4770) | PC measured (re-verify on device) | Lua→C# million calls; ffi payoff depends on JIT state (see scripts-gc.md §6); params ≤4 |
| LuaJIT Interpreter mode | 3–8× faster than vanilla Lua; 100× degradation on JIT failure | Not stated | Mobile measured | Hot-update selection reference |
| il2cpp.so vs libmono | 40MB vs 3MB | Android | Mobile measured | Backend size gap |
| IL2CPP compute overhead | Average 1.5–2× (measured 3×+, same magnitude) | Not stated | Mobile measured | Backend trade-off |
| Burst/Job speedup magnitude | Lookup 16× (2.89→0.045ms); Burst up to 30% faster than C++ | Not stated | Mobile measured | Not stated |
| Empty table size comparison | Lua Table 56B vs Il2Cpp object 72B | Not stated | Mobile measured | Mixed-runtime object cost |
| Lua config tables | Three structures 95/65/24KB; <1/2 size after compression; MAXVARS=200 local cap per scope | Not stated | Mobile measured | Serialization parse ratios 10:4:3 vs Parse |
| Server per-battle logic time | ≤20ms/battle (50ms→13 battles/8 cores cost model) | Server frame sync | Engineering practice | Not stated |
| Frame-sync determinism | Run 10k times with identical inputs; ≥5 desyncs (0.05%) must be fixed | Frame sync | Engineering practice | Not stated |
| Destroyed leak criterion | Destroyed count trending to 0 while rising persistently = leak signal | Not stated | Report figure | Locate via the complement three-snapshot method |
| GOAP parameter caps | Atomic state count ≤64 (long bitmask); A* maxNodeSize default 200 | Not stated | Engineering practice | Not stated |

## 6. Animation

For optimization measures see anim.md / physics.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Animation CPU time (four metrics) | Clip count peak / Animator.Update / Animation.Update / SkinnedMeshRenderer update — check the 5%–95% main range, all <3ms | Not stated | Mobile measured | Not a mean single point, guards against long tails hiding in averages; separate Legacy/Mecanim first |
| AnimationClip memory measure | BlobSize (= Inspector Size) is the device-trustworthy reference; Editor reading = serialized + source file double, untrustworthy | Not stated | Engine-version behavior (verify against target version) | Any memory conclusion must be retested on device |
| AnimationClip compression option | Optimal vs None: 92KB vs 409KB (10-AB measurement) | Not stated | Mobile measured | Not stated |
| Animation AB compression format | LZ4 vs LZMA size 10× (800K+ vs 60K) | Not stated | Mobile measured | Not stated |
| Precision/KR compression payoff | 133s animation 31MB→KR 8MB→further precision cut 3MB (~90% total saving) | FBX imported animation | Mobile measured | Self-built clips skip it; Humanoid gains little (Muscle space already compact) |
| Post-process f3 precision extra payoff | On top of Optimal, dropping scale curves + f3 precision saves another ~40% | Same as above | Mobile measured | Implemented in OnPostprocessModel |

## 7. Physics

For optimization measures see anim.md / physics.md.

| Metric | Reference threshold | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Physics.Simulate CPU mean | < 3ms (also check the 5%–95% main range; case 0.1–3.5ms already high) | Card turn-based mobile game, low-end device example | Mobile measured | A normal mean ≠ no problem |
| Rigidbody count (mobile) | < 50 | Mobile | Mobile measured | Not stated |
| Static collider count | < 100 (lower is better) | Not stated | Mobile measured | A Collider with a Rigidbody = dynamic |
| Dynamic collider count | < 100 (lower is better) | Not stated | Mobile measured | Not stated |
| 100-rigidbody mutual collision benchmark | Low-end < 10 frames = over-budget signal | Low-end device | Mobile measured | Confirm with the Profiler that physics is the real bottleneck first |
| FixedTimestep parameter | Default 0.02 / Maximum Allowed 0.333 (up to 17 calls per frame); no physics at all → 0.05 or 0.1; light physics try 0.033/0.05 | Not stated | Engine-version behavior (verify against target version) | Changing the step affects FixedUpdate frequency |
| MaxTimestep convergence calls | 333→100ms cut physics calls 17→5 | Not stated | Report figure | Catch-up amplification is the "physics gets laggier → laggier" driver |
| ContactOffset | Unity 5.x default 0.01; two colliders within the sum of Offsets count as touching | Not stated | Engine-version behavior (verify against target version) | Smaller values narrow the contact boundary |
| 2D destruction Subshatter Steps | ≤ 2 (usually 1); no runtime real-time shattering (pre-generate) | Not stated | Mobile measured | Real-time generation causes SendMouseEvent hitches + UnloadUnusedAssets time |
| Deform same-screen cap | Device-dependent: Mi 8 45 units stable ~59fps; Galaxy S6 drops from 30, ~27fps at 45 | Device measurement | Mobile measured | N deformers = N mesh copies, check memory |
| Gauss-Seidel iterations | 10+ | Cloth | Engineering practice | Not stated |
| PhysicalQuery parameters | Bucket1 oversized threshold 100m; leaf capacity 8; Dirty Grid Cell 1000/coverage 16/overlap 32; shape efficiency Sphere>Capsule>Box>>Convex>>>>TriangleMesh | Not stated | Engine-version behavior (verify against target version) | Not stated |

## 8. Report Reading Red Lines

General red lines for device reports / Profiler reading; baseline collection and self-test workflow in profiling.md. GPU-side decision rules (GPU Bound / Fragment Shaded / Read&Write Stall / particle counts) see §2.

| Metric | Reference threshold/measure | Platform/tier | Nature | Re-check notes |
| --- | --- | --- | --- | --- |
| Jank frame definition (framerate tracking) | >83.33ms (30fps frame-time baseline) and >2× the average of the previous 3 frames | Not stated | Report figure | Thresholds across tools are not interchangeable |
| Key hitch points | Total function call time within jank frames > 41.67ms | Not stated | Report figure | Not stated |
| Jank tier definitions | Jank = frame time >2× previous-3-frame average and 83–125ms; BigJank > 125ms | Not stated | Report figure | UI hitches have a separate 400–700ms threshold |
| CI release gate | FPS≥28 · jank rate≤5% · memory≤3GB · Mono heap≤300MB; fail = blocked from submission | Not stated | CI release gate | Direct CI blocking |
| CI regression alert | FPS drops >5% / jank rate rises >3% / Mono heap grows persistently without converging over a fixed period → alert | Not stated | CI release gate | Leak patrol: non-convergence for N consecutive days → file a ticket |
| PSS−Reserved gap | Persistently widening = untracked engine-layer memory (Native Heap/driver cache/SDK/file mappings) growing | Not stated | Live-monitoring figure | Cross-device PSS comparison misleads (16GB devices can show PSS tens of MB higher than 6GB — normal) |
| PSS VRAM ladder pit | Android 10/11 refresh PSS only every 5 minutes after boot → a big jump must be traced back 5 minutes | Android 10/11 | Live-monitoring figure | Sampling timing: only manual dumps capture full-frame detail |
| Industry overhead share (2018) | Rendering + UI + logic account for 80% of cost | Industry benchmark | Industry benchmark | Yearly benchmark |
| Industry DC/triangle benchmark (2018) | DrawCall P95<200; Triangle<200k (MMO peak 250k+) | Industry benchmark | Industry benchmark | A separate measure from the ≤250 recommendation in §1 |
| Industry leak rate (2018) | 55% (Lua references the main cause) | Industry benchmark | Industry benchmark | Not stated |
| Texture render utilization (2018) | Average of 50 deeply-optimized projects: 18% failed; 40% loaded but never rendered | Industry benchmark | Industry benchmark | Render-density metric: vertex/pixel waste is quantifiable |
| Art asset spec threshold table | Scene total 50–60k tris / max 100k; single model 300–1500 tris; DC per scene ≤50, total ≤250; hero ≤1500 / boss ≤2000 / elite ≤1000 / normal ≤800 tris; bones 30–35, beyond 40 with care; textures mid-range RPG scene 256, character 128–256; particles ≤50 per emitter, ≤500 same-screen | Mid-range RPG | Art spec | Testability principle: a spec that can't be checked programmatically is a blank spec; 6000-frame baseline covers 700-frame devices |

## 9. Convergence and Deduplication Notes

When the same threshold appears in multiple sections, only one row is kept with natures listed side by side; main converged entries:

1. **Mono peak <40MB**: collected in §4 (sub-allocation) and §5 (first row), kept in §5 first row. ≤80MB (deep-test line) and CI ≤300MB (release line) are **different measures**, kept as separate rows.
2. **GC ≥1000 frames/call**: collected in engineering practice and the 2018 industry benchmark (pass rate only 23.2%), kept in one §5 row.
3. **Single allocation 2MB/8MB**: collected twice, kept in one §5 row.
4. **Top10 <50MB/10k frames**: collected twice, kept in one §5 row.
5. **Particle counts**: same-screen <400 (§4), system-count peak ≤600 low-end / ≤1000 mid-high-end (§2), Playing/Active ≤50 (§2), art-spec ≤50 per emitter (§4/§8) — different magnitudes, kept in §2 (system-count peak/Playing) and §4 (same-screen 400/500) respectively; "particle rendering <3ms" stays in §1.
6. **DC threshold family**: industry recommended ≤250 (§1), low-end main range [0,150] (§1), UI <40 red line / 20–30 healthy zone / combat 40–50 (§3), art spec ≤50/250 (§8) — different measures (total scene DC vs UI DC vs spec), each kept unmerged.
7. **Font <10MB**: collected in §3/§4, kept in §3; the Chinese-font 50MB→<10MB payoff benchmark stays in §4.
8. **Config tables ≤20MB**: two rows from the same source, kept in one §4 row.
9. **Streaming Budget tiers**: same values twice, kept in one §4 row.
10. **Asset count peak >1**: same measure twice, kept in one §4 row.
11. **Overdraw**: fill multiplier >3 / single frame >5 (measured basis) vs report figure ≤5 — same family, different measures, kept as two rows in §2.
12. **WebStream inflation 4–5× / ×1.33 Mipmap / redundancy 2%**: cross-collected within §4, one row each.
13. **Physics four assessment values** (Simulate<3ms / Rigidbody<50 / static+dynamic colliders<100): kept as two §7 rows alongside the physics-parameter tuning family (MaxTimestep convergence calls etc.) (assessment values vs parameter tuning).

**Not collected**:

- The Unreal-side threshold table (mid-range usable memory, incremental-GC per-frame soft budget, TaskGraph thread counts, etc.) is UE product data — excluded from the Unity tables.
- Single-case numbers (soft-shadow share benchmarks, SSR timing, Deform/Cloth device comparisons, single-point GC experiments, etc.) are mostly one-off measurements rather than citable thresholds; excluded except device-dependent rows (Deform same-screen cap).

## 10. Supplementary Thresholds

| Metric | Threshold | Measure and troubleshooting direction |
| --- | --- | --- |
| Texture L1 Cache Miss | **< 15%** (recommended cap) | GPU texture-cache hit-rate assessment; when over, check in order: texture filtering (disable anisotropic/trilinear) → Mipmaps enabled → compression format (ASTC has a high hit rate, see memory.md §②). Related pit: TextureArray neighbors with different texture IDs can drive L1 Miss to 77% (cache-miss-and-simd.md §2 TextureArray failure mechanism). |

> Collection note: added alongside the §2 rendering-GPU threshold family; sourced from UWA GOL GPU Counter measurements, not official Unity documentation values.
