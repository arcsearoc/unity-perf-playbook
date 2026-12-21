# Script & GC Performance Optimization Playbook

> A performance optimization playbook for the Unity managed-script layer (C# / Lua): CPU and allocation hotspots, GC mechanics, Mono heap leaks, Lua bridging, ffi high-performance paths, and common misconceptions. No commercial diagnostics dependency — every principle and localization technique lands with Unity Profiler, Deep Profiler, and custom instrumentation.

## 1. CPU and Managed Allocation Hotspots

### Measure first, act second

Script-layer optimization has three orthogonal measurement axes, all sharing the "split by function + reverse-stack localization" methodology:

1. **CPU time**: function call stacks (Profiler CPU module or Deep Profiler per-frame data).
2. **Heap allocations**: allocation call stacks (GC Alloc column / Deep Profiler allocation view).
3. **Object reference residency**: object counts, sizes, and reference roots in snapshots (see §3).

Managed-code cost appearing in the CPU-time Top 20 or an allocation report demands attention. Two general localization techniques:

- **Reverse stack analysis**: a forward stack needs dozens of levels opened before the real heavyweight sub-function shows; switching to reverse (surfacing the most expensive deep sub-function to the top) hits the bottleneck directly. Applies to both CPU and heap-allocation analysis.
- **The three heap-allocation looks**: ① look at allocation peaks; ② look at sustained allocations — per-frame allocations accumulate toward GC most easily and rank first in priority; ③ in reverse order, look at parent nodes with high allocation shares.

**Industry benchmarks (experience-based references; re-validate per target device)**: allocation-call-stack Top 10 functions, managed allocations combined < 50MB per 10k frames; a single function's single allocation >2MB warrants caution, >8MB should be avoided (fatal). Allocation-rate conversion: 1KB/frame of temporary allocation @60fps ≈ 3.6MB garbage/minute — unacceptable on low-memory devices.

### Candidates and confirmation methods

| Candidate | Confirmation | Minimal treatment |
|---|---|---|
| Single Update/event/coroutine with high self time | custom markers to split stages; confirm instance count and call frequency | down-clock, reduce work, or change the algorithm; don't just move the method |
| Many MonoBehaviour callbacks | separate engine-callback cost from real script work | consolidated management or on-demand enabling; verify execution order and lifecycle |
| GetComponent/Find on hot paths | confirm per-frame or high-frequency calls, not one-off Awake/Start | cache stable references or register explicitly; handle destruction and replacement |
| LINQ, iterators, delegates, strings allocating | turn on allocation call stacks; confirm the exact statement and per-frame bytes | single-pass rewrite, cached results, or buffer reuse; preserve semantics first |
| Instantiate/Destroy peaks | same-frame counts, initialization sub-calls, subsequent GC | pool only when reuse pays; define caps and full reset |
| async/await or events hiding hotspots | check continuations, closures, subscriptions, return thread | cut pointless async and duplicate subscriptions; verify timing |

### Mechanics of the four big allocation sources

- **Delegates/closures**: anonymous functions capturing nothing are compiled by the compiler into a static method + static delegate field (`<>f__mg$cache0`-class) — newed once, cached forever, zero allocation; the test is `((Delegate)action).Target == null`. Once an outer variable or `this` is captured the compiler can't staticize it, and every call news a delegate object (IL-level measured magnitude ~104B/call); a `Find(t => t.Num < i)` closure capturing the loop variable measures ~2.5KB/call. Two AnonStorey traps: loop captures all point to the final value; a conditional branch may not be taken yet the allocation already happened (the first IL instruction constructs the AnonStorey). Seven List functions — Find/FindAll/ForEach/RemoveAll etc. — all take delegate parameters and are easy offenders.
- **Anonymous delegate identity trap**: `AddListener(_ => Test())` followed by `RemoveListener(_ => Test())` are two different instances — the removal is a no-op, and the callback multiplies across repeated Enable cycles. Any paired Add/Remove delegates must cache the same instance.
- **Strings**: interning only recognizes compile-time literals; strings produced by runtime concatenation/parsing aren't automatically reused (`==` true but `ReferenceEquals` false). Strings are immutable → hot-path concatenation is heavily penalized: cache and reuse concatenation results; keep concatenation out of core loops; large embedded literals in code (script/config text) are permanent un-releasable waste.
- **Coroutine YieldInstructions**: `new WaitForSeconds`-class calls allocate a YieldInstruction subclass object per use (16B scale; 10 coroutines @60fps ≈ 9.6KB/s) — all should be statically cached and reused.

### Misconception clarifications

- **GetComponent is not "reflection"**: it's an engine-internal native lookup (with a cache hierarchy), costlier than direct field access but still engine implementation; `FindObjectOfType` is the whole-scene-scan-every-time anti-pattern.
- **`new WaitForSeconds` is object allocation, not "boxing"**: the fix is reusing static instances, not "avoiding boxing".
- **Whether LINQ allocates depends on the specific operation, type, and implementation**: "LINQ = allocation" isn't a blanket claim; confirm with allocation call stacks on the exact statement.
- **Measurement itself should be zero-overhead**: custom instrumentation wrapped in `[Conditional("...")]` or `#if` so release builds don't compile it — the general paradigm for "instrumentation that doesn't hurt performance"; a runtime-only switch doesn't count.

## 2. GC Mechanics and Pause Spikes

### Mechanics: why Unity's GC looks like this

Unity's managed layer uses the **Boehm-BDW (mark-sweep, non-compacting, non-generational)** collector embedded in Mono/IL2CPP. Four mechanical details explain every downstream optimization decision:

1. **Triggers and cost**: fires automatically when heap allocation runs short, plus forced invocation from code. Two problems = stop-the-world pause peaks + **fragmentation** from being non-generational and non-compacting. Fragmentation has twin effects: residency grows share by share, and GC runs more often as it goes.
2. **Allocator tiers**: the smallest allocation unit GRANULE=16B; small objects cap at 128×16=2048B; ≥2048B are large objects allocated in whole 4KB multiples. Free lists are organized in 4KB blocks, splitting larger blocks on lookup failure (half used, half back to the pool).
3. **The allocation-failure chain**: no contiguous block found → run GC first → still short → grow the heap. Unity **rarely releases pages after growing** and the interval is unpredictable — don't expect system memory to fall right after GC.
4. **Non-generational → every scan covers all managed objects**: the more references on the heap, the dearer each GC; the resident object scale is itself a GC cost factor — **controlling residency controls GC cost**.

### Classify symptoms first

- **High allocation rate**: only increases GC frequency; **not a residency leak**.
- **GC pause spikes**: confirm trigger points, allocation context, and Incremental GC settings.
- **Rising managed residency**: multi-snapshot comparison of object counts, sizes, and reference roots (§3).

**Incremental GC's precise positioning**: spreads work across frames to smooth single-pause peaks — it **doesn't make GC overall faster and doesn't repair fragmentation** (on by default since ~Unity 2019.1). It's a pause smoother, not a fragmentation cure, and certainly not "GC optimization" itself.

### Frequency and magnitude — experience-based references

- GC trigger interval ≥1000 frames/call (device-measured rule of thumb): below that means allocating too often. Two "official intuitions" both fail in measurement — frequent manual `GC.Collect` doesn't reduce stutter, it creates it; growing the heap to avoid GC is dodgy — the correct move is lowering heap allocation.
- More worth prioritizing than "some big GC" are **small allocations happening every frame** (accumulating into GC triggers).
- Fragmentation-rate baseline: measured cases show residency/Reserved ratio fragmentation reaching ~half (112MB/219MB ≈ 51%); the more frequently objects allocate and free, the closer actual occupancy trends to fragmentation volume. Three fragmentation countermeasures: ① remove temporary allocations from hot paths (string concatenation / container growth) ② pool frequently created/destroyed objects ③ preallocate predictable container capacities.

### Treatment rules

1. **Take multiple snapshots at the same stable point**, distinguishing three shapes: **transient peak** (a one-off surge during loading that falls back), **cache high-water mark** (rises to a plateau and stays — legitimate residency), **monotonic leak** (keeps climbing without falling). Only the third is a leak conclusion, and it needs the "why wasn't it destroyed" drill-down attached.
2. Lowering allocation prioritizes proven hot paths; pooling must cap capacity and handle cross-scene references.
3. Don't make runtime-forced `GC.Collect` / `UnloadUnusedAssets` the default fix: they can create long frames and can't save still-referenced objects. The legitimate shape is a **safe-window job flow** — during loading/return-town/combat-pause windows, actively disable GC or switch to incremental, restoring after; stopping GC during combat then requires one full collection on scene exit (the "stop–resume–full-collect" rhythm).
4. **Backend and Reserved**: whether Reserved falls back depends on the backend combination — Mono 2.x/.NET 3.5 only grows; .NET 4.x can shrink (not often); IL2CPP can shrink. And Unity lowering Reserved doesn't mean system memory (PSS) releases immediately. For "high heap memory", confirm the backend first, then judge whether Unused is reclaimable.
5. **Verification reads together**: GC pauses, allocation rate, steady-state memory, loading peaks, and system memory — cutting one while significantly raising another needs re-weighing.

### An easily overlooked root cause

Oversized startup/loading allocations (large config-table byte[], NavMeshes, etc.) inflate the heap in one go; even after GC it isn't returned to the system, and unused Reserved can reach GB scale (device-measured). The fix direction = compress startup/loading peak allocations. Startup-period allocations often have no stack to inspect in normal captures — capture from process start to trace the source.

## 3. Mono Heap Leak Patterns

### Five reference-root classes

Rising residency = some root path keeps an object uncollectable. Walk the five high-frequency classes along reference roots:

1. **Events**: subscribed but never unsubscribed — the event holds the delegate, the delegate captures the subscriber.
2. **Static collections**: static Lists/Dictionaries that only grow.
3. **Closures**: delegates/lambdas capturing large objects, held by long-lived owners.
4. **Caches**: write-only cache dictionaries without eviction (check "cache high-water mark" for legitimate residency).
5. **Unreleased handles / un-unloaded assets**: Lua references, native handles, paired Material/RenderTexture resources created but never released.

Localization: multi-snapshot comparison + reference-root backtrace. For each suspect object answer "**why wasn't it destroyed**" — if you can't answer, localization isn't done.

### Fake-null: destroyed objects masquerading as null

UnityEngine.Object is a two-part "C# wrapper object + C++ native entity" with overridden `==`/`Equals` — **a destroyed object compares true against null**. So when the C++ entity is destroyed but the C# wrapper is still held by a static container, `obj == null` liveness checks all misjudge.

**The test**:

```csharp
// obj == null while the wrapper object still exists → C++ destroyed, C# residue (fake-null)
if (obj == null && (obj as System.Object) != null) { /* leak */ }
```

Walk the bridging layer's object indexes (objectsBackMap / ObjectTranslator / ObjectCache etc.) collecting objects matching that condition — that's the residue list.

### Reference-chain backtrace method

Starting from the **Lua Registry or _G**, recursively traverse tables/functions/userdata to find all "fake-null userdatas" (hijacked destroyed C# objects), then walk the holding relations **in reverse, listing reference chains** up to _G/Registry, landing on concrete Lua objects/code files. Likewise on the C# side, backtrace from static containers and event multicast delegate chains to the subscribers.

### Allocation-numbering diff

Solves the "bidirectional references, GC won't collect, leaving only guesswork" pain:

1. When an object enters a pool, issue an **auto-increment allocation number**, recording both stacks — C#-side `StackTraceUtility.ExtractStackTrace()` + Lua-side `debug.traceback()`.
2. Mark two moments (e.g. A at 100, B at 150).
3. Force GC, then walk the surviving pool — objects in [100,150] are new in that window; analyze their reference chains — the introduction site is directly visible.

### Blind spots in cleanup logic

- **Deactive components don't fire OnDestroy**; more insidiously, a **GameObject destroyed without ever activating doesn't call OnDestroy** (Awake must have fired). All OnDestroy-based unbinding/cleanup fails here. Remedies: a root-node management script actively clearing children on Destroy, a parent actively SetActive once, an editor scan of Prefab activation states.
- **Leak hunts must be long tests** — leaks are sand-by-sand-by-sand; short windows show nothing.

## 4. Lua–C# Bridging Overhead

### The truth about one line of code

`go.transform.position = pos` under Lua bindings walks: multiple property gets → stack push → C#↔Lua type conversion → dictionary object lookup → member lookup → temporary userdata return. In the extreme case it compresses to `lua_isnumber + lua_tonumber` ×4 — which explains why **crossing counts are worth optimizing more than Lua-side logic volume**.

### Object indexing and the temporary-object trap

The C side can't operate on C# objects directly, so mainstream solutions (xLua/ToLua/SLua) represent objects with integer IDs, with C#-side dictionaries (ObjectTranslator / ObjectCache / objectsBackMap) maintaining ID↔object mapping:

- Every parameter/member call carrying an object needs one dictionary lookup.
- **Temporarily returned objects** (e.g. `.transform`) not continuously referenced on the Lua side get GCed immediately, their dictionary index deleted; fetching again runs the whole preparation suite — the giant trap of repeated allocation + GC. High-frequency paths should cache object references so temporary cross-boundary objects don't keep living and dying.

### Parameter marshal tiers (experience-based references)

| Tier | Parameter types | Reason |
|---|---|---|
| Severely avoid | Vector3/Quaternion-class Unity value types, arrays | structural conversion/marshalling per crossing |
| Moderately bad | bool/string/various objects | non-Blittable, marshal needs conversion; strings also managed-heap copies + utf8/16 translation |
| Recommended | int / float / double | passed directly on the stack |

- **Parameter count ≤4**: a function with a dozen parameters called hundreds of times per frame shows 10ms-scale loss (PC baseline measured; re-validate on device).
- **out parameters replacing complex return values**: `Vector3 GetPos(obj)` becomes `void GetPos(obj, out x, out y, out z)` — export code drops from "get field + convert each to float" to "check number + take number".
- **Value-type return caching trap**: in some binding implementations, returned objects' indexes are cached, but **value types mint a new index on every return**; custom value types (not builtin-special-cased like Vector/Color) cache one extra Table on the Lua side per crossing — `obj.transform.position = LuaVector3.New(...)` creating and collecting a Table every frame is a common cause of per-frame small allocations.
- **Reflection mode matches by Field only**: xLua-class frameworks' reflection mode doesn't recognize Properties on custom structs passed as parameters (Vector3 works because XYZ are Fields); frameworks with both reflection and code-generation modes must design cross-boundary structures by Field.

### Delegate/closure bidirectional references

A Lua function assigned to a C# event/delegate forms a bidirectional reference (details in §5); a nulled C# delegate with an undisposed LuaFunction still leaves residue. Governance: paired register/unregister must hold the same instance; the C# side records "which objects reference the delegate" and cleans periodically.

### Static export + self-managed IDs

Static functions skip object/metatable lookups; going further, pass an int ID instead of an Object, with C#-side arrays (better than dictionaries) recording ID↔Object and self-managing lifetime — **solving performance and leakage in one move**.

### Measurement and selection principles

- Measure separately: Lua's own time, C#↔Lua crossing counts, parameter marshalling, delegates/closures, GC — five sources, not lumped into one attribution.
- Lua-side call statistics: `debug.sethook` or modify the code generator to insert counters in each Wrap function (conditional compilation, zero release overhead); the C#→Lua direction hooks into LuaFunction.Call.
- **Runtime variance is huge — trust Release-like data on the target device**: JIT availability, binding implementation (reflection/code-gen), and platform limits all differ; Editor data and historical article rankings don't transfer directly.
- **Switching runtime (xLua/ToLua/SLua/other) is an architecture decision**, not decided by any single historical performance article — reduce crossing counts in the order above first, then talk switches.

## 5. The Five Lua-Side Leak Sources and the Destroyed Criterion

### Mechanics

Lua holds a C# reference → the bridging layer's index dictionary pins it → the C# object is Destroyed but Mono-heap residue remains. The Lua side recycling a userdata doesn't mean the C#-side index and object are released, and vice versa — **each end runs its own incremental GC at its own rhythm**.

### Five sources

1. **Lua globals (_G) holding objects directly**: including variables that accidentally entered _G via a missed `local` — both a leak source and a performance loss (global lookups are slow). Backstop with static-check tooling (Luacheck-class).
2. **Global management Tables holding objects**: MVC Ctrl/Model layers caching Views/objects — put references in objects that get nulled (the View side), not in global managers.
3. **Lua functions assigned to C# events/delegates**: bidirectional references — without unsubscription, neither side collects.
4. **Lua anonymous functions registered with C# proxies**: the registered function is held by the C# proxy; LuaGC can't collect it alone — don't register long-lived anonymous functions; let C# Dispose proxies on a timer.
5. **C# delegate nulled but LuaFunction undisposed**: nulling the delegate field only breaks the C#→Lua side; the undisposed LuaFunction itself stays pinned by the bridging-layer index. Fix: a delegate manager recording which C# objects reference each delegate + periodic cleanup.

### The IClear cleanup pattern and its blind spots

Give C# classes that registered events a unified cleanup interface (IClear pattern), called from OnDestroy to unbind. Two pitfalls:

- **Deactive components don't fire OnDestroy** — `GetComponentsInChildren<IClear>(true)` plus a manual sweep, with a globally uniform Destroy wrapper function.
- **GameObjects destroyed without ever activating don't call OnDestroy** — every OnDestroy-based cleanup has this blind spot (see §3).

### The Destroyed criterion

Count objects in the bridging-layer Cache that are "Destroyed but still indexed" (C++ destroyed, C# residue — identified with the §3 fake-null test):

- **Theoretical target: trending to 0**.
- **Sustained rise = leak**; combined with object-reference comparison at two sampling points, localization sharpens to the exact reference chain.
- Leak hunts must be **long tests** (scene in/out, repeated UI open/close loop stress).

### Dual-end GC rhythm gap: rule out fake leaks first

Diagnostic order: **run one Lua GC first, then read the Mono curve**.

- Mono rises and falls back after Lua GC → not a C# leak — the two ends' reference counts are out of sync. Remedies: ① raise Lua GC frequency (the Lua side can't perceive how much small userdatas weigh on the C# side; dumbly raising frequency is the simplest effective method); ② periodic Tick sweeps detecting destroyed objects, nulling them out.
- Still not falling after Lua GC → only then enter real-leak hunting (§3 reference roots + reference-chain backtrace).

## 6. ffi and High-Performance Paths

### The optimization ladder and magnitudes (PC i7-4770 / JIT off measured convention, million Lua→C# calls; re-validate on device)

A same-task ladder benchmarked against `go.transform.position = pos` (each step independent, stackable):

| Step | Time | Notes |
|---|---|---|
| Start: full property chain + passing Vector3 | 903ms | baseline |
| Member function taking Vector3 | 539ms | one fewer cross-boundary property access |
| Parameters split into three floats | 343ms | avoids value-type marshalling |
| Static export + ID + three floats | 304ms | self-managed object indexing, skipping object/metatable lookups |
| **ffi direct calls** | **200ms** | another ~1/3 saved over the previous step (measured in JIT-on context; ffi gains depend on JIT state, below) |

Magnitude conclusions: the export-rework journey (903→304ms) saves ~2/3 total; ffi saves another ~1/3. The rework cost is tiny and needs no runtime switch — **fix the interface shape first, then consider ffi**.

### Why ffi is fast — and when it isn't

- **Principle**: ffi provides C prototype declarations so LuaJIT generates machine code interacting with C directly, skipping the binding layer's stack-push/dictionary/marshal suite. The Lua↔C# ffi path = Lua calling a self-registered C function-pointer ID table (C# side registers via `Marshal.GetFunctionPointerForDelegate`, Lua side calls by ID).
- **Double-edged sword**: ffi is fast only with JIT on. On JIT-banned platforms (iOS/PS4/Xbox — the OS forbids executable memory) Interpreter mode actually slows down — **platform switches are mandatory** (`if jit then jit.off(); jit.flush() end`-class).
- **LuaJIT Interpreter mode** is itself a solid choice: cross-platform stable, behavior close to native Lua, measured 3–8× faster than native Lua on average. JIT mode can fail into being slower (consecutive executable-memory allocation failures, register shortages, unsupported bytecodes) — going to JIT must verify hit rates with `jit.v` verbose output.
- C fallback and JIT don't stack: the more C-path calls, the less JIT can optimize.

### Parameter conventions

Frequently called export functions take **≤4 parameters**; high-frequency value types (Vector3 etc.) prefer the "split floats / ID + static function" shape, resolving marshalling once on the C side.

## 7. Common Misconceptions Checklist

1. **GetComponent = reflection** ✗ — engine-native lookup with caching; `FindObjectOfType` is the per-frame full-scene-scan anti-pattern.
2. **`new WaitForSeconds` = boxing** ✗ — it's YieldInstruction object allocation; the fix is static reuse.
3. **LINQ always allocates** ✗ — depends on the operation, type, and implementation; confirm with allocation call stacks.
4. **High allocation rate = leak** ✗ — high allocation rate only raises GC frequency; leaks need reference-root evidence.
5. **Incremental GC makes GC faster / cures fragmentation** ✗ — it only spreads pauses across frames; fragmentation is treated by removing temporary allocations, pooling, preallocation.
6. **GC.Collect is the default fix** ✗ — creates long frames and can't save referenced objects; use it only in safe-window job flows.
7. **`obj == null` tests Unity-object liveness** ✗ — destroyed objects compare true against null; use the fake-null test.
8. **System memory should fall after GC** ✗ — Mono-side heap growth rarely returns pages; whether Reserved falls also depends on the backend (Mono 2.x grows only, IL2CPP can shrink), and system PSS lags further.
9. **Lua GC done means C# is clean** ✗ — each end collects incrementally at its own rhythm; run a Lua GC first, then read the Mono curve, to rule out fake leaks.
10. **OnDestroy cleanup always runs** ✗ — deactive components and never-activated GameObjects don't fire it; parent-side active cleanup is the backstop.
11. **Anonymous functions pair up for Add/Remove** ✗ — two different instances; the removal is a no-op; cache the same delegate instance.
12. **Nulled delegate = LuaFunction released** ✗ — also Dispose it and remove the bridging-layer index.
13. **Lua string concatenation is cheap** ✗ — immutable; `..` produces intermediate strings level by level; use table.concat with a single buffer.
14. **Switching binding runtimes solves performance** ✗ — an architecture decision; reduce crossing counts, reshape interfaces (split params / static export / self-managed IDs), then ffi, and only then switching.
15. **ffi is always faster** ✗ — fast only with JIT on; JIT-less platforms slow it down; switches are mandatory.
16. **Reflection-mode struct passing equals code-gen mode** ✗ — reflection matches by Field only; Properties aren't recognized.
17. **"Instrumentation doesn't hurt performance" comes for free** ✗ — requires `[Conditional]`/`#if` conditional compilation; zero release overhead is the bar.
18. **Short stress tests reveal leaks** ✗ — leaks accumulate sand by sand; long loop stress tests + Destroyed count trends are required.

## 8. Prefetch and Batching for GC Traversal (supplement)

> Source: corpus merge list B1, added 2026-12.
> ⚠️ Naming-trap note: the source document is **UE5.7 UObject GC** (module-10 notes it isn't Unity GC); the mechanics transfer to Unity-side large-scale object traversal / reference collection.

<!-- source: …/articles/GCoptimization.md L85–112；summaries/module-10.md L122, L128–130 转述 -->

### 8.1 FPrefetchingObjectIterator: OS-prefetch asynchronous read-ahead

- **Approach**: while the GC mark phase traverses the object graph, use OS Prefetch interfaces at iteration `++` to issue asynchronous read-ahead — prefetching the 6th object's Outer/ClassPrivate and the 16th object's Class ahead of use.
- **Latency magnitudes**: memory access latency ~60ns vs L1 ~1ns; object-graph traversal is pointer chasing, and prefetching pulls the next hop's cache line into cache early, masking pointer-chasing latency.
- **Transfer notes**: any "broad/deep traversal of a large object graph" phase (reference collection, reachability marking, full scans) can adopt the same software prefetching; Unity-side scenarios = large-scale NativeContainer/entity traversal, editor full-scan tools.

### 8.2 Reference-collection batching + instruction cache

- **Approach**: process reference collection in blocks of **~500 objects/batch**, evening out per-batch workload and cache footprint.
- **Function splitting**: UE4 split a 600+ line GC single function into small functions of ≤90 lines — for the instruction cache (I-Cache): small functions stay in the hot region, reducing instruction page faults/eviction.
- **Transfer notes**: split hot traversal code with long functions + big loops along "batching + small functions", validated with the Profiler's I-Cache miss metric.