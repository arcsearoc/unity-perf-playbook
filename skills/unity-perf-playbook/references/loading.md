# Unity Loading & Asset Packaging Playbook

> Engine-agnostic methodology, not tied to a specific project. All thresholds are experience-based reference values and must be re-validated against project measurements.

## ① AssetBundle Splitting & Dependencies

### 1.1 Granularity trade-offs

- **"One asset per AB" is an anti-pattern**: IO count explodes, and on older Android each AB's SerializedFile carries fixed overhead (~512KB/file — 160 ABs = 80MB); 16,000+ files also makes installs slow.
- **Splitting strictly by size is wrong too**: the more assets in a package, the larger the header memory (measured: a package with 7,000+ materials spent ~2.5MB on headers alone); multi-package IO is less efficient than a single package. **Split by functional module > split by size uniformly**.
- The old rule of thumb "single AB ≤1MB" came from the legacy WebStream decompression math (decompressed state can reach 4–5× the on-disk size); **it can be relaxed in the LZ4 era** (only the needed blocks are read on demand). Two constraints after relaxing: hot-update package size stays controllable; small, fragmented assets packed together load better in one LoadAll than one by one.
- Merge reference: GB-scale, 20,000 files (50KB average) merged down to ~10,000 small ABs is an acceptable target; a more aggressive option is a large file + offset quasi-virtual filesystem (self-maintained header, read by offset, no extra file handles).
- Platform special case: mini-game platforms often cap download concurrency at ~10 — 2–5MB per file recommended.

### 1.2 Dependency tree organization

Run a dependency-tree analysis before packing (Root = main asset):

- Assets shared by multiple Roots go into **a dedicated common AB**; consolidate Shaders into one package; high-fan-in assets (widely depended upon) must be standalone, or they get "caught in the crossfire" during hot updates.
- **Manual dependency declaration beats implicit engine packing**: setting BundleName only on a Prefab implicitly copies its dependencies into every referencing package — the #1 source of redundancy, and Shaders duplicated per package cause repeated WarmUp.
- **Split by lifetime**: a long-lived package holding textures of a short-lived package is the classic counterexample. Grouping rule: common group + no inter-group dependencies.
- Hygiene details: materials keeping stale texture references after a Shader swap pollute the dependency tree; no dependencies between Prefabs; only explicitly named assets enter the package index.

### 1.3 Duplicate-dependency governance

- #1 mechanism: **a referenced asset not packed into an AB gets copied into every referencing AB**. Fix: pull it into a standalone package (or extract built-in resources) and load it first; residual redundancy is mostly engine built-in default assets.
- Detection criterion: **asset count peak >1 = suspected redundancy**; a leak signal = count doesn't drop on scene switch; industry statistics show ABs containing redundancy can reach ~1/5 — run the detection comparison every time a package is built.
- Common redundancy sites: RawImage referencing a Sprite directly (bypassing the Sprite layer to reference the texture, breaking the common atlas); Sprites under a Resources folder packed into an AB without generating an atlas; a common atlas loaded/unloaded in rotation by multiple UIs leaving stray assets that then load a second copy; pipeline render assets entering twice via both settings and AB sources.
- Engineering criterion: **redundancy under 2% of actual capacity is acceptable — don't fix**; manual-fix payoff scale: UI textures 50–60MB → 20–30MB.
- Root fix: build pipeline auto-extracting common dependencies (CollectDependencies-style capability) + dual built-in-resource conventions.

### 1.4 Config table strategy

- **Don't pack them as ABs**: the serialization conversion produces heavy GC and inflates Mono memory; the SO+AB approach loads fastest but **doesn't support hot-updated table structure** (any structural change corrupts the old package).
- **Go binary**: a three-section layout (file header + VALUE section + KEY section) supports "read KEY only, fetch VALUE on demand"; combined with coroutine step-reading (a few hundred entries at a time), peak memory drops to KB scale and time to low tens of ms (same total volume, spread across frames). Four selection strategies: small table read fully / medium table KEY on demand / large table async preload / **IO separate from parsing**.
- **C++-level Mmap**: after binary-ifying configs, read via mmap in the native layer, bypassing Mono heap residency.
- **Per-row offset-length lazy loading**: compute offset/length per row at export; at runtime load only the ID+offset table and deserialize on call — measured impact on access speed is small (the amount of config actually used per session is limited).
- **Pack multiple values into one int**: attack/defense/HP each in its own int is wasteful — co-store in int32/int64; strip duplicate data (especially strings) at export and pick the narrowest data types.
- **Json library comparison scale** (parsing only, million-scale entries): Newtonsoft is the all-round best (7.7MB / 267ms scale); LitJson is high on both memory and time; FastJson is fastest but GC-heavy; System.Net.Json is worst (151MB / 1.6s scale, GC blow-up in UTF8.GetString) — **select on the three axes of parsing + GC + memory, measured; don't look at speed alone**.
- **Lua-side table structure scale**: row-wise with keys 95KB → keys stripped 65KB → columnar 24KB (million-point polyline scale) — the more columnar the structure, the smaller; trade readability for memory. Combined with five uniquification tricks (strip defaults + `__index` fallback, string @id-ification, sub-table uniquification, createtable preallocation, read-only protection) size usually drops to less than half — provided the whole table is read-only.
- Residency red line: config-table heap residency **≤20MB** (experience-based reference).

## ② Load Pipeline & Async Loading

### 2.1 Seven-stage load pipeline breakdown

One asset load = **cache hit → disk IO → decompression → deserialization → object creation → Awake/OnEnable → first-frame upload/render**. To localize a hitch, split into stages first:

- The heavy cost late in loading is often **AwakeFromLoad + Shader parsing**; the first-instantiation hitch (tens of ms) has three causes = AwakeFromLoad / Shader.Parse / component initialization.
- The Shader loading bottleneck is **not size but Keywords parsing** (dozens of variants can reach hundreds of ms); the highest-ROI way to cut Keywords is removing Fallback.
- A locked loading period = one LoadAsync asset too large — split it.

### 2.2 Loading APIs & compression strategy

- **LoadFromFileAsync**: the most efficient, preferred for disk-resident — under LZ4 only the needed blocks and header are read.
- **LoadFromMemory / Web streaming**: three copies of redundancy (raw bytes + decompressed state + object state); not recommended at scale; legitimate uses are small configs/small DLLs only. Legacy streaming loading can reach 4–5× the disk size in decompressed state.
- **UnityWebRequest**: decompresses on a worker thread, fits "download + memory load" as one flow; Dispose the download completely when done.
- The cache-hit path skips decompression; a custom queue only pays off above ~5 requests.
- Compression trade-offs on five axes: **package size, load time, memory, loading-thread occupancy, platform support** (WebGL accepts only LZ4; old Android ETC1 has no alpha variant). Crunch saves package size but costs decompression time, and stacked on AB compression the benefit approaches zero.
- Loading time slices map to 50/10/4/2ms tiers by thread priority; **AUP (async upload) only governs GPU Upload** and is unrelated to sync/async loading — on heavy-UI scenes the async default can actually fragment more; tune TimeSlice/BufferSize and measure.

### 2.3 Sync/async and step loading

- Async is not absolutely smooth: LoadSceneAsync being ~40% slower than sync is normal; a complex Prefab can still hitch 200ms+ for a single instance.
- Two-phase localization (e.g. seconds-long stutter on UI switch): first split into "asset load phase / UI build phase"; **frame accumulation** of async spreading is a common cause — switch to sync or increase the per-frame amount.
- Step loading + GC during the Loading period + dependency ordering: three countermeasures to compress the PSS peak.
- **Warmup timing**: slow first launch ≈ Shader compilation (fast once cached) — use Shader Variant Collection (SVC) or render one first frame to move CreateGPUProgram earlier; Shaders in a small standalone package LoadAll'd at startup and kept resident (dozens of types usually <2MB) + WarmUp.
- The Resources folder is a startup tax: the index table is built at launch and grows slower with file count (10,000+ assets can cost 5–10s to initialize on low-end devices); 10,000+ ABs in StreamingAssets drag startup the same way. Web requests **must set a timeout** (unset falls back to the system default — black screen up to nearly a minute on low-end devices).

### 2.4 Async request cancellation & handle pairing

- Most async loading APIs have **no cancellation interface** — wrap interruptible semantics in the load manager (request queueing/merging/dropping) instead of each caller rolling their own.
- **The handle budget**: every open file stream takes one handle; under Android's default ulimit 1024, ~500 resident ABs hit the ceiling (Too many open files); iOS limits were historically lower. Countermeasures: converge resident ABs + reuse handles via offset reads on large files.
- Audit load/unload **handle pairing** (Load↔Release, Request↔Dispose): leaked handles and un-Released assets share the same root.

### 2.5 Open-world mesh streaming (MeshStreaming)

LODGroup has three flaws under massive open-world objects: ① LOD per single Prefab only — distant vertex counts drop but **object count doesn't**, so DCs/state switches don't decrease; ② a faraway Prefab rendered at its lowest LOD or even culled still loads all its LOD levels into memory at once; ③ LOD levels are computed every frame — over-frequently (beyond 100m, updating once per second would be fine).

- **MeshStreaming fix** (for flaws ②③): LOD0 mesh reference counting + dynamic load/unload + distance-based frame spreading — distant objects keep only low-poly resident, high-poly swaps in on demand.
- Pair with nine-grid/Chunk dynamic loading: LRU caching at cell boundary crossings to prevent thrash; cross-chunk data like NavMesh goes in a never-unloaded Base layer.
- Interpretation hooks: DC/memory spikes at chunk transitions — first split "load phase vs instantiation phase" (two-phase localization, 2.3); steadily rising resident mesh totals — check whether reference counts reach zero.

## ③ Common Pitfalls Checklist

1. A large config table read in one go inflates the Mono peak without falling back — step loading + row-level laziness (strategies in 1.4).
2. Assets with version suffixes in their in-package paths (Packages folder) need the suffix stripped before setting BundleName.
3. Shader variant stripping collects from scenes open at build time: packing with an empty scene loses Lightmap/Fog/Instancing variants — switch Lightmap Stripping to Manual, and backstop Instancing with an empty material + Shader in the same package.
4. Audit load/unload handle pairing — leaked handles and un-Released assets share the same root (see 2.4).
5. Web requests without a timeout — unset falls back to the system default; black screen up to nearly a minute on low-end devices (see 2.3).