# Core Glossary — Do-Not-Translate List

> 所有 locale 共用。规则：**列内术语在任何语言版本中保持英文原文**（可括注当地语言说明词）。
> 每语言另配 ~30 词「翻译对照表」，由各 locale 的翻译轮产出。
> 来源：现有中英副题（memory.md / loading.md）+ v1.0.0 全文抽取。P2 翻译时以本表为准。

## 引擎与管线

| 术语 | 说明 |
|---|---|
| Unity / Unity Editor / Unity version | — |
| URP / HDRP / SRP / Custom SRP | — |
| SRP Batcher / GPU Resident Drawer / GPU Resident Drawer | — |
| Scriptable Render Pipeline | — |
| IL2CPP / Mono (backend) / AOT / JIT | — |
| Burst / Jobs / DOTS / ECS / C# Job System / Bake | — |
| AssetBundle / Addressables / Resources | — |
| Build settings / Development Build | — |
| Tuanjie（团结引擎）| 仅中文版语境可保留中文 |

## Profiler 与 marker 名

| 术语 | 说明 |
|---|---|
| Profiler / Frame Debugger / RenderDoc | 工具名 |
| WaitForTargetFPS / Gfx.WaitForPresent / Present / VSync | marker 名 |
| PlayerLoop / Director.PrepareFrames | — |
| Canvas.SendWillRenderCanvases / Canvas.BuildBatch | Rebuild/Rebatch 段 marker |
| MeshSkinning / Cloth / RenderLoopJob | — |
| GC.Collect / GC.Alloc / Unity.NativeMemory | — |
| Self Time / Total Time / GC Alloc/GC Alloc | — |
| Physics.Processing / Physics.CheckCapsule / Physics.CheckSphere | — |
| Animator / Mecanim / Blend Tree / State Machine | — |
| Systrace / perfetto / Instruments / Xcode / AGI / System Profile | 工具名 |
| Arm Streamline / uProf / VTune / perf / Valgrind / PerfDog | 工具名 |
| Mali / Adreno / PowerVR / Vivante / Metal / Vulkan / OpenGL ES | API/厂商 |

## 渲染与图形

| 术语 | 说明 |
|---|---|
| DrawCall / Batching / Static & Dynamic Batching / Instancing / GPU Instancing | — |
| Overdraw / Fill Rate / Bandwidth / Tile-Based Rendering (TBDR) | — |
| Render Texture / RT / Render Scale / Super Resolution / Upscaling | — |
| Post Processing / Bloom / DOF / Color Grading | — |
| Shadow / Shadow Cascades / Shadow Distance | — |
| LOD / Impostor / HLOD / Culling / Occlusion Culling | — |
| Mipmap / Texture Compression / ASTC / ETC2 / BC7 / PVRTC | — |
| Texture Array / TextureAtlas / SpriteAtlas | — |
| Shader / Shader Variant / Shader Warmup / Shader Stripping | — |
| Pass / Vertex / Fragment / Pixel / Compute Shader | — |
| UBO / SSBO / float4 / SIMD / AVX2 / NEON / SVE | — |
| AoS / SoA / Prefetch / Branch Divergence / warp / SIMT / numThreads | — |
| Spherical Harmonics / SH / SH9 / EvaluateSH9 / PRT / Light Probes | — |
| Cache Miss / L1 / L2 / Cache Line / Texture Cache | — |

## UI

| 术语 | 说明 |
|---|---|
| UGUI / NGUI / FairyGUI | — |
| Canvas / Rebuild / Rebatch / Dirty | — |
| ScrollRect / RectMask2D / Mask / Clipping | — |
| TextMeshPro / TMP / Font Atlas / Dynamic Font | — |
| Layout Rebuild / ContentSizeFitter / VerticalLayoutGroup | 按需 |

## 内存 / GC / 加载

| 术语 | 说明 |
|---|---|
| GC Alloc / GC Pause / Incremental GC / Boehm-Garbage | — |
| Mono Heap / Native Heap / Private Other / PSS / RSS | — |
| UnloadUnusedAssets / Resources.UnloadUnusedAssets | — |
| Object Pool / Pool Capacity / Get/Return Reset | — |
| Reference Counting / Asset Reference / Leak | — |
| Deserialization / Awake / OnEnable / First Frame | — |
| OOM / Peak Memory / Memory Budget | — |
| VM_ALLOCATE | iOS 内存区名 |

## 指标与统计（保持英文缩写）

avg / p95 / p99 / peak / ms / MB / KB / FPS / frame time / frame interval /
budget-exceeding frame ratio / CPU bound / GPU bound / DrawCall count /
setpass / batch count / triangles / vertices / cycles / MHz / GHz / °C /
thermal throttling / overheat / frame drop / stutter / hitch / spike /
cold start / hot start / device tier (low/mid/flagship) / baseline /
regression / A/B / CI gate / trace / capture / repro / repro case

## 平台与生态

Unity / WebGL / Android / iOS / iPadOS / visionOS / Switch / PS5 / Xbox /
Steam Deck / WeChat Mini Game（中文版语境可用「微信小游戏」）/ UWA /
RenderDoc / AGI (Unity Analysis)

---

## 翻译惯例（各 locale）

| Locale | 惯例 |
|---|---|
| zh | 现成：技术名词英文原文 + 中文正文（v1.0.0 即此风格，回迁时不改） |
| ja | API/marker 英文原文；领域词片假名 + 括注英文（バッチング (batching)） |
| es | API/marker/包名英文原文；判读动词类术语（stuttering→tirones 等）配对照表 |
| pt-br | 同 es，独立对照表（engasgos/travões 等） |
| ko | API/marker 英文原文；外来语惯例（드루콜 (DrawCall) 首个出现处括注） |