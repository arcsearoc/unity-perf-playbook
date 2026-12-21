# SIMD & Cache Mechanism Layer Playbook

> Engine-agnostic playbook. All numbers are experience-based reference values; re-validate on target devices before relying on them.
> This file covers only mechanisms, decision rules, and optimization patterns **that land on concrete actions**; instruction-set background, tool operation details, and corpus indexes are trimmed — conclusions and selection tables only.

## 1. SIMD Optimization Patterns

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **Traversal order > data structure**: linearly traversing a contiguous array is friendlier to the CPU cache than tree structures — at small data sizes a linear scan beats spatial structures; laying data out in access order raises hit rates (mechanism level: jobs-dots.md §7.3).
- **Warp / SIMT branch divergence**: 32 threads in a warp execute one instruction in lockstep; both if/else branches are taken (non-matching lanes masked) and `break` fails within a warp — branch divergence means double cost. Inside GPU kernels: **few branches, more arithmetic**; GPU caches are small and hide latency via massive parallelism, with branch prediction weaker than the CPU.
- **numThreads rounding**: ComputeShader thread-group counts are best multiples of 32/64, avoiding half-loaded tail warps (Mali architectures are the exception — different dispatch granularity).
- **float4 tiling and alignment**: tile per-object parameters into float4 channels (URP modes), lay out vertex attributes float4-aligned (ES3.0), so loads use wide instructions and can be vectorized.
- **DOTS one-line formula**: DOTS gains = cache friendliness + SIMD + multithreading + struct de-GC + LLVM Burst, all five stacked; missing any link (especially data organization first) discounts the gains — cross-checks with jobs-dots.md §Common Misconceptions 2 "DOTS makes it fast".
- **Branch-free formulation is the shared precondition for SIMD/GPU friendliness**: pure arithmetic combinations of the same input can be auto-vectorized by the compiler (CPU-side Burst/ISPC likewise saturate vector width); the branchy per-item version kills vectorization outright. Textbook case: 4.3 EvaluateSH9.

## 2. Cache Mechanism Layer Conclusions and TextureArray

> AoS/SoA mechanism layer: jobs-dots.md §7; prefetch/batching for GC traversal: scripts-gc.md §8; Texture L1 Miss <15% threshold: thresholds.md §10.

- **Texture L1 Cache Miss < 15% (recommended ceiling)**; over-budget investigation order: filtering mode (disable anisotropic/trilinear) → Mipmaps → compression format (ASTC).
- **Merging small files into large files** achieves IO prefetching effects; engine file handles are cached.
- **Non-clustered access in pathfinding-type workloads is the main cache-miss bottleneck**: NodeStruct 84B → SoA-style split rework is effective.
- **TextureArray failure mechanism and caveats** (2.1):

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 版 L17/L29 互证）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **Value positioning**: TextureArray exists to **blend multiple different textures in one draw call, saving state switches** — for batch-drawing homogeneous materials it's the right tool, not a cache killer in itself.
- **Failure mechanism**: when adjacent pixels sample across Array layers, every layer switch re-fetches a texel block — measured: a terrain ID-map scheme (all ground textures as a TextureArray) drove **Texture L1 Cache Miss to 77%** (iPad Air 5; drops when not used).
- **Caveat 1**: when adjacent pixels' Array IDs are **highly consistent**, the array's state-switch savings can't be harvested while the full cache cost is paid — a single texture or atlas layout suits better.
- **Caveat 2**: draw partitioned by material to reduce cross-ID adjacent pixels — keep sampling within one screen region on the same layer.
- **Caveat 3**: ID-map schemes should prefer a **single-texture layout** (pack multiple ground textures into one large image/atlas), using UV offsets instead of layer-switch sampling; when an Array is truly needed, combine Mipmaps and compression formats to shrink per-layer texel volume (thresholds and investigation chain: thresholds.md §10).

## 3. Cache Miss Tool Selection

> General methodology: **first confirm a high Memory Bound share → localize to function/DrawCall → then fix data organization and access patterns**. Tools only answer "where it misses"; the fixes live in the mechanism layers of §1 and §2.

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 Selection quick reference

| Scenario | First choice | Alternative |
|------|------|------|
| x86 desktop/Editor CPU miss attribution | VTune Memory Access | perf record |
| AMD Zen console-side | uProf IBS (Zen 2+ sampling accurate to the instruction stream; `_LAT` gives the true latency of a single miss directly) | VTune (usable in event-degraded mode) |
| Quick Linux triage | perf stat first for the miss rate (**misses/references above ~5–10% is worth a deep dive**), then record down to functions and assembly lines | likwid |
| A/B comparison without a PMU (CI/VMs) | Cachegrind/Callgrind source-line attribution; **use only for relative before/after deltas of layout changes**, never mixed with absolute device values | — |
| Unity function-level hotspot entry | Unity Profiler CPU module (no cache-miss counters itself; answers where; **why: bolt on VTune/uProf**) | Deep Profiler |
| Mobile texture-cache aggregate metric | UWA GPU Counter (Texture L1 Cache Miss %; threshold: thresholds.md §10) | AGI System Profile |
| Cross-platform version regression alarms | PerfDog (timeline trends pin the degradation window, then capture fine-grained in UWA/Streamline; **it's an alarm, not a microscope**) | — |
| Mali/Adreno deep analysis down to DrawCall | Streamline (capturable on non-rooted Android; timeline-aligns counters with CPU/GPU passes) / AGI (cache-behavior counters) | Graphics Analyzer |

### 3.2 C# / .NET ecosystem

> C# tools answer "which managed function is expensive"; hardware-counter attribution still needs VTune/uProf/perf. In Unity scenarios, the C# layer uses Profiler+EventPipe; hardware tools come in at the native/engine layer.

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**: official .NET CPU+memory analysis, aligning hot functions with GC/allocation patterns — the first link in the "shortlist functions, then hand to hardware tools" chain. No L1/L2 miss counters.
- **EventPipe family (dotnet-trace / dotnet-counters / dotnet-gcdump)**: cross-platform low-overhead capture, no hardware PMC — for indirect cache signals like "abnormal GC pressure/allocation rate".
- **BenchmarkDotNet HardwareCountersDiagnoser**: ETW hardware counters embedded in benchmarks, reporting L1/L2/L3 misses per benchmark — **the open-source path closest to "cache miss attributed to a function" on the C# side** (Windows + ETW PMC).
- **TraceEvent library**: the C# library for ETW/EventPipe capture and processing (underlies PerfView), suitable for embedding in custom tools; use it to collect PMC counters directly without BenchmarkDotNet.
- **dotMemory**: managed heap analysis — object graph size, fragmentation, allocation hotspots, i.e. "upstream of cache friendliness".
- **Conclusion**: cache-miss analysis on the C# side = ETW PMC (Windows) or bolted-on perf/VTune (Linux) — no standalone open-source wheel. Unity's C# layer on mobile has no ETW — use Unity Profiler + Deep Profiler to shortlist functions; hardware miss counts come from the device side (UWA/Streamline).

## 4. Spherical Harmonics and EvaluateSH9 Vectorization

> Full SH reference: mechanism-level conclusions + basis-function table + code + adjacent-approach selection table; SIMD vectorization background: §1.

### 4.1 Intuition and mathematical definition

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **What it is**: a function L(θ,φ) on the sphere (how much light comes from a direction) as a weighted sum of orthogonal basis functions — the weights are the coefficients. Low-frequency smooth lighting needs only the first few bands; thousands of cubemap texels compress into 9–27 numbers. The spherical version of a Fourier series; l = frequency resolution.
- **Orthonormality is the most valuable property**: basis functions have pairwise inner products of δ — the inner product of two functions equals the element-wise dot product of their coefficients, so **projection = product integration, convolution = coefficient multiplication** (under rotation-symmetric kernels) — lighting math never returns to sphere sampling.
- **Basis function table**: L0 constant, 1 term; L1 linear y/z/x, 3 terms (**Unity axis order [y,z,x]**, the Geomerics convention — differs from Wikipedia; mind coefficient porting); L2 quadratic xy/yz/3z²−1/xz/x²−y², 5 terms. Through order L there are **(L+1)²** coefficients; each order adds 2L+1. Graphics uses real SH (coefficients stored directly as floats).
- **Naming trap**: in the literature L1 is sometimes called first-order and sometimes second-order (counting bands vs l values) — check the table before reading a paper.

### 4.2 Application scenarios

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH ambient / IBL**: project a cubemap into coefficients; runtime EvaluateSH(normal) yields diffuse irradiance directly — skipping whole environment-map sampling.
- **Light probes**: Unity Light Probes store 27 floats per probe (9 coefficients × RGB); APV is the same-family upgrade (SH + SkyVisibility, supporting dynamic skylight occlusion but not dynamic lights).
- **PRT precomputed radiosity transfer**: the "incoming light → outgoing" transfer operator (shadows, interreflection) is also projected to SH; runtime = **dot product** of transfer and lighting coefficient vectors — dynamic lighting + soft shadows + low-frequency interreflection in real time.
- **High-frequency extensions**: reflection probes bucketed by roughness; 3DGS view-dependent colors stored as SH coefficients per splat.
- **Triple-product bottleneck**: multiplying two SH functions (visibility × radiance) has no cheap formula; at medium-high frequencies the triple product becomes the main cost.
- **Pre-divide-by-PI trick**: cosine convolution in the SH domain is per-band constant multiplication; APV pre-divides coefficients by PI, saving runtime ALU.

### 4.3 EvaluateSH9: from the branchy version to the vectorized version

<!-- source: …/articles/PRTGI1.md L80–130（参考 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

The old version walks an if-chain per basis function, running full conditional logic on every call inside the loop:

```hlsl
// Old version - heavy branch logic
float SH(in int l, in int m, in float3 s) {
    if (l == 0) return kSHBasis0;
    if (l == 1 && m == -1) return kSHBasis1 * y;
    // ... 9 items, one if each
}
for (int shIndex = 0; shIndex < 9; shIndex++)
    contribution = SHProject(shIndex, dir) * totalRadiance * ...;
```

The vectorized version — computes all 9 basis values at once, unrolled multiplication by normalization constants, contiguous array access at the use site:

```hlsl
void EvaluateSH9(in float3 dir, out float sh[9]) {
    float x = dir.x, y = dir.y, z = dir.z;
    sh[0] = 1.0;                    // L0 constant
    sh[1] = y;  sh[2] = z;  sh[3] = x;          // L1 (Unity axis order)
    sh[4] = x * y;                              // L2
    sh[5] = y * z;
    sh[6] = 3.0 * z * z - 1.0;                  // Y_2^0, = 2z²-x²-y² (½ folded into constants)
    sh[7] = x * z;
    sh[8] = x * x - y * y;
    [unroll] for (int i = 0; i < 9; ++i)        // multiply normalization constants
        sh[i] *= kSHBasisCoef[i];
}
// Use site: one evaluation, contiguous array access
float shCoeffs[9];
EvaluateSH9(dir, shCoeffs);
[unroll] for (int i = 0; i < 9; ++i)
    contribution += shCoeffs[i] * totalRadiance * ...;
```

- **Computation flow**: basis values (polynomials of dir) → unrolled multiply by kSHBasisCoef for normalization → element-wise multiply-accumulate against radiance/transfer coefficients; the whole path is multiplication, subtraction, and array access — **no branches**.
- **The `3z²−1` equivalent rewrite**: Y₂⁰ = (3z²−1)/2 with the ½ omitted (folded into constants), and using z² with x²+y²=1−z²−x² to save one squaring.
- **Why vectorize (SIMD/GPU dual-friendly)**: the 9 basis functions are pure arithmetic combinations of the same dir — the compiler can auto-vectorize (float4 packing xyz+constant), and CPU-side Burst/ISPC likewise; the branchy version testing l/m per item kills vectorization. On GPU, if-chains occupy instruction slots and raise register pressure even when warp-uniform (warp/SIMT mechanics: §1). Basis values depend only on dir — compute once, store, and reuse; the dot-product stage degenerates into a pure FMA pipeline.

### 4.4 Pros, cons, and applicability boundaries

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **Strengths**: tiny storage (27 floats/probe vs thousands of cubemap texels); cheap evaluation (one EvaluateSH9 + dot product ≈ a few dozen FMAs); frequency-domain math (rotation, convolution, addition, interpolation) all happens in coefficient space — linear interpolation of coefficients between probes gives smooth transitions.
- **Only suitable for low-frequency smooth signals**: ambient, diffuse GI, soft shadows, large-scale interreflection are fine; **high-frequency detail (sharp shadow boundaries, specular highlights, crisp projected patterns) blurs or rings** (Gibbs phenomenon).
- **The order-vs-frequency ceiling**: coefficients grow as (L+1)² and triple-product cost rises with them — the practical sweet spot is L2 (9 coefficients); L36 is for offline/special cases.
- **PRT density trade-off**: more PRT data → probe density lower than APV → high-frequency Diffuse ignored, suiting semi-outdoor; indoor high frequencies need Surfel/Brick-style supplementary structures.
- **Decision mnemonic**: **signal variation scale ≥ probe spacing → SH suffices; higher frequencies below probe spacing → texture/cache routes**.

| Need | Choice | Reason |
|------|------|------|
| Static diffuse GI | Lightmap / APV | Cheapest probes; APV avoids UV2 |
| Dynamic lighting + low-frequency interreflection | PRT (SH transfer) | Dot-product real-time, L2 suffices |
| Dynamic light direction changes | SH ambient re-projection | Rotation/addition cheap in coefficient space |
| Sharp shadows/speculars | Shadowmap / reflection-probe cubemap | SH high-frequency ceiling insufficient |
| View-dependent appearance | per-splat SH (3DGS) / BRDF projection | Standard directional-function representation |

> CacheMiss trade-off of storing SH coefficients as a 3D texture (RGB111110Float): PRTGI1.txt L43.