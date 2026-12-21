# Unity Memory Optimization Playbook

> Engine-agnostic methodology, not tied to a specific project. All thresholds are experience-based reference values and must be re-validated against project measurements.

## ① Memory Metric Taxonomy

### 1.1 The four layers

Unity is an engine running on top of a system: asset bodies live on the Native/graphics side, while the Mono heap holds only lightweight "shell" objects (a Texture's pixel data isn't in Mono — the Class header is). Read memory by separating the four layers first, then talk optimization:

1. **Mono heap (managed allocations)**: C#/Lua-side objects. Watch Total / Used / Reserved: Reserved climbing steadily = a leak signal; GC only enlarges free space, never returns the total. Whether the heap can shrink depends on the backend (experience-based conclusion): Mono 2.x only grows; .NET 4.x and IL2CPP can shrink but not often, and the system layer (PSS) doesn't necessarily follow down immediately.
2. **Native memory**: engine and third-party plugin C++ allocations — Mesh, Font, audio, CPU copies of R&W textures, Materials, Shader bodies, etc.
3. **Graphics resources (GfxDriver)**: mostly textures + vertex/index buffers, excluding RenderTargets and driver-level buffers; allocated by the GPU driver on device, with vendors splitting conventions differently (GL mtrack / Gfx dev vary by chip and OS version; some versions double-count, inflating readings).
4. **System memory**: iOS reads Footprint (= Dirty + Compressed, Apple's recommended metric); Android reads PSS (shared pages prorated; VSS ≥ RSS ≥ PSS ≥ USS). The system layer is the final judge.

### 1.2 Cross-convention conversion and reading rules (experience-based reference values)

- PSS growth is about **1.5–2×** the engine-recorded growth: an engine +4MB texture may be PSS +6–8MB, decided by OS and driver.
- **Profiler flat while PSS keeps rising** → leaks outside the engine (third-party libs / Lua VM / native plugins) — the Profiler can't see their allocations.
- PSS above Reserved is normal; approaching 2× suggests oversized third-party libraries.
- Detailed-view reading: **large Assets = lots of loading/references; large Scene Memory = lots of instantiation/new** — different optimization directions (one asset can be referenced without being instantiated, so Mesh appearing in both sides is normal).
- Shader memory migration view: at CreateGPUProgram the Native body becomes GPU-side data — Shaders easing down in the resource list while system-layer GFX rises is normal migration, not a leak.

### 1.3 Distinguishing peak, residency, and monotonic leak

- Three shapes: **peak** (a one-off big allocation pushing it up without falling back), **residency** (legitimate resident reuse/loading cache), **monotonic leak** (a lifecycle curve that only rises).
- Two judgment misconceptions: ① memory not fully falling back across scene entries/exits (+40 back to 30MB) ≠ leak; ② Profiler falling back normally but PSS not falling ≠ leak (OS cache policy and LMK mechanics).
- Recommended method: asset **lifecycle** curves + **scene-pair comparison** (same scene: compare deltas; different scenes: are the common assets all intentional residents?) + **switching back and forth** between two scenes to see whether PSS fluctuation settles; sustained growth suspects third-party plugin leaks (more likely than the engine itself).
- **A manual container cache never Cleared** is the main cause of "ever-increasing" curves — once referenced by a container, every unload API becomes a no-op.
- **Count peak > 1** means suspected redundancy (the same asset present multiple times in one frame); in practice 2–3 copies are highly suspicious — even when memory impact is small, they slow loading.

### 1.4 Budget and OOM-risk tiers (experience-based reference values; verify on device)

Mid-range devices have ~4–6GB usable memory, but a single process still has hard ceilings:

- **iOS**: Footprint approaching the Limit line → memory warnings → killed after repeated warnings without relief (opaque policy; the only lever is lowering Dirty). Measured crash line ~1.8GB on 4GB+ devices (raisable via entitlement). Crash share within the same RAM tier is ~50%–80%, higher with more RAM — set red lines per lowest supported model tier.
- **Android**: LMK kills processes by oom_adj priority; channel requirements often demand PSS <200MB.
- **Engine-side red lines**: Reserved Total <150MB (so the whole package stays <200MB after system libraries); sub-allocation reference: textures 50 / meshes 20 / animation clips 15 / audio clips 15 / **Mono heap 40** / other 10 (MB); mobile Total Mono peak <40MB. Err strict during development.
- Single heap allocations **>2MB warrant caution, >8MB should be avoided** — they inflate the peak and don't come back down.

## ② Texture & Audio Memory & Compression

### 2.1 Why compress: the memory and bandwidth double bill

Texture compression solves two things: **memory** (RGBA32 is 4 bytes/pixel; 2048² is 16MB) and **bandwidth** (the heat culprit, the bus bottleneck). The algorithmic essence is "fixed-rate lossy vector quantization": 4×4 pixel blocks encoded into fixed-byte blocks (commonly 2–8bpp); encoding may be slow (once at pack time) but decoding must support random access to any pixel — which is why PNG/JPG can't be used directly as texture formats.

### 2.2 Format families and selection decisions

- **ETC family** (Android standard): ETC1 4bpp without alpha; ETC2 needs ES3.0/GL4.3+, RGBA 8bpp, 1-bit cutout alpha 4bpp; old devices (GLES2.0) lacking ETC2 fall back to RGBA32 at runtime — losing **4× on both memory and loading**.
- **DXT/BC family** (PC/Windows): BC1/BC3 common; BC7 higher quality but heavier decoding.
- **PVRTC** (Apple/PowerVR tradition): not block-based — low-frequency + modulation mix, from 4bpp; its low-frequency nature makes it **unsuitable for high-frequency detail maps**; limited NPOT support (an Apple rule).
- **ASTC** (modern universal default): 128-bit blocks, variable 4×4–12×12 pixel blocks (3:1–27:1), supports alpha/HDR/NPOT, no patent encumbrance; high Android 5.0+ coverage, iOS A8+. Slightly longer decode time.

**Selection rules (mobile-measured reference)**:

| Use | Recommendation |
|---|---|
| Color without alpha | ASTC 8x8 (~45% smaller than 6x6, quality still above ETC2 4bpp) |
| Normal maps | ASTC 5x5 (4x4 for demanding cases; note some measurements favor ETC2 4bpp — self-test) |
| Faces/ground, high demand | ASTC 6x6 |
| With alpha (effects/UI) | ASTC 5x5 (4x4 for demanding cases; sparse alpha channels can fall back to ETC2 8bpp) |

- **Alpha discipline**: set the Import Alpha Source to None on images not needing alpha — quality then matches 24-bit; mind default fill — with a "black" default, ETC reads A=0 while **ASTC reads A=1**; Shader defaults must match.
- **Per-platform packaging**: ship iOS and Android formats separately; mixing compromises both ends; when quality is close, choose hardware compression over RGBA16.
- **Prefer POT**: powers of two are better for block storage; NPOT works on formats with hardware support but stretches/pads internally.

### 2.3 The ASTC bandwidth-bill pattern

One 16-byte ASTC read covers more texels (RGBA32 at the same width covers only 4), and cache hit rates jump — **trading decode time for bandwidth is a good deal**, especially on bandwidth-sensitive mobile SoCs. Counterexample warning: some low-end models soft-decode certain ASTC and crash or degrade — device coverage testing required.

### 2.4 Mipmap gains > compression: compute before choosing

- Mipmapping costs **×1.33** memory (the surcharge), but level-skipping sampling slashes bandwidth and raises cache hits — **for 3D scene textures, the combined Mipmap gain usually exceeds a more aggressive compression format**.
- **UI textures rarely need Mipmaps**: enabling them wastes 1/3 memory and slows loading; sort by Mipmap during audits to find UI images.
- **Texture Streaming essentials** (advanced; many pitfalls): must be enabled **in code** (the Editor checkbox fails on device); Budget defaults to 512MB but configure within ~200MB on mid/low-end — and Budget is not a cap; **Max Level Reduction takes priority over Budget** (setting 2 drops Mip0/1 at most); it only affects immediately-loaded Gfx-side assets from AB/Resources (R&W CPU copies unaffected); disable for UI and attach controllers to scene cameras only; unloading is passively triggered (pulling the camera back doesn't downgrade immediately — easily misread as a bug); late-project adoption is risky — evaluate carefully.

### 2.5 Pixel-density definition and over-spec texture governance

- **Pixel-density definition**: the texture size a one-cubic-meter Cube should use — **define it early in scene production**, written into the art spec, avoiding per-texture firefighting later.
- Governance order: **redundancy first, formats second**. First check count peaks of 2–3 (duplicate packing), then formats: high-res RGBA16 → hardware compression when quality allows; a single 2048² texture reaches 16MB while a 60,000-triangle scene mesh often stays under 10MB — textures are the memory heavyweight (asset memory 70%+ of total, by convention).
- Experience target: mobile texture sub-allocation ≤50MB (one measured case governed from 87MB down below 50MB).
- **Read/Write doubles textures** (CPU copy); turn off globally only when not needed; Crunch shrinks disk but R&W likewise adds a decompressed copy.

### 2.6 NPOT and degradation pitfalls (device conventions)

- **ASTC + Mipmap + NPOT** degrades to RGBA32 on some devices — memory **×4** (settled conclusion); PVRTC's NPOT limits are platform rules.
- Alpha8/R8 double pitfall: unsupported on low versions → RGBA32 fallback ×4; some Mali models' Swizzle misidentification issues also ×4.
- Extreme arithmetic: a 300² upped to 512² ETC2-RGBA can exceed 300² RGBA16 — do the math before upgrading.
- Cubemap = 6 Texture2Ds for accounting; memory is independent of source file size, determined only by **pixel count × format**.
- Editor Profiler texture memory runs ~2× device — all format arithmetic reads on device.

### 2.7 Audio memory and format trade-offs

Audio is a fixed sub-allocation within Reserved Total (~15MB experience reference), with the bulk in decoded samples and middleware banks:

- **Built-in audio Load Type tiers**: **Streaming** = tiny memory but higher CPU; **Decompressed On Load** = short effects played frequently in combat (when memory isn't the bottleneck, protect CPU first); general default = uncheck Preload Audio Data, Android per-platform Override + Streaming. Music (BGM) not played immediately: check Load In Background.
- **Format dichotomy**: WAV suits short effects (smaller memory under Compressed in Memory and Vorbis options); MP3 suits longer background music (smaller package) — **package size and memory can't both be won**; trade off across package size / memory / load speed / runtime pressure.
- **FMOD**: on Android, LoadBank with a bank path not starting with `file:///android_asset` takes blocking loading and allocates heavy heap memory — load via streaming paths; without loadSampleData the bank metadata itself is small (whole-project audio heap allocations compress to 1–2MB scale), with samples streamed. The RuntimeManager's reference-counted unload doesn't necessarily unload all banks — before hot updates, clearbank everything, then load.
- **Wwise**: three determinants of memory growth — version (dynamic memory management availability), asset read mode (loaded into memory counts; stream reads go through IO and don't), codec choice; all three are visible in its bundled Profiler. High trigger frequency / fast response needs: PCM/ADPCM; Vorbis may add latency from CPU processing time; long-file streaming can use Zero Latency + larger prefetch to cut latency (over-long prefetch on short files actually errors).
- **Reading**: audio memory is listed separately under the FMOD entry in the Profiler Simple view and counts into the Reserved Total sub-allocation formula (1.4); the Lua/managed side can't hear it — for audio growth, check system conventions and the middleware Profiler first.

## ③ Asset Lifecycle & Reference Counting

### 3.1 Three-layer identity and the link-breaking model

- Three identity layers: **GUID** (on-disk file) → **LocalID** (in-package location) → **InstanceID** (runtime object).
- `AssetBundle.Unload(false)` breaks the LocalID→InstanceID link: objects survive but lose their home — **reloading the same asset rebuilds a second InstanceID** — leaving old objects unclean produces "ghost textures / duplicate assets".
- A dependency AB and its users must be in memory together (dependent assets are addressed via the dependency package's SerializedFile) — "load then immediately Unload(false) the dependency package" is wrong; the classic symptom is effects losing textures after a few view entries.

### 3.2 Unload selection: false / true / RUUA

- **Unload(false)**: breaks links, keeps objects. Limited memory savings, re-load duplicates are easy, and a C# reference makes it "leaked" (RUUA can't save referenced objects).
- **Unload(true)**: destroys objects too — expensive (every live object gets Destroyed); scene packages can't unload immediately.
- **The LZ4-era consensus flip**: under LZ4 the memory Unload(false) retains is tiny (header-only reads, no full decompression), so false saves little while duplicate and hitch costs rise — **recommended: self-managed reference counting + Unload(true)**.
- Release order: `Destroy objects → AB.Unload → UnloadUnusedAssets`.
- **Dependency packages don't unload immediately**: load all scenes → LoadLevelAsync → unified Unload, provided nothing else depends on them afterwards.

### 3.3 Reference-counting framework essentials

- A unified load/unload entry + reference counting (governs even scattered load sites); **the same asset is loaded exactly once, ever**.
- **Delay release by a few seconds after counts hit zero** to prevent boundary thrash (repeated load/unload across scene transitions).
- Addressed systems (Addressables-style) must pair Release/Handle: references that never went through the Load flow (e.g. a Sprite referenced directly inside a Prefab) make Release report "not previously aware"; ReleaseInstance on instances ultimately just Destroys.
- Two unload-timing patterns: poll a frame-spread queue; or actively sweep X seconds after counts reach zero.

### 3.4 The true cost of RUUA (Resources.UnloadUnusedAssets)

- In the five-stage flow, "static reference scan + dependency marking" together take ~90% of the time; a single call runs **300–2000ms**.
- **"Fake async"**: frame-spreading only splits the Cleanup stage; the marking stage remains a single-frame heavyweight.
- Timing: LoadScene carries one internally — calling manually right after duplicates it; once after unloading an old additive scene is reasonable; MMO-style every **5–10 minutes** suffices; regular high-frequency calls (up to half of a frame) are a common loading-time culprit.
- **Calling RUUA inside the lowMemory callback is a common mistake** (allocating more temporary objects backfires) — use targeted UnloadAsset / Unload(true) for low-memory emergencies.

### 3.5 The unload-semantics family and the "can't unload" list

- Deleting a GameObject **doesn't delete** its materials and textures; same for DestroyImmediate — manual Destroy or wait for RUUA.
- `UnloadAsset` only acts on **raw on-disk assets**: unloading a Sprite doesn't touch its Texture; sactx textures generated inside a SpriteAtlas can't be unloaded (only ways: clear references then RUUA, or pack the atlas standalone and Unload(true)).
- Code-`new`ed Texture/Mesh/Material don't die with the GO — explicit Destroy required.
- Temporary meshes from mesh-emitting particles have no references — RUUA only.
- **Not a default fix**: memory rises → reach for `GC.Collect + UnloadUnusedAssets` — GC doesn't lower Mono's total, only enlarges free space; RUUA can take seconds per call and can't save referenced objects; both treat symptoms — do reference and lifecycle analysis first.

### 3.6 Residency management and leak localization

- Legitimizing residency: login-scene assets/fonts/Shaders and other residents need **conscious** management, not left to rot — login-scene assets often live both in an AB and under direct startup-flow reference, naturally duplicated.
- Three leak probes: lifecycle trend / same-kind delta, different-kind sameness / cross-frame sample comparison; long tests at least as long as real player sessions.
- Don't dismiss leaks as "small"; Mono-side localization uses snapshot diffing + reverse call stacks (top 1–3 frames map directly to code).

## ④ Object Pooling & Instance Management

### 4.1 Two iron laws of pools

- **Pool cap**: pools must have capacity limits (e.g. scene Mesh governed from 200MB — rule one);
- **Timeout cleanup**: idle-timed-out instances are reclaimed to memory, not stranded forever (rule two).
- A pool that only admits is a memory pool disguised as an object pool.

### 4.2 Complete reset

- Returning to a pool ≠ just disabling the GameObject: event/delegate subscriptions, coroutines, cross-object references, and temporary cache fields must all be cleaned on the return path — otherwise the pool is also a leak source.
- The take path must fully initialize too — don't depend on "the state it was left in".

### 4.3 Cross-scene references

- When pool objects survive across scenes, the **in-scene assets** they reference (textures/Mesh/materials) become squatters after the scene unloads — either release them on pool return, or whitelist them as residents on the asset side.
- static / singleton / DontDestroyOnLoad references locking the heap are common sources of "Mono only grows"; when pools sit in static containers, give the containers a Clear timing.
- Pooled UI that only hides without SetActive still counts its vertices into the shared UI Mesh — control via SetActive (or disabling the Canvas).

### 4.4 Instantiation vs shared references vs Material instances

- Referencable assets (Mesh/Texture/Material) rendered many times only need more Renderers sharing one copy; **Instantiate and new are what produce Scene Memory deltas**.
- Changing a Material property at runtime auto-instances the material — when needed, **pre-build several Materials and swap at runtime** instead of changing properties; keep instantiated material count <10 — hundreds drag down marking/unloading efficiency.
- Large buffers (byte[]/MemoryStream-class) should be pooled: they're both GC Alloc heavyweights and fragmentation-prone.

## ⑤ Asset Audit & Pre-build Checks

### 5.1 Report only, don't auto-fix

Audit tools exist to **produce reports + localization leads**; fix decisions stay with humans:

- Auto-rewriting (resetting BundleName, changing references, clearing meta) is risky — under atlas grouping, nested Prefabs, SVC collection etc., auto-Fix can do harm; tool changes must be enumerable and revertible.
- Reports sorted by "suspicion": count peaks, non-falling lifecycles, over-budget lists, dependency pollution — each with reference-chain localization.

### 5.2 Checklist (run every build)

- Asset side: count-peak >1 redundancy; leaks that don't fall across scene switches; over-spec textures (size × density spec, format, Mipmap mis-enabled, R&W); NPOT/single-channel degradation risk; font size and trimming; config-table residency (≤20MB); ShaderLab/built-in Shader redundancy (Import Materials default materials, Default-Material anchors).
- Packaging side: dependency-tree analysis (are common assets standalone, are high-fan-in assets caught in the crossfire, implicit-packing inventory); AB count and per-package size distribution; header-memory estimates.
- Scene side: Lightmap totals and segmented loading plans; camera RT/Depth textures all enabled?; particle Max Particle and embedded Mesh triangle counts.

### 5.3 CI gate ideas

- **Run a detection comparison with every build** (industry figures show ABs with redundancy can reach ~1/5 — humans will miss some); gates keep few hard metrics: new redundancy > threshold warns, redundancy capacity share >2% blocks, Reserved Total / Mono peak over the red line blocks.
- Art specs need a **detectability principle**: a spec that can't be programmatically checked is no spec — pixel density, texture size tiers, atlas specs (square + power of two) all script-validated.
- Baselines keep headroom: pick the target tier from benchmark-device scores, and set red lines 10%–20% above it.

## ⑥ Common Pitfalls Checklist

**Lightmaps & lighting**

- Open worlds baking **hundreds of Lightmaps can't all be loaded** (memory blows up directly) — **load in segments** by coordinates, with LRU caching at boundary crossings (capacity sized by the worst-case blocks entered/exited at once).
- With multiple chunks in one scene, each chunk's indices start at 0: a global index table is needed (a ScriptableObject holding a path array, subscript = global index), resetting Lightmap arrays on chunk load/unload.
- Pitfall one: assigning `LightmapSettings.lightmaps` directly doesn't take effect — **new an array**; pitfall two: **an empty index slot 0 darkens the whole scene** — fill slot 0 with any existing texture and check on every load/unload.
- When managing Lightmaps manually, note Static Batching's merged mesh data lives in LightingDataAsset — Renderer parameters alone give wrong UVs; manual Combine recommended.
- Lightmap color banding on Android: EXR auto-converts to low precision without warning; root cause = low-luminance textures + high-brightness bake; fix = bake at standard luminance (~187).
- Lightmaps support Streaming but regenerating lighting resets the settings; Static Batch marking generates extra merged data inflating the AB — manual post-load batching trades time for space.

**Measurement & reading**

- Editor memory inflation (a large "Unity" entry is normal), editor texture memory ~×2, Streaming conventions Editor 300MB vs device 30MB — **everything reads on the shipping build on device**.
- For leaks, read **count items**, not just memory sizes: once a Sprite total of only 20MB with soaring counts masked the real culprit of 300MB in GfxDriver.
- Mnemonic: **GfxDriver rising while Textures/Meshes stay flat → the code layer keeps creating** (investigate Auto Graphics API → GPU Instancing → runtime Sprite.Create-class conditionals).
- The same bug shows differently across GPUs (one soaring, one flat) — device appearances are unreliable.
- Shared UI Mesh size = **total vertex count of all active UI elements**; amplifiers: Tiled images, Outline text (×5), RichText styles; a disabled Canvas component disappears from the Profiler but still counts.
- Mesh-emitting particles are limited by exactly three things: particle component count, Max Particle, Mesh triangle count; growth can exceed "count × per-Mesh memory", with no targeted unload API.
- RT accounting: depth24 actually contains 8-bit Stencil — count (4+4) bytes/pixel; the RT triple play = disable unused camera Color/Depth Texture, ARGB32→R11G11B10, Bloom downsample.

**Runtime miscellany**

- `Debug.LogWarning` is a common "biggest memory leak": log strings accumulate in a global index.
- RUUA inside the lowMemory callback backfires; use targeted unloading.
- **Unused fallback fonts on the TMP Fallback chain all enter memory** — after confirming the primary font suffices, clear the three Fallback settings.
- Dynamic fonts building Font Textures per character hitch: grow the font texture at startup with the project's actual characters (use the project's character list, not thousands of common characters).
- Login-scene assets and in-AB dependencies are naturally duplicated (fonts most typical): trim character sets per scene.