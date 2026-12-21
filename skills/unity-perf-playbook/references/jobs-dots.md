# Job / Burst / DOTS & Script Backend Playbook

> For the Unity execution-model layer: when computation is worth moving to Worker threads (Job/Burst), the ECS/DOTS route for large-scale homogeneous compute, and the engineering side of the IL2CPP/AOT script backend.

## 1. When to Use Job/Burst: Decision Preconditions

- **Fix data organization first, then add Burst.** Measured ladder (200 cubes × 400 lookups): raw `World.Active.GetLookup` 2.89ms → halved lookups 1.31ms → lookups hoisted out of the loop with pre-organized data structures 0.718ms → plus Burst **0.045ms**. Burst still yields order-of-magnitude gains on already-optimized code, but the data-organization rework is a precondition — reverse the order and the gains get eaten.
- **DOTS is not a silver bullet.** Business logic should stay in regular Mono/IL2CPP C#; DOTS is only for **large-scale homogeneous compute** (massive entities, swarm simulation, bulk matrix ops). Decision criterion: only worth evaluating when thousands of same-type units are on screen, or per-object per-frame loops become hotspots.
- **Existing Job-ification precedents**: moving skinning bone-matrix computation to Worker threads + early dispatch can compress main-thread cost to single-digit percentages of the original (anim.md §2.1); Job-ified cloth solving beats the plugin route by several times (physics.md §2.1). These are the "no DOTS, Jobs only" middle tier.

## 2. Jobs Execution Model: Mechanics and Interpretation Pitfalls

- **Jobs are a scheduling framework, not a programming framework.** Logic is encapsulated in a Job that the engine schedules onto Worker threads; cross-thread data must go through NativeContainers (`IJobParallelFor` etc.) — plain managed types outside containers are all copies (marshalling overhead), not shared memory.
- **Read the Timeline thread view in the Profiler.** DOTS/Job load lives on Worker threads — **a high main-thread frame rate doesn't mean no bottleneck**; use the Timeline view to see Job placement and inter-core load. Breakpoint debugging and `BeginSample` need `[WithoutBurst]` to take effect.
- **High RenderThread ≠ rendering pressure**: it may be waiting on MeshSkinning/Cloth Jobs (rendering.md §1.2); under the multithreaded rendering package the main thread only sees RenderLoopJob while real submission cost is hidden — test with the non-multithreaded package.
- **EntityCommandBuffer has a one-frame delay.** ECB commands don't execute immediately; ECBSystem replays them next frame. Classic pitfall: an entity created via `ECB.CreateEntity` inside a Job only exists next frame, so follower logic depending on it lags one frame. Any "entity created this frame, read this frame" requirement needs explicit ECB timing checks; recommended: create a Tag entity placeholder first, let ECB only migrate.
- **Scale reference**: 128,000 entities running normally at ~85fps on a mid-range PC; 10,000 flying swords sortieing still ~60fps — ECB+Jobs supports large-scale entities; but the case pitfalls mostly came from "carrying GameObject habits into ECS".

## 3. DOTS/ECS Route: Data Organization and Architecture Essentials

- **Cache hits determine traversal efficiency**: traversing a 2D array row-wise (contiguous memory) vs column-wise (jumping access) can differ by tens of times; the essence of ECS gains is re-composing random access into linear access. Components are organized as homogeneous contiguous arrays (Chunks); Systems traverse arrays, not objects.
- **Structs simulate polymorphism**: ECS components can't inherit; align each subclass's field layout into one struct (common header + per-state fields), interpret memory by a state field — a "polymorphic state machine" with value types and zero GC.
- **Pass data between Systems via message entities / DynamicBuffers**: don't depend directly on another System's intermediate results; write inputs/outputs as DynamicBuffers attached to message entities, rely on System dependency order for timing — naturally Job-friendly.
- **Gains from logic/presentation separation**: the same logic runs on client/server (no rendering, no GameObjects); deterministic replay supports recordings and reconnection; cross-endpoint consistency is verifiable; logic is unit-testable. Logic frames advance at a fixed step; when presentation drops frames, catch up — the catch-up loop must have a cap.
- **Pre-cache Entity references inside Systems**: pulling the full entity list every time is an anti-pattern (case: 500 entities fully fetched = ~10ms init overhead); cache references, refresh incrementally.
- **Server cost red lines measured per match**: the same logic on an 8-core server, 50ms/match → 13 matches per machine; compress to 20ms/match → machine count halves. Measure pressure lines by per-match logic cost, not process frame rate.
- **Consistency verification**: lockstep-type systems across endpoints — run 10,000 times on identical inputs; inconsistency above ~1.5% of runs must be fixed (industry convention).

### 3.1 General optimization techniques: cache-friendly data access

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> The mechanism-level expansion of §3's first point "cache hits determine traversal efficiency" — the principles are not ECS-specific; they apply to any data-intensive traversal.

- **Collect only the data you care about, and let the whole block enter fast cache**: when a System executes, collect only the Components it cares about — the CPU runtime loads that whole contiguous block into fast cache, reducing Cache Miss counts and raising hit rates. The counterexample is "object habit": touching one field drags the entire object graph into cache. ECS pairs extremely well with SIMD data-intensive architecture, stacking further gains.
- **Beware indirect pulls from high-level APIs**: property access like `transform.position` adds all of the GameObject's related data to cache, wasting precious cache space; under ECS only the Position field enters memory. General rule: **the "higher" the access path, the more irrelevant data gets dragged into cache along the way** — hot loops should grab raw data first (component fields / array elements), not object property chains.
- **The storage hierarchy determines hit value**: memory → L3 → L2 → L1, access latency drops by orders of magnitude per level (the smaller the cache, the closer to the CPU, the faster, and the smaller the capacity); the CPU predicts lookups level by level and goes to memory itself on a Miss. Access locality (temporal + spatial) decides which level data lands on — this is the root cause of "row traversal vs column traversal differing by tens of times".
- **Access by ID / contiguous order**: data-oriented memory layouts are naturally tight and fit modern CPU cache mechanics; ECS references entities by ID rather than pointers, so multiple Jobs accessing the same entity in parallel avoid Data-Race while keeping the access stream contiguous and avoiding cache thrash. Brute traversal (just looping, no optimization) is natively cache-friendly and fast; conversely, spatial structures like quadtrees scramble cache order — the algorithmic complexity drops, but CPU execution may not get much faster (both important sorts in ray-tracing pipelines exist to arrange data).

## 4. Burst and the Compilation Pipeline

- **Burst is LLVM-based**; official line: "up to 30% faster than C++ at best" (aggressive optimization + register allocation).
- **Burst compiles IL2CPP pipeline output** — the IL2CPP baseline (compute averaging 1.5–2× vs Mono) is a precondition; Burst gains are discounted on Mono projects.
- **IL2CPP's memory dividend**: unlike Mono, IL2CPP can return GC-free memory to the OS — the "heap only grows" red line can be relaxed one notch under IL2CPP (cross-check: scripts-gc.md §2 backend comparison).
- **Four reasons behind Mono's retirement**: licensing / performance / maintenance cost / 64-bit support; the official direction is IL2CPP + Burst. This grounds "backend selection", not "migrate immediately".

## 5. IL2CPP / AOT Engineering

### 5.1 Backend decision chain

- **Decision order**: 64-bit store policies → Android forces IL2CPP; iOS is AOT-only. Without C# DLL hot-update needs, ship Mono at project start and IL2CPP for the release.
- **With C# hot-update needs**: under IL2CPP use HybridCLR (runtime level) or ILRuntime (interpreted, a big performance step down); when a third-party VM's metadata doesn't reach IL2CPP, the supplementary-metadata mechanism supports AOT generics.
- **Size comparison caveat**: Android `libil2cpp.so` 40MB vs `libmono.so` 3MB — **comparing raw sizes is meaningless**: the former contains all logic compiled to C++, the latter is just the VM; the main driver of IL2CPP package growth = the C#→C++ code explosion, continuously improving in newer versions.
- **Why IL2CPP PSS exceeds Mono**: 64-bit + generic expansion shows up in Code / Native Heap / Private Other (cross-check: memory.md §① taxonomy); on iOS, managed large arrays live in the VM_ALLOCATE region — switch Instruments to All VM Regions.

### 5.2 Stripping and build pitfalls

- **Strip Engine Code trade-off**: checking it strips Engine Code too; official line: "enabling it reduces code size; if something breaks, turn it off". **Enable with care on reflection / hot-update projects**.
- **IL2CPP size-reduction checklist** (memory and package wins): 1MB C# ≈ 3MB IL2CPP binary; remove unused Built-in Packages; reduce Lua Wrap generation; link.xml preserves down to class level; Managed Stripping Level=Medium (High is harsher but riskier); iOS ARM64 only; strip symbols but keep symbol.zip. Start mid-project, not near launch.
- **Xcode incremental-build pitfall**: after IL2CPP codegen, unchanged C# but touched mtimes on files like `Preprocessor.h` trigger a full recompile — sync by content diff (svn/diff tooling) to bypass.
- **Benchmarking tools go blind on the backend**: some commercial reports lose resource-management, GPU-performance, and heap-memory detection in IL2CPP mode — **tests covering those three must build with Mono**, otherwise it's a data blind spot (general principle: when switching backends, confirm the monitoring chain is still alive).

## 6. Common Misconceptions Checklist

1. **High main-thread frame rate = no bottleneck** ✗ — Job load lives on Worker threads; read inter-core load in the Timeline view.
2. **DOTS makes it fast** ✗ — fix data organization first, then Burst; business logic stays in regular C#, DOTS only eats large-scale homogeneous compute.
3. **Accessing managed objects freely inside Jobs** ✗ — everything outside containers is copy marshalling; cross-thread data goes through NativeContainers.
4. **ECB.CreateEntity readable the same frame** ✗ — replayed next frame; timing-sensitive logic creates placeholder entities first.
5. **libil2cpp.so bigger than libmono.so = IL2CPP is bloated** ✗ — the former contains all logic code, the latter is just the VM; different denominators.
6. **The heap only grows under IL2CPP too** ✗ — IL2CPP can return memory to the OS (Mono 2.x is the grow-only one); read the red line per backend.
7. **Burst works the same on Mono projects** ✗ — Burst compiles IL2CPP pipeline output; the IL2CPP baseline is a precondition.
8. **Strip Engine Code, just enable it** ✗ — enable with care on reflection/hot-update projects; first reaction to breakage is disabling it and retesting.

## 7. AoS/SoA and the Cache Mechanism Layer (supplement)

> Source: corpus merge list A5/B9/B14/B15 (added 2026-12). The original corpus files were removed with the case-library; only entry conclusions remain. For tool selection and texture-cache conclusions at the cache-mechanism layer, see cache-miss-and-simd.md §2, §3.

### 7.1 AoS/SoA boundary conditions (A5)

<!-- source: data/forum/topics/890905-if-soa-is-faster-than-aos...md L100–114 (DreamingImLatios)；751653-...fibonacci-man.md L36–40 -->

- **Prefetch stream exhaustion**: hardware prefetchers track a limited number of access streams; above ~8 components, interleaved/multi-stream access defeats prefetching — use XXXXYYYY_ZZZZ-style blocked interleave layouts so each stream stays contiguous.
- **Random-access amplification**: after pure AoS → multiple SoA arrays, random access at the same index produces cache misses × array count; only sequential traversal harvests the SoA dividend.
- **Counterexample**: small structures with high-frequency read/write, like animation blending — AoS type punning (whole-struct reinterpret) actually wins. SoA is not unconditionally faster.
- **Burst's positioning**: it makes SoA + SIMD easy to write (vectorization done by the compiler), not a replacement for data-organization decisions.

### 7.2 ECS cache-friendly mechanism layer (B9)

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> The mechanism-level expansion is merged into §3.1 "General optimization techniques: cache-friendly data access" (same source corpus); only the B9 entry pointer and incremental conclusion remain here.

- **ID access avoids Data-Race**: Entities are referenced by ID rather than pointers, so multiple Jobs accessing the same entity in parallel need no locks — ECS's unique advantage over OO pointer traversal (not expanded in §3.1).

### 7.3 DOTS sequential layout and traversal style (B14/B15)

<!-- source: …/articles/EDU_LogicalTree.txt L32；UWA_LCTree.md L40；data/forum/topics/759761...md L72 -->

- **Sequential layout raises hit rates**: logic-tree/DOTS data laid out in access order improves cache hits (cross-checks with §1 data-organization-first and cache-miss-and-simd.md §1 "traversal order > data structure"; that section also carries the DOTS gains formula).
- **Quantified boundary of DoD gains**: for single objects, OO is only slightly slower; the order-of-magnitude gap opens only with massive homogeneous objects — don't rush into full DoD conversion at small scale.