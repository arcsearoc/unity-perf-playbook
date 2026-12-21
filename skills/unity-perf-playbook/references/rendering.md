# Rendering Performance Optimization Playbook

> A general Unity rendering performance reference: mobile-first, with PC as contrast. Covers the cost composition of the rendering CPU side and GPU side, batching and instancing trade-offs, GPU architecture principles, metric interpretation, shadows/lighting, and common pitfalls. No commercial diagnostics dependency — the measurement toolkit is Unity Profiler, Frame Debugger, RenderDoc, engine built-in statistics, and GPU hardware counters (how to read them in §5); every number here is an empirical reference value that must be re-verified on the target device when reused across devices/projects.

**Master triage principle: locate the side first, then the segment, then pick the path.**

1. First CPU-bound or GPU-bound: main-thread Camera.Render time vs WaitForPresent/WaitForGPU-class waits (§1.2).
2. If CPU-bound, split into four segments: culling / submission / wait / fixed cost (§1.1).
3. If GPU-bound, drill down layer by layer: fill rate → architecture → metrics (§3–§5).

Three universal paths to reduce CPU submission overhead (throughout this playbook):

- **Reduce count**: culling, LOD, hierarchy control, fewer duplicate objects;
- **Batch**: static batching / SRP Batcher / GPU Instancing / dynamic batching chosen by conditions (§2);
- **Lower per-submission cost**: simplify shader state, cut repeated Set/Upload (the SRP Batcher belongs here).

## 1. Rendering CPU-Side Cost Composition

### 1.1 Four-Segment Breakdown of a Frame's Rendering CPU Time

Under Camera.Render in the Unity Profiler, rendering CPU time splits into four segments — **locate the segment first, then choose the optimization path**:

| Segment | Content | Typical symptoms and where to go |
|---|---|---|
| Culling segment | Visibility determination, UI Canvas culling, shadow caster culling | Culling share is empirically 10%–20%, **above 20% needs attention** (§1.3) |
| Submission segment (Batching / DrawCall prep) | Static batching, dynamic batching, SRP Batcher, Instancing setup, state switches | High submission time → §2 batching systems |
| Wait segment (Wait / Present) | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | High here is often **not a CPU bottleneck** but GPU-bound or vsync (§1.2) |
| Fixed-cost segment (render preparation) | Per-camera fixed overhead: shadows, post-processing, occlusion management, RT switches | The main source when a single model/camera is expensive — walk each control and its enable timing |

### 1.2 Wait-Segment Dynamics — Judging the True Bottleneck

- **WaitForTargetFPS and BuildBatch trade places**: with vsync on the wait shows up in WaitForTargetFPS, with it off in BuildBatch; one of them being high is not itself the bottleneck — look at what the wait is waiting on next.
- **Gfx.WaitForPresent (multithreaded rendering) / Graphics.PresentAndSync (single-threaded rendering)**: main-thread Present wait + vsync wait; **a high value = heavy GPU load** — attack it via triangle count, simpler shaders, lower resolution. Vsync can't be disabled on most Android devices.
- **High WaitForGPU = GPU bottleneck**. Note that an unremarkable WaitForPresent also doesn't mean the GPU is idle — cross-check with GPU-side metrics (§5).
- **High RenderThread ≠ rendering pressure**: it may be waiting on MeshSkinning, Cloth, and similar jobs.
- **High WaitingForJob**: possibly a UI Canvas rebuild job not finished, making the render thread wait (part of UGUI's work moved off the main thread in earlier versions).

### 1.3 Reading DrawCall and Batches

- Generally **DrawCall ≥ Batches**; the two use different measures (Batch is closer to the post-sort batch result).
- **Key decision rule: under an SRP pipeline, DrawCall in the hundreds or even ~1000 but Batches only 200–300 with unremarkable render time → don't chase DC on its own.** Few Batches means few state switches; what the CPU actually pays for is switching and submission, not the DC count itself.
- Driver-level submission counts (e.g. glDrawElements) ≠ Batches — different measures, not directly comparable.
- **The Triangle statistic counts triangles rendered this frame**, not scene model triangles: multi-pass shaders or dual cameras double-count.
- For UGUI scenes, read the Canvas.RenderSubBatch peak directly as the UI submission count (mobile measurements have seen hundreds of submissions costing several milliseconds; in some Unity versions the marker is named CanvasBatchIntermediateRenderer.RenderSubBatch, same family of measure).
- Culling-side reading anchor: drilling into Camera.Render, a Culling share of 10%–20% is the healthy zone; above 20% needs attention.

### 1.4 Order-of-Magnitude References (re-verify on the target device)

| Metric | Reference value |
|---|---|
| DrawCall main range (low-end) | 0–150 (total scene measure 0–200) |
| Scene triangle peak | < 100k |
| Skinned mesh triangle count | < 1500 tris |
| Particle rendering time (Update + Draw) | < 3ms; Playing particle systems frame peak ≤ 50 (Active basis, low-memory devices) |
| UI DrawCall healthy zone (main screens) | 20–30 |

### 1.5 Culling System Selection (after drilling into the Culling segment)

When the Culling share is over budget or submission volume is inflated, pick a path from the full algorithm family:

| Algorithm | Stage | Key points and costs |
|---|---|---|
| Frustum culling | Application stage | Bounding-volume intersection test, one of the most effective means, universally on |
| Distance culling | Application stage | Culls directly by object-camera distance, needs per-scene tuning; suits scenes with heavy vegetation instances |
| Occluder software culling | Application stage | CPU builds a low-res Z-Buffer, draws big occluders, then tests small objects' bounding boxes; needs artists to designate occluders, costs CPU, no GPU stall — use when scenes have big occluders |
| Occlusion Query (hardware occlusion queries) | Depth test → application | Renders bounding boxes/proxies and reads back sample counts; **readback goes over PCIe and is slow, the universal solution = read back the previous frame's result to decide this frame's visibility** (bounding boxes are conservative, misjudgment cost is small) — mid-scale scenes |
| Custom culling / PVS | Application stage | Precompute visible sets per grid cell in large worlds; pairs with chunked streaming |

- **Shadow casters are a hidden culling bill**: caster triangles × Shadowmap resolution are shadow's two multipliers (§6) — in large scenes check shadow caster culling before main-render culling.
- **Batching vs culling tension**: after manually merging into a huge mesh, CPU culling operates on the whole Renderer's bounding box — any intersection sends all the data into the GPU front end; keep split granularity so culling works, and leave batching to SRP Batcher / Instancing (cross-check with the §2.5 counter-example).
- **CullingGroup-style listener APIs** are paid per instance count (4000 instances ≈ 2ms on mid-range); objects with frequent visibility flips should prefer it over per-object SetActive.

### 1.6 Impostors

Culling decides "what not to draw"; impostors decide "swap in something cheaper to draw": replace distant or numerous full models with prebaked direction textures, billboard quads, or point clouds (i.e. impostor/billboard stand-ins), pushing vertex submission and PS cost to the floor. Typical scenes: vegetation/grass/rubble far vistas and "massive duplicates interleaved out of order" objects (the negative-instancing counter-example scene, cross-check §2.5). Costs and limits: impostor textures eat memory, direction switching can pop as the view changes, lighting and shadow fidelity degrade — another route for far-distance LOD; weigh it against target distance tiers and quality tolerance, and verify on device.

## 2. Batching and Instancing Trade-offs

### 2.1 The Four Ways — Selection Table

| Way | Batching condition | Pros | Cons / limits |
|---|---|---|---|
| Static batching | Different meshes + **same material** (check Static to merge into a combined mesh, each as a SubMesh) | Saves vertex binding and geometry transfer, removes adjacent same-material switches | Offline merge carries duplicate vertices → bigger build and memory; runtime merge has a short CPU spike; lightmapped faces can't batch traditionally (lightmapIndex occupies UV2) |
| SRP Batcher | Different meshes + **same shader and variant** (material property differences ignored) | No CPU Write within a Batch; material data stays resident in VRAM without re-upload | CBuffer fixed VRAM overhead; no MaterialPropertyBlock support; Mesh/SkinnedMeshRenderer only; silent-failure pit on device (§2.4) |
| GPU Instancing | **Same mesh + same material**, heavy duplication | Batches while also saving per-object submission; per-object differences go through CBuffer/Instanced data | **Can be a net loss** (§2.5); easily disrupted by interleaving; multi-pass shaders need instancing code in every pass |
| Dynamic batching | Small meshes, < 65536 vertices | Zero configuration | Least recommended on the new pipelines; no skinned meshes; the merged mesh is freed after upload to VRAM (the source meshes stay resident) |

**Combination strategy (URP project experience)**: SRP Batcher as the main force (excluding batching failures from unsupported shaders or interleaving), plus runtime static batching (batched-up non-duplicate small props) + GPU Instancing (heavily duplicated models). UI and particles walk their own batching paths and need separate analysis. When both are compatible, prefer SRP; MaterialPropertyBlock breaks SRP, so those objects fall to Instancing. They can combine: 3D scenes on SRP + duplicates on Instancing.

### 2.2 SRP Batcher Internals

The traditional pipeline redoes extensive material-data preparation before every Draw (the more materials, the heavier the CPU Setup). The SRP Batcher persists material data in GPU memory and re-uploads only when content changes; engine built-in properties take a dedicated fast collection path. A capture shows three cbuffers:

- cbuffer0 = global shader variables (refreshed once per frame);
- cbuffer1 = UnityPerDraw (a fixed-size ring buffer reused repeatedly, only the range pointer moves);
- cbuffer2 = UnityPerMaterial (completely stable for the same material).

Once enabled, Draw event counts can drop by nearly half and even single objects go through instanced draw. The takeaway: **optimizing CPU submission means watching for "repeated Set/Map/Upload", not the API call count** — eliminating redundant calls can barely move the framerate, while buffer-upload optimizations pay off significantly.

### 2.3 Batch-Breaker Checklist (when things won't batch, check item by item)

1. **Interleaved positions** of objects with different materials: the interleave order tears N Batches into N~2N.
2. **Different Cull states** (any difference among Off/Back/Front breaks it): unify the Cull value; transparent objects are hard to force-change due to sorting needs.
3. **Different unity_LightmapST**: fix = static batching (unified after UVs go to world space) or GPU Instancing (a CBuffer entry batches).
4. **Different Lightmap index**: can't batch traditionally, SRP Batcher excepted.
5. **Material-serialized leftover keywords** (an engine bug leaving surplus keywords serialized): after cleanup, mobile measurements have shown CPU rendering cost differing by ~20%.
6. **Uniforms declared in the CBuffer but missing from Properties**: SRP silently fails on GLES devices while the Editor shows compatible (§2.4).
7. **MaterialPropertyBlock**: breaks SRP outright.
8. **Non-adjacent RenderQueues**: non-adjacent batches need adjacent queues to merge.
9. **Multi-pass shaders**: GPU Instancing requires instancing code in every pass.
10. Particle systems: under SRP only Mesh mode supports instancing, with limited payoff.

### 2.4 SRP on Device vs Editor (pitfalls that only surface on hardware)

- On GLES devices, a shader with a Uniform "declared in the CBuffer but absent from Properties" → SRP Batcher silently fails while the Editor still shows Compatible. Detection: compare CBuffer declarations against Properties lists shader by shader.
- Custom SRP Feature Blocks must be declared aligned to Unity's assigned offset sizes, otherwise cbuffer overlap scrambles data.
- Engine-version behavior, verify against the target version: SRP Batcher compatibility rules and device behavior shift noticeably across versions.

### 2.5 Instancing Can Be a Net Loss (pre-decision check)

The measured mobile pattern, after switching a batch of instanced objects to GPU Instancing:

- Small vertex counts (dozens of vertices): CPU submission roughly halves, GPU Present rises slightly, net gain positive;
- Large vertex counts (thousands of vertices): CPU submission still drops, but **GPU Present roughly doubles and the framerate drops**.

Why: Instancing shifts per-object submission cost onto GPU vertex processing, and submitting per-instance data in bulk weakens the spatial locality fine-grained culling relies on. **Lesson: confirm GPU-side headroom before adopting Instancing; don't move gains between CPU-bound and GPU-bound problems.** The CommandBuffer version saves more Update overhead and GC.

A related counter-example — "fewer DCs ≠ a faster GPU": after manually merging cross-region small meshes into one huge mesh, CPU culling works on the whole Renderer's bounding box, any intersection sends all the data into the GPU front end, and vertex processing plus transfer cost has already been paid. **Fix: keep split granularity for spatial locality so CPU culling works, and leave batching to Static Batching / GPU Instancing / SRP Batcher.**

### 2.6 RenderQueue Forced Batching vs Early-Z

Tuning RenderQueue to force opaque objects to draw contiguously improves batching, but the engine draws opaques near-to-far by default to feed Early-Z; **once forced sorting breaks Early-Z, low-end devices (without hardware culling) pass the whole Overdraw burden to the GPU**. Weigh "CPU Batch gains vs GPU fill-rate pressure". The recommended order remains Opaque → AlphaTest → Transparent; interleaved opaque/AlphaTest rendering triggers depth-writeback pipeline stalls.

### 2.7 Static Batching and the Memory Trade-off

- Check Static → large VBO + low DC; unchecked → low VBO + high DC. **Rule of thumb: when DC is already low (~50 or so), trading some DC for VBO is reasonable, cutting bandwidth and memory.**
- Merged mesh vertices > 65535 → the engine switches to 32-bit indices; proactively split meshes.
- Never **combine meshes with different vertex attributes** — attributes get padded up against each other and wasted; merging Submeshes models requires re-specifying triangles per CombineInstance.
- AssetBundle loading can drop the Static flag (an engine bug across multiple versions): use prefab-ized objects, or call the static batching API manually after loading.
- When many small objects interleave and break batches with no way to reorder: switch to a Texture2DArray material merging the multiple materials; when semi-transparent interleaving breaks SRP: split material queues / merge materials / degrade the far distance to frame sequences.

## 3. GPU-Side Cost: Fill Rate, Overdraw, Transparency, and Post-Processing

### 3.1 Fill Rate and Overdraw

Fill rate = total pixels shaded (or blended) per frame, determined by "resolution × times each pixel is shaded repeatedly". Overdraw has no universally accepted measurement formula (the common basis is Σ drawn pixels / Σ screen pixels, easily skewed by high-share frames); **its value is ranking and before/after comparison within one tool's consistent measure**.

Empirical reference lines (re-verify):

| Metric | Reference value |
|---|---|
| Average fill multiplier | > 3 needs attention (relax to 4 with a skybox) |
| Peak-frame Overdraw | > 5, take it seriously |
| Particle Overdraw (mid/low-end) | ≤ 5 |

Troubleshooting routine: Overdraw chart + same-frame screenshot comparison, hunting for sources that are "too large in area, too many layers". The three axes of cutting Overdraw: fewer particles and fewer on screen, disabling Update for offscreen/distant particles, and shrinking screen coverage (smaller fullscreen effects, octagon instead of quad, offline-baking multi-layer billboards into frame sequences).

### 3.2 Transparent Layers

Alpha Blend doesn't write depth → no pipeline stall but all stacked-layer Overdraw is kept, plus distance sorting and per-layer blending. Transparent layer count is fill rate's primary amplifier:

- Control how many transparent layers are simultaneously visible (effects, UI glows, water, semi-transparent vegetation);
- Convert semi-transparent to opaque wherever possible (vegetation as opaque as possible + fitted shapes);
- Alpha Test writes depth but "whether to render waits for the PS to finish" — old GPUs kill Early-Z outright, modern GPUs can test early and write back later. Which is faster, case by case.
- **Effect downscaling (rendering transparent effects at half/low resolution)**: render the effect layer to a separate low-res RT and sample it back to composite (start at 1/2 or 1/4), fill cost drops quadratically with area, and the soft blurry look is nearly lossless for effects; same idea as §3.3's Bloom downsampling. Costs: one extra Blit and RT round-trip bandwidth (must be counted, §3.3/§4), and sharp-edged or high-detail effects get soft — large-area soft effects gain a lot, hard-edged ones need on-device quality comparison.

### 3.3 Post-Processing

- **OnRenderImage's mobile cost**: even a single Graphics.Blit measurably drops frames. Alternative: assign a RenderTexture to the camera in OnPreRender and do post-processing in OnPostRender — same visuals, measured to recover most of the framerate (more obvious on mid/low-end). Premise = no HDR (Gamma space with HDR effects can regress); the two can't mix on one camera.
- **Multiple effects must be merged**: several independent Blits each round-tripping is a performance incident — consolidate into one Blit/one shader with keywords toggling effects. Cache material property IDs used per frame; don't use string keys.
- **Performance-sensitive parameters**: DOF cost is set by blur size (use the minimum on mobile; Bokeh is far pricier than Gaussian; for edge-darkening, use Vignette instead of DOF); Bloom at reduced Quality and ScreenPercentage is more balanced than off, starting downsampling at 1/4 or 1/8 resolution; SSR post-processing is basically unfit for mobile.
- **Local Bloom**: glow only on effects — blur the bright region with a 1/4–1/8 edge-length RT directly (not a downsample of the full resolution), bandwidth can drop 75%–94% (source figure, re-verify on device); turn off anisotropic/trilinear filtering on the glow texture.
- **High Clear time = a symptom of post-processing overuse**: more post-effects per frame means more buffers allocated. Split frequent vs occasional first, then bisect by "all off, enable one by one".
- **Depth texture mixing**: sampling _CameraDepthTexture in a shader triggers that camera's depth render and can double DrawCalls; for multi-camera scenes prefer the chain "later camera's RT color against the previous camera's depth".

### 3.4 RenderScale, Dynamic Resolution, and Upscaling

RenderScale **multiplies** with the target resolution — the most direct master switch for fill rate. Dynamic resolution relies underneath on platform Memory Aliasing (Vulkan/DX12; GLES has no low-level memory API and falls back to software scaling), premised on being GPU-bound. Chained multi-pass post-processing easily creates a bandwidth bottleneck (measured at up to 20%+ of total GPU bandwidth) — lowering RenderScale and cutting post-processing passes should be done together.

The fill rate saved by lower resolution can be bought back with **super-resolution / upscaling**: render below the output resolution, then reconstruct spatially or temporally back up to the target resolution (FSR/NIS-class spatial reconstruction, SGSR/TAAU-class temporal reconstruction; Unity has SGSR among others). Temporal reconstruction relies on camera jitter + history frames and usually outperforms spatial reconstruction, but interacts with TAA/MSAA and UI sharpness; the reconstruction pass itself carries Blit back-sampling and history-RT bandwidth that must be counted (see the §3 readback notes). The resolution-cut route and upscaling are two sides of the same variable — account for them together; validate on the target device.

## 4. Mobile GPU Architecture and Bandwidth

### 4.1 Three Architectures and Why They Evolved: Bandwidth Is Power

Mobile GPUs' primary killer isn't compute but **bandwidth — bandwidth converts directly into power and heat** (rule of thumb: 10GB/s ≈ 1000mW, potentially 20%+ of total device power). Three architectures exist because of bandwidth:

- **IMR (desktop mainstream)**: throughput at any cost; the fullscreen framebuffer is read and written many times, heavy on bandwidth;
- **TBR (mobile mainstream)**: slices the screen into tiles (mainstream 32×32); Depth/Blend within a tile all happen on-chip, which is why MSAA is cheap;
- **TBDR**: adds a deferred pass (binning) on top of TBR, delaying pixel shading until visibility is known, killing even more Overdraw.

**TBR's two pitfalls**: vertex data + primitive lists land in VRAM and get read back → significant bandwidth when vertex counts are huge (the root of tessellation/geometry-shading cost on mobile); big triangles spanning many tiles get rasterized repeatedly.

### 4.2 Per-Vendor Hardware Culling: HSR / FPK / LRZ

- **HSR (PowerVR family)**: immediate pixel-level rendering, maintaining a "pixel → primitive" mapping in a Tag Buffer; draw order irrelevant, theoretically zero Overdraw.
- **FPK (ARM Mali family)**: quad (2×2)-level forward-looking pixel culling with depth FIFO (~128 entries) de-duplication; **relies on Early-Z** — disabled Early-Z disables FPK; no effect on transparent objects.
- **LRZ (Qualcomm Adreno family)**: primitive culling with a low-res Z-Buffer during the binning stage.

### 4.3 When HSR/FPK Fail — Don't Rely on Hardware Culling

- **Capacity-full flushes**: when the Tag Buffer / depth FIFO can't hold the current occlusion relationships, they flush proactively, losing occlusion incrementally → Overdraw climbs back. **Scenes with especially many triangles are where TBDR is weakest.**
- Verifying HSR on device: stack fullscreen opaque quads layer by layer in front of the camera (farther = lower RenderQueue) and watch whether the framerate drops with layer count — HSR devices stay full-framerate through many layers, non-HSR devices drop noticeably at two. Low-end doesn't guarantee it → **large terrain should still be pushed late in the RenderQueue so Early-Z works on low-end**; when strict sorting fights batching, weigh it per project.
- **Conclusion: HSR/FPK are the icing on the cake; scene complexity control (triangles, Overdraw, culling) remains the foundation.** The chip vendors themselves don't casually recommend relying on hardware culling (FPK needs Early-Z and a newer architecture; Adreno's official guidance still recommends front-to-back order).

### 4.4 Early-Z and Render Order

- Depth testing moves before the PS; fragments that fail never run the PS. **Writing depth inside the PS disables it**; old hardware without support actually slows down.
- Recommended order: **Opaque → AlphaTest → Transparent**; AlphaTest's render decision waits for the PS, old GPUs kill Early-Z outright, modern GPUs can "test early without writing depth, write back after the PS" at the cost of blocking later primitives on the same pixel.
- The proper way to do deferred rendering bandwidth-savvily on mobile: Vulkan SubPasses + InputAttachments inside a RenderPass keep the GBuffer on-chip with a single write-back; Metal achieves the equivalent with memoryless storage + storeAction=Don'tCare.

## 5. Reading GPU Metrics

> How to read them: Clocks, bandwidth, and cycles are all GPU hardware counters **not exposed by the Unity Profiler** — you need the GPU vendor's capture/trace tools or the platform's counter interfaces; availability depends on device/driver, so first confirm the counters are readable on the target device before discussing how to read them.

### 5.1 Clocks as a Quantitative Budget

- **Clocks = the GPU work to render one frame**, unaffected by framerate (unchanged as long as frame content is unchanged).
- **Decision rule: per-frame Clocks × target framerate > device GPU max frequency → the framerate cannot possibly be met.**
- To avoid throttling heat in the high-frequency band, **rule of thumb: keep Clocks within 80% of max frequency**. The optimization goal = bring Clocks down to "just enough to sustain the target framerate".
- **120fps budget example**: with a device GPU max frequency of 902MHz, 902÷120 ≈ 7.5M cycles/frame, ×80% ≈ a **6M cycles/frame** budget line. Derive 60fps/30fps the same way.

### 5.2 Drilling Down Two Dimensions: Primitives and Fragments

- **Total primitives** ≈ total triangles submitted engine-side; **visible primitives** = triangles actually shaded after GPU-side clipping.
- **Visible-primitive ratio, empirically ≥50%** (about half of most models' faces are culled by orientation). A very low ratio = large-area models (terrain/buildings) not properly split — few triangles enter the frustum but the whole dataset is submitted into the GPU front end. **Excessive primitive processing hits bandwidth and power hard; do culling program-side wherever possible.**
- **Fragment Shaded = total Fragment Shader executions per frame**; convert to "screens" using the render resolution: measured 35M–50M on mobile ≈ 14–20 fullscreen — beyond that is high fill-rate pressure; combine with the Overdraw chart to localize.

### 5.3 Bandwidth Metrics

- **Bandwidth doesn't hit framerate directly but strongly hits power and heat**; bandwidth bottlenecks vary by GPU model, no universal threshold.
- **Vendors collect different parameters → bandwidth metrics only compare longitudinally on the same device** (before/after optimization), never across devices.
- Troubleshooting order for high bandwidth: **Mipmap payoff > texture compression** (first check Mipmaps are working: a too-low Non-Base Level sample share = all sampling hits Mip0) → RT resolution and format are the main suspects → verify by disabling items one by one.
- Empirical reserve: **a 30fps target must be able to render 40 (reserve 35% performance)** so throttling still meets the target.
- Seven components of GPU write bandwidth: MRT, HDR formats, large RT writes, per-frame Clear, redundant Pre-Z, ComputeShader bulk writes, multiple cameras.

### 5.4 Rendered Resources and Utilization

- Rendered-resource analysis can surface resources "resident in memory but never used in rendering" (invisible renderers, poor packing/loading strategies).
- Temperature coupling: the CPU and GPU chips sit close together, **heavy CPU load also drives GPU heat** — judge GPU heat together with CPU load.
- Conventional RT cap: **1920×1080 resolution, ~2M pixels, 32-bit**; beyond that is a bandwidth hog.

### 5.5 Shader Cycles: Four Breakdowns

Split total Cycles into **Arithmetic / Interpolator / LoadStore / Texture** to quickly locate the bottleneck unit. High-complexity suspect families: post-processing, large terrain, water, high-precision character models, particle effects. Directions: Texture/LoadStore high → lower precision, fewer samples, consider half precision; Arithmetic high → simplify instructions and branches; Interpolator high → fewer output varyings; re-measure with the same basis after fixing.

## 6. Shadow and Lighting Cost

### 6.1 Cost Composition

- **Shadowmaps in two stages**: render depth in light space (casters × Shadowmap resolution × cascade count) → transform to light space during the main render and compare depth (sample cost × receiver coverage × PCF taps). Shadows ≈ a hidden "scene re-render"; caster triangles and Shadowmap resolution are the two multipliers.
- **Cascades (CSM)**: more cascades = more precision, with DrawCalls and Shadowmap memory growing multiplicatively. Common practice: exponential splitting + manual ratio blending; **Stabilize CSM** (light-space AABB computed from the frustum bounding sphere under rotation) is on by default, at the cost of a smaller effective range and slightly lower precision; **CSM caching** — lowering update frequency on far cascades (the first few every frame, the last few round-robin) amortizes cost significantly.
- **Soft shadows**: PCF widens the range with a precomputed Poisson distribution + per-pixel rotating noise (grid sampling shows banding artifacts). PCSS's penumbra widens with distance, with many unstable samples — rarely used in games.
- **Selection experience (conclusions from mobile device comparisons)**: Close Fit (high resolution, slight wobble) looks good but CPU rises noticeably and unsteadily; **low resolution + one blur pass (512² Shadowmap + two Gaussian blurs on a low-res RT) already meets art expectations — the sweet spot**; raising Shadowmap resolution alone is nearly pointless. Blur is essentially one extra Blit — count it in bandwidth.
- **Filterable Shadowmaps (VSM/ESM etc.)**: soft shadows carry a fixed blur-stage cost, hard-shadow scenes regress, and light bleeding and overflow boundaries exist — not recommended over PCF on mobile; static baked shadows can try preprocessed blur.

### 6.2 Bias and Precision

- Three approaches: Constant Bias (residual error on slopes); Slope Scaled (diverges as θ→90°, must clamp); Normal Offset (offset along the normal, no divergence). Unity actually uses Constant + NormalOffset.
- Bias too large → Peter Panning (light leaking); premises = closed models, correct front/back faces, avoid thin objects.
- Packing depth into RGBA uses 255, not 256 (worse precision and inconsistent hardware behavior).

### 6.3 Cheap Mobile Approaches

- **The shadow technique spectrum**: blob shadow quad (extremely high cost-effectiveness) → planar projection → Shadow Atlas projection (reusable frame-to-frame when the light and casters are static) → Shadowmap. Static scenes: bake into the Lightmap first.
- **Projector + RT real-time shadows** (widespread in mobile games): RT in **R8 format** (2048² is only 4MB), AA off, Clamp, no DepthBuffer; CommandBuffer.DrawRenderer submits with better batching than SetReplacementShader; cull casters by frustum + visibility, both conditions.
- **PerObject/Modulated Shadow**: one small Shadowmap per character covering both self-shadowing and the ground projection, blended with DstColor Zero. Downsides: multiplicative tinting rather than true occlusion, multiple copies stack incorrectly, and view-angle artifacts.
- **Contact Shadow**: short-range screen-space raymarching (0.1–0.5m) supplementing near-range CSM precision (Shadowmap precision is unfit for fine leaf/hair self-shadows).
- Translucent shadow reception: Transparent skips the shadow path → a custom shader samples the Shadowmap to force the math, and **the shadow darkens where they stack**.
- Shadow caster culling: content drawn via ComputeShader/GPU Instancing (trees/grass) isn't caster-culled by the engine — build your own light-space AABB clipping (mind the "body outside the frustum but projection lands inside" miss).

### 6.4 The Lighting Side

- Per-pixel lighting cost ≈ light count × screen coverage × sample count; for many lights use Forward+ / clusters, or degrade to per-vertex.
- Baking route: Stationary/Mixed bakes static shadows and indirect light into Lightmap/Shadowmask, drawing only the dynamic delta; multiple shadow types stacking → bake Shadowmask first, then layer dynamics.
- PBR applicability: PBR on the hero/NPCs alone is usually acceptable (small screen share, brief duration); **be careful with PBR on large-area objects like terrain on low-end**. A low-spec shader tier can drop wholesale to Blinn-Phong.

## 7. Common Pitfalls Checklist

**Measurement traps**

1. In a multithreaded-rendering build the main thread shows only the RenderLoop Job, hiding real submission time — **use a non-multithreaded build for QA/localization**.
2. A high BuildBatch can be a statistics misalignment ("waiting for the previous frame's Present"), not this frame's submission being slow.
3. An unremarkable WaitForPresent ≠ an idle GPU; Deep Profiler inflates; Editor memory/render data ≠ device.
4. The Triangle statistic counts triangles rendered this frame; multi-pass/dual cameras double it — when it disagrees with DCC triangle counts, check here first.

**Batching and instancing**

5. SRP Batcher silently failing on device: a Uniform declared in the CBuffer but missing from Properties (GLES-specific; the Editor shows compatible).
6. Surplus keywords left in serialized materials break batching; after cleanup the cost can differ by ~20%.
7. MaterialPropertyBlock breaking SRP; forgetting instancing code in one pass of a multi-pass shader; AssetBundle loading dropping the Static flag.
8. Instancing net loss: CPU down, GPU Present up, framerate down — confirm GPU headroom first in high-vertex-count scenes.
9. Tuning RenderQueue for forced batching breaks Early-Z, passing Overdraw to the GPU on low-end; manually merging a huge mesh destroys spatial locality and disables CPU culling.

**GPU side**

10. A shader sampling _CameraDepthTexture triggering a depth re-render, doubling DrawCalls.
11. R11G11B10 has no alpha channel → the post-processing chain loses alpha; chained multi-pass post-processing eats bandwidth.
12. Bandwidth metrics aren't comparable across devices — longitudinal only; ineffective Mipmaps (all sampling on Mip0) is a hidden bandwidth hog.
13. Relying on HSR/FPK hardware culling: capacity-full flushes, disabled Early-Z, no effect on transparency — scene complexity control remains the foundation.
14. CommandBuffer isn't always faster: Blit copy-backs can spike Present, RT thrash is case-dependent — verify each item on device.

**General decision rules**

15. High DC but low Batches and unremarkable time → don't chase DC.
16. Visible-primitive ratio < 50% → split large models to keep culling granularity.
17. Before optimizing, locate the segment (culling/submission/wait/fixed cost) and the side (CPU/GPU); a high wait segment → look at GPU metrics first.
18. Every threshold is a reference value: run the target device through the "disable items one by one" verification method to establish your own baseline.
