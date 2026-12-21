# 渲染性能优化手册

> 通用 Unity 渲染性能优化参考：移动端为主、PC 作对照。覆盖渲染 CPU 侧与 GPU 侧的成本构成、合批与实例化取舍、GPU 架构原理、指标判读、阴影光照与常见坑。不依赖任何商业诊断工具——测量手段为 Unity Profiler、Frame Debugger、RenderDoc、引擎自带统计与 GPU 硬件计数器（获取途径见 5）；文中的数字均为经验参考值，跨设备/跨项目使用时须以目标机型复核。

**总排查原则：先定位侧，再定位段，最后选路。**

1. 先看 CPU/GPU 谁瓶颈：主线程 Camera.Render 耗时 vs WaitForPresent/WaitForGPU 类等待项（1.2）。
2. CPU 瓶颈再拆四段：剔除 / 提交 / 等待 / 固定成本（1.1）。
3. GPU 瓶颈按填充率→架构→指标逐层下探（3–5）。

三条降低 CPU 提交开销的通用路径（贯穿全篇）：

- **降数量**：剔除、LOD、层级控制、减少重复物体；
- **合批**：静态合批 / SRP Batcher / GPU Instancing / 动态合批按条件选择（2）；
- **降单次提交代价**：简化 Shader 状态、减少重复的 Set/Upload（SRP Batcher 属此类）。

## 1. 渲染 CPU 侧成本构成

### 1.1 一帧渲染 CPU 的四段拆解

在 Unity Profiler 的 Camera.Render 下可把渲染 CPU 耗时拆为四段，**先定位段归属再选优化路**：

| 段 | 内容 | 典型症状与去向 |
|---|---|---|
| 剔除段（Culling） | 可见性判断、UI Canvas 剔除、阴影投递物裁剪 | Culling 占比经验参考 10%–20%，**超过 20% 需注意**（1.3） |
| 提交段（Batching / DrawCall 准备） | 静态合批、动态合批、SRP Batcher、Instancing 打包、状态切换 | 提交耗时高 → 2 合批体系 |
| 等待段（Wait / Present） | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | 这段高往往**不是 CPU 瓶颈**而是 GPU 瓶颈或垂直同步（1.2） |
| 固定成本段（渲染准备） | 单相机固定开销：阴影、后处理、Occlusion 管理、RT 切换 | 单模型/单相机耗时高时的主要来源，逐项核对各控制项与启用时机 |

### 1.2 等待段消长——判定真瓶颈

- **WaitForTargetFPS 与 BuildBatch 互斥消长**：开垂直同步时等待体现在 WaitForTargetFPS，关闭时体现在 BuildBatch；两者取其一高不算瓶颈，要看等待的「下一环」。
- **Gfx.WaitForPresent（多线程渲染）/ Graphics.PresentAndSync（单线程渲染）**：主线程 Present 等待 + 垂直同步等待；**该值高 = GPU 负担重**，应从降面数、简化 Shader、降分辨率入手。安卓多数设备垂直同步不可关。
- **WaitForGPU 高 = GPU 瓶颈**。注意 WaitForPresent 不明显也不等于 GPU 无压力——需配合 GPU 侧指标（5）交叉验证。
- **RenderThread 高 ≠ 渲染压力**：可能在等 MeshSkinning、Cloth 等 Job。
- **WaitingForJob 高**：可能是 UI 的 Canvas 重建 Job 未完成导致渲染线程等待（UGUI 的部分计算在早期版本后移出主线程）。

### 1.3 DrawCall 与 Batches 判读

- 一般 **DrawCall ≥ Batches**；两者口径不同（Batch 更接近平铺后的合批结果）。
- **关键决策规则：SRP 管线下 DrawCall 数百甚至近千，但 Batches 只有两三百且渲染耗时不高 → 不必单独压 DC。** Batches 少说明状态切换少，CPU 真正付的是切换与提交的代价，而不是 DC 计数本身。
- 驱动层提交次数（如 glDrawElements）≠ Batches，口径不同不可直接对比。
- **Triangle 统计是当前帧渲染的面片数**而非场景模型面数：多 Pass Shader 或双相机同渲会翻倍计。
- UGUI 场景用 Canvas.RenderSubBatch 峰值直接当 UI 提交次数读（移动端实测曾见数百次提交对应数毫秒；部分 Unity 版本 marker 名为 CanvasBatchIntermediateRenderer.RenderSubBatch，同族口径）。
- 剔除侧判读锚点：Camera.Render 下钻中 Culling 占比 10%–20% 为健康区，超过 20% 需注意。

### 1.4 数量级参考（须按目标机型复核）

| 指标 | 参考值 |
|---|---|
| DrawCall 主体范围（低端机） | 0–150（场景总口径 0–200） |
| 场景面片峰值 | < 10 万 |
| 蒙皮网格单面数 | < 1500 面 |
| 粒子渲染耗时（Update + Draw） | < 3ms；Playing 粒子系统数帧峰 ≤ 50（Active 口径，低内存机型） |
| UI DrawCall 健康区（主界面） | 20–30 |

### 1.5 剔除体系选型（Culling 段下钻后）

Culling 占比超标或提交量虚高时，按算法全家福选路：

| 算法 | 阶段 | 要点与代价 |
|---|---|---|
| 视锥剔除 | 应用阶段 | 包围体近似求交，最有效手段之一，通用必开 |
| 距离剔除 | 应用阶段 | 按物体-相机距离直接剔，需按场景调参；大量植被实例场景适用 |
| Occluder 软件剔除 | 应用阶段 | CPU 构造低分辨率 Z-Buffer，画大遮挡体后查小物体包围盒；需美术指定遮挡体、占 CPU、无 GPU Stall——场景有大遮挡物时用 |
| Occlusion Query（硬件遮挡查询） | 深度测试→应用 | 渲包围盒/Proxy 回读 Sample 数；**回读走 PCIe 慢，通用解法＝回读前一帧结果决定当前帧可见性**（包围盒保守，错判影响小）——中等规模场景 |
| 自建剔除 / PVS | 应用阶段 | 大世界按格子预计算可见集；配合 Chunk 流式加载 |

- **阴影投递物是隐藏剔除账**：投递物面数 × Shadowmap 分辨率是阴影两大乘数（6）——大场景先查阴影投递裁剪，再查主渲染剔除。
- **合批与剔除的矛盾**：手动合超大 Mesh 后 CPU 剔除以整 Renderer 包围盒为单位，包围盒相交即整份数据进 GPU 前端——保留拆分粒度让剔除生效，合批交给 SRP Batcher / Instancing（2.5 反例互证）。
- **CullingGroup 类监听接口**按实例数线性付费（4000 实例 ≈ 2ms 中端机口径），大量可见性切换的物件优先走它而非逐个 SetActive。

### 1.6 Impostor 替代体

剔除解决「不画什么」，Impostor 解决「换成更便宜的东西画」：用预烘的朝向贴图、Billboard 面片或点云（即 impostor/billboard 替代体）替换远处或大量的完整模型，把顶点提交与 PS 成本压到极限。典型场景是植被/草/碎石的大面积远景与「海量重复但穿插打乱」的物体（Instancing 的负优化反例场景，2.5 互证）。代价与限制：替代体贴图占内存、视角变化时朝向切换可能跳变、光照与阴影表现打折——远景 LOD 的另一条路线，选型时按目标距离档位与画质容忍度权衡，真机复核。

## 2. 合批与实例化取舍

### 2.1 四种方式选择表

| 方式 | 合批条件 | 优点 | 缺点 / 限制 |
|---|---|---|---|
| 静态合批 | 不同 Mesh + **相同材质球**（勾 Static 即合入合并网格，各为 SubMesh） | 省顶点绑定与几何传递、消除相邻同材质切换 | 离线合并含重复顶点 → 包体与内存变大；运行时合并有 CPU 短时峰值；lightmap 面不能传统合批（lightmapIndex 占 UV2） |
| SRP Batcher | 不同 Mesh + **相同 Shader 且变体相同**（无视材质属性差异） | Batch 内无 CPU Write；材质数据常驻显存不重复上传 | CBuffer 显存固定开销；不支持 MaterialPropertyBlock；只支持 Mesh/SkinnedMeshRenderer；真机有静默失效坑（2.4） |
| GPU Instancing | **相同 Mesh + 相同材质**、大量重复 | 合批同时可省逐物体提交；逐物体差异走 CBuffer/Instanced 数据 | **可能负优化**（2.5）；易被穿插打乱；多 Pass Shader 每个 Pass 都要写 Instancing 代码 |
| 动态合批 | 小网格、顶点 < 65536 | 零配置 | 新管线下最不推荐；蒙皮 Mesh 不支持；合出的大网格发显存后即释放（原始网格仍常驻） |

**组合策略（URP 项目经验）**：SRP Batcher 为主力（排除 Shader 不支持或穿插导致的合批失败），辅以运行时静态合批（集中不重复的小物件）+ GPU Instancing（大量重复模型）。UI 与粒子走各自合批路径需单独分析。双兼容时优先 SRP；用 MaterialPropertyBlock 会打断 SRP，此类物体顺延走 Instancing。两者可复合：3D 场景走 SRP + 重复物体走 Instancing。

### 2.2 SRP Batcher 原理

传统管线每次 Draw 前要重复做大量材质数据准备（材质越多 CPU Setup 越重）。SRP Batcher 把材质数据持久化在 GPU 显存，内容不变就不重新上传；引擎内建属性走专用快速收集路径。抓帧可见三个 cbuffer：

- cbuffer0 = 全局 Shader 变量（一帧刷一次）；
- cbuffer1 = UnityPerDraw（固定大小环形缓冲反复使用，只变区间指针）；
- cbuffer2 = UnityPerMaterial（相同材质完全不变）。

开启后 Draw 事件数可减近一半，单物体也走实例化绘制。经验对照：**优化 CPU 提交要盯「重复的 Set/Map/Upload」而非 API 调用个数**——消除冗余调用的优化可能几乎不涨帧率，而 buffer 上传优化收益显著。

### 2.3 合批中断源清单（合不上批时逐项排查）

1. 不同材质物体**位置穿插**：穿插顺序会把 N 个 Batch 撕成 N~2N 个。
2. **Cull 状态不同**（Off/Back/Front 任一不同即断）：统一 Cull 值；透明物体因排序需求难强改。
3. **unity_LightmapST 不同**：解法 = 静态合批（UV 变世界空间后统一）或 GPU Instancing（进 CBuffer 即合批）。
4. **Lightmap index 不同**：不能传统合批，SRP Batcher 除外。
5. **材质残留关键字**（序列化残留多余 Keyword 的引擎 Bug）：清理后移动端实测 CPU 渲染开销可差 20% 量级。
6. **CBuffer 中有而 Properties 中没有的 Uniform**：GLES 真机 SRP 静默失效而编辑器显示兼容（2.4）。
7. **MaterialPropertyBlock**：直接打断 SRP。
8. **RenderQueue 不相邻**：非紧邻 Batch 需队列相邻才能合。
9. **多 Pass Shader**：GPU Instancing 必须每个 Pass 都写 Instancing 代码。
10. 粒子系统：SRP 下仅 Mesh 模式支持实例化且收益有限。

### 2.4 SRP 真机 vs 编辑器差异（只在真机暴露的坑）

- GLES 真机上，Shader 存在「在 CBuffer 中声明却不在 Properties 中」的 Uniform → SRP Batcher 静默失效，编辑器里却显示 Compatible。排查法：逐 Shader 核对 CBuffer 声明与 Properties 列表一致性。
- 自定义 SRP 的 Feature Block 必须按 Unity 分配的偏移大小对齐声明，否则 cbuffer overlap 数据错乱。
- 引擎版本行为按目标版本核实：SRP Batcher 的兼容判定、真机表现随版本变化明显。

### 2.5 Instancing 可能负优化（决策前置检查）

移动端实测模式：同一批实例化对象切到 GPU Instancing 后——

- 小顶点量（几十顶点）：CPU 提交约降一半，GPU Present 小幅上升，净收益为正；
- 大顶点量（上千顶点）：CPU 提交仍下降，但 **GPU Present 翻倍式上升，帧率反降**。

原因：Instancing 把逐物体的提交代价转嫁给 GPU 顶点处理，且逐实例数据整体提交削弱了细粒度剔除的空间局部性。**教训：上 Instancing 前必须确认 GPU 侧有余量；CPU 瓶颈与 GPU 瓶颈的收益不要互相搬移。** 用 CommandBuffer 版可再省 Update 开销与 GC。

相关反例——「降 DC ≠ GPU 变快」：手动把跨区域小网格合成超大 Mesh 后，CPU 剔除以整 Renderer 包围盒为单位，包围盒相交即整份数据进 GPU 前端，顶点处理与传输开销已经产生。**解法：保留拆分粒度保证空间局部性让 CPU 剔除生效，合批交给 Static Batching / GPU Instancing / SRP Batcher。**

### 2.6 RenderQueue 强合批 vs Early-Z 权衡

调 RenderQueue 把不透明物体强行连续绘制可提升合批，但引擎默认近到远绘制不透明物体以喂 Early-Z；**强排序破坏 Early-Z 后，低端机（无硬件剔除）的 Overdraw 压力全部转嫁 GPU**。须按「CPU Batch 收益 vs GPU 填充率压力」权衡。推荐顺序仍为 Opaque → AlphaTest → Transparent；Opaque 与 AlphaTest 交叉渲染会引发深度回写卡管线。

### 2.7 静态合批与内存权衡

- 勾 Static → 大 VBO + 低 DC；不勾 → VBO 低 + DC 高。**经验参考：DC 已很低（如 50 上下）时可适当用 DC 换 VBO，降带宽与内存。**
- 合批网格顶点 > 65535 → 引擎改用 32 位索引，建议主动拆分网格。
- 切忌**不同顶点属性的网格拼合**——属性会互相补齐造成浪费；Submeshes 模型合并须逐 CombineInstance 重新指定 triangles。
- AssetBundle 加载可能丢 Static flag（多版本引擎 Bug）：改用 Prefab 化物体，或加载后手动调用静态合批 API。
- 大量小物体穿插断批且无法重排时：改用 Texture2DArray 材质把多材质合一；半透穿插断 SRP 时：分材质队列 / 合并材质 / 远处降为序列帧。

## 3. GPU 侧成本：填充率、Overdraw、透明与后处理

### 3.1 填充率与 Overdraw

填充率 = 每帧被着色（或混合）的像素总量，由「分辨率 × 每像素重复着色次数」决定。Overdraw 无公认测量公式（常见口径为 Σ绘制像素 / Σ屏幕像素，易被高占比帧拉偏），**价值在同一套工具口径下做排名与优化前后对比**。

经验参考线（须复核）：

| 指标 | 参考值 |
|---|---|
| 平均填充倍数 | > 3 需注意（有天空盒可放宽到 4） |
| 峰值帧 Overdraw | > 5 重视 |
| 粒子 Overdraw（中低端机） | ≤ 5 |

排查套路：Overdraw 走势图 + 同帧截图对照，找「面积过大、叠层过多」的源头。降 Overdraw 三板斧：降粒子数与同屏数、关闭离屏/远距粒子的 Update、缩小屏幕覆盖面积（全屏特效改小、八边形替 Quad、多层 Billboard 离线叠成序列帧）。

### 3.2 透明层数

Alpha Blend 不写深度 → 不卡管线但叠层 Overdraw 全部保留，且必须按距离排序、逐层混合。透明层数是填充率的第一放大器：

- 控制同时可见的透明层数（特效、UI 光效、水面、植被半透）；
- 半透能改不透明就改不透明（植被尽量不透明 + 形状贴合）；
- Alpha Test 走深度写入但「是否渲染要等 PS 算完」——老 GPU 直接杀 Early-Z，现代 GPU 可提前测后回写。谁更快 Case by Case。
- **特效降采样（透明特效半/低分辨率渲染）**：特效层单独渲到低分辨率 RT 再回采合成（1/2 或 1/4 起步），填充成本按面积平方级下降，软性模糊质感在特效上几乎无损；与 3.3 的 Bloom 下采样同思路。代价：多一次 Blit 与 RT 往返的带宽账（要计入，3.3/4 节）、边缘锐利或高细节的特效会发糊——大面积软特效收益大，硬边特效需真机比对画质后取舍。

### 3.3 后处理

- **OnRenderImage 的移动端代价**：哪怕只有一句 Graphics.Blit 也会显著掉帧。替代方案：OnPreRender 给 Camera 赋 RenderTexture、OnPostRender 做后处理，同效果实测可挽回大半帧率（中低端机更明显）。前提 = 无 HDR（Gamma 空间要 HDR 效果时可能负优化）；两者不能在同一相机混用。
- **多效果必须合并**：多个独立 Blit 各自往返是性能事故——整合到同一 Blit/同一 Shader，用 Keyword 开关各效果。每帧调用的材质属性 ID 要缓存，别用字符串键。
- **性能敏感参数**：DOF 开销由 Blur 尺寸决定（移动建议最小值，Bokeh 远贵于 Gaussian，不用 DOF 模拟边缘压暗改用 Vignette）；Bloom 降 Quality 与 ScreenPercentage 比直接关更平衡，下采样从 1/4 或 1/8 分辨率起始；SSR 后期基本不适合移动端。
- **局部 Bloom**：只对特效发光——高亮区域用 1/4~1/8 边长分辨率 RT 直接模糊（非原分辨率下采样），带宽可降 75%–94%（源口径，真机复核）；辉光贴图关各向异性/三线性过滤。
- **Clear 耗时高 = 后处理过用的症状**：同帧后处理越多、开辟的 Buffer 越多。先分高频/偶发，再「全关逐个开」二分定位。
- **深度纹理混用**：Shader 里采样 _CameraDepthTexture 会触发该相机深度渲染，DrawCall 可能翻倍；多相机场景优先用「后一相机 RT 颜色对前一相机深度」的链路。

### 3.4 RenderScale、动态分辨率与超分

RenderScale 与目标分辨率**相乘**生效，是最直接的填充率总闸。动态分辨率底层依赖平台 Memory Aliasing（Vulkan/DX12；GLES 无底层内存 API 不支持，退化软件缩放），前提是 GPU Bound。多 Pass 后处理串联易引发带宽瓶颈（实测可占总 GPU 带宽 20%+），降 RenderScale 与减后处理 Pass 应一起做。

降分辨率省下的填充率，可用**超分（Super-Resolution / Upscaling）**把画质补回来：以低于输出的分辨率渲染，再经空间或时序重建放大回目标分辨率（FSR/NIS 类空间重建、SGSR/TAAU 类时序重建，Unity 侧亦有 SGSR 等实现）。时序重建依赖相机抖动 + 历史帧，画质通常优于空间重建，但会与 TAA/MSAA、UI 清晰度相互牵制；重建 Pass 本身还有 Blit 回采与历史 RT 的带宽账，需计入（回读 3 节）。降分辨率路线与超分是同一变量的两面，选型时一并算账；效果以目标机型真机复核为准。

## 4. 移动端 GPU 架构与带宽

### 4.1 三种架构与演进动机：带宽即功耗

移动端 GPU 的第一杀手不是算力而是**带宽——带宽直接换算功耗与发热**（经验换算：10GB/s ≈ 1000mW，可占整机功耗 20%+）。三种架构因带宽而生：

- **IMR（桌面主流）**：不计成本追求吞吐，全屏 FrameBuffer 多次读写带宽大；
- **TBR（移动主流）**：把屏幕切成 Tile（主流 32×32），Tile 内 Depth/Blend 全在片上完成，MSAA 因此便宜；
- **TBDR**：在 TBR 上再加一次 Deferred（Binning），把像素着色延迟到可见性已知后执行，进一步消灭 Overdraw。

**TBR 的两个坑**：顶点数据 + 图元列表要先落显存再读回 → 顶点量巨大时带宽开销显著（移动端细分/几何着色开销大的根源）；跨多 Tile 的大三角形被重复光栅化多次。

### 4.2 各家硬件剔除：HSR / FPK / LRZ

- **HSR（PowerVR 系）**：像素级即时渲染，靠 Tag Buffer 维护「像素→图元」映射，绘制顺序无关，理论零 Overdraw。
- **FPK（ARM Mali 系）**：Quad（2×2）级前瞻像素剔除，深度 FIFO（约 128 项）去重；**依赖 Early-Z**——Early-Z 被关则失效，透明物体不生效。
- **LRZ（高通 Adreno 系）**：Binning 阶段用低分辨率 Z-Buffer 做图元剔除。

### 4.3 HSR/FPK 的失效条件——不能依赖硬件剔除

- **容量满会 Flush**：Tag Buffer / 深度 FIFO 装不下当前遮挡关系时主动 Flush，遮挡分次丢失 → Overdraw 回升。**三角形特别多的场景 TBDR 反而不擅长。**
- 真机验证 HSR 存在性：往相机前逐层叠加全屏不透明 Quad（越远 RenderQueue 越小），看帧率是否随层数掉——有 HSR 的机型叠很多层仍满帧，无 HSR 的机型两层就明显掉。低端机不保证有 → **大地形仍应把 RenderQueue 调靠后，让 Early-Z 在低端生效**；严格排序与合批冲突时按项目权衡。
- **结论：HSR/FPK 是「锦上添花」，场景复杂度控制（面数、Overdraw、剔除）仍是根本。** 芯片厂商官方口径也不轻易建议依赖硬件剔除（FPK 依赖 Early-Z 且要求较新架构；Adreno 官方仍建议从前到后排序）。

### 4.4 Early-Z 与渲染顺序

- 深度测试提前到 PS 之前，未通过者不执行 PS。**PS 中修改深度值即被禁用**；老硬件不支持反而降效。
- 推荐顺序：**Opaque → AlphaTest → Transparent**；AlphaTest 是否渲染要等 PS 算完，老 GPU 直接杀 Early-Z，现代 GPU 可「提前测不写深度、PS 后回写」，代价是阻塞同像素后续图元。
- 移动端延迟渲染省带宽正道：Vulkan 用 RenderPass 内 SubPass + InputAttachment 让 GBuffer 留在片上、一次写回；Metal 用 Memoryless 存储 + storeAction=Don'tCare 等价实现。

## 5. GPU 指标判读

> 获取途径：Clocks、带宽、Cycles 均为 GPU 硬件计数器，**Unity Profiler 拿不到**——需 GPU 厂商抓帧/追踪工具或平台侧计数器接口；可用性与设备/驱动相关，先在目标机型确认能读到对应 counter 再谈判读。

### 5.1 Clocks 定量预算

- **Clocks = 渲染一个画面的 GPU 工作量**，不受帧率影响（画面内容不变则不变）。
- **判定式：单帧 Clocks × 目标帧率 > 设备 GPU 最大频率 → 帧率一定跑不满。**
- 为避免高频段降频发热，**经验参考：Clocks 控制在最大频率的 80% 以内**。优化目标 = 把 Clocks 降到「正好跑满目标帧率」。
- **120fps 预算示例**：设备 GPU 最大频率 902MHz 时，902÷120 ≈ 750 万 cycles/帧，×80% ≈ **600 万 cycles/帧**的预算线。同法推 60fps/30fps。

### 5.2 图元与片元两维下探

- **总图元数** ≈ 引擎端提交的面片总数；**可见图元数** = GPU 端裁剪后实际着色的三角面。
- **可见图元比例经验参考 ≥50%**（大部分模型约一半面因朝向被裁）。比例很低 = 大面积模型（地形/建筑）未适当拆分——进视锥的面片不多但整份数据提交进了 GPU 前端。**图元处理过多对带宽和能耗影响大，剔除应尽量在程序端完成。**
- **Fragment Shaded = 每帧 Fragment Shader 总执行次数**，用渲染分辨率折算「屏数」：移动端实测 3500 万–5000 万 ≈ 14–20 个全屏——超过即填充率高压区，配合 Overdraw 走势定位。

### 5.3 带宽指标

- **带宽不直接影响帧率，但大幅影响能耗发热**；带宽瓶颈因 GPU 型号而异，无通用阈值。
- **各厂商采集参数不同 → 带宽指标只能同一设备纵向对比**（优化前后），不能跨设备横向比。
- 带宽高的排查序：**Mipmap 收益 > 纹理压缩**（先查 Mipmap 是否生效：Non-Base Level 采样占比过低 = 采样全走 Mip0）→ RT 分辨率与格式是主因 → 逐项关闭验证。
- 经验预留：**目标 30 帧要能渲 40 帧（预留 35% 性能）**供散热降频后仍达标。
- GPU 写带宽七构成：MRT、HDR 格式、大 RT 写、每帧 Clear、Pre-Z 冗余、ComputeShader 块写、多相机。

### 5.4 渲染资源与利用率

- 渲染资源分析可给出「一直在内存但从未参与渲染」的资源（不可见渲染物体、不合理打包加载策略）。
- 温度联动：CPU 与 GPU 芯片位置近，**CPU 压力大也带动 GPU 发热**——优化 GPU 发热须结合 CPU 压力一起看。
- RT 惯例上限：**1920×1080 分辨率、约 200 万像素、32 位**；超出即带宽大户。

### 5.5 Shader Cycles 四细分

总 Cycles 拆 **Arithmetic（数学）/ Interpolator（插值）/ LoadStore（寄存器）/ Texture（纹理）** 四项，快速定位瓶颈单元。复杂度过高危族：后处理、大地形、水体、高精度人物建模、粒子特效。处置方向：Texture/LoadStore 高→降精度、减采样次数、考虑半精度；Arithmetic 高→简化指令与分支；Interpolator 高→减少输出 varying；修后同口径复测。

## 6. 阴影与光照开销

### 6.1 成本构成

- **Shadowmap 两阶段**：灯光空间渲深度（投递物 × Shadowmap 分辨率 × 级联数）→ 主渲染时变换到灯光空间比较深度（采样开销 × 接收面覆盖 × PCF 次数）。阴影 ≈ 一次隐藏的「场景重渲」，投递物面数与 Shadowmap 分辨率是两大乘数。
- **级联（CSM）**：级联数越多精度越高、DrawCall 与 Shadowmap 内存成倍涨。经验做法：指数划分 + 手动比例混合；**Stabilize CSM**（旋转用视锥包围球算灯光空间 AABB）默认开启，代价是有效范围减小精度略降；**CSM 缓存**——远级联降更新频率（前几级每帧、后几级逐帧轮流）可显著摊薄成本。
- **软阴影**：PCF 扩范围用预计算 Poisson 分布 + 逐像素旋转噪声（Grid 采样有分层瑕疵）。PCSS 半影随距离变宽、采样多且不稳定，游戏中应用少。
- **选型经验（移动端真机横评结论）**：Close Fit（高分辨率、轻微摆动）画质好但 CPU 明显上涨且不稳；**低分辨率 + 一次 Blur（512² Shadowmap + 低分辨率 RT 两次高斯）即达美术期望，是甜点位**——单纯提 Shadowmap 分辨率意义不大。Blur 本质是多一次 Blit，要计入带宽。
- **可过滤 Shadowmap（VSM/ESM 等）**：软阴影有模糊阶段固定开销、硬阴影场景性能反降、有漏光与数值溢出边界——移动端不推荐替代 PCF；静态烘焙阴影可尝试预处理模糊。

### 6.2 Bias 与精度

- 三方案：Constant Bias（斜面残留误差）；Slope Scaled（θ→90° 发散必须 clamp）；Normal Offset（沿法线偏移、无发散）。Unity 实际用 Constant + NormalOffset。
- Bias 过大 → Peter Panning（漏光）；前提 = 模型封闭、正反面正确、避免薄物体。
- 深度 Pack 到 RGBA 用 255 不用 256（精度更差且硬件表现不一致）。

### 6.3 移动端廉价方案

- **阴影技术谱系**：假阴影面片（blob shadow，性价比极高）→ 平面投射 → Shadow Atlas 投射（光源与投射物不变可整帧复用）→ Shadowmap。静态场景优先烘进 Lightmap。
- **Projector + RT 实时阴影**（手游广泛）：RT 用 **R8 格式**（2048² 仅 4MB）、关 AA、Clamp、无 DepthBuffer；用 CommandBuffer.DrawRenderer 提交比 SetReplacementShader 批次更好；视锥 + 可见性双条件剔除投递物。
- **PerObject/Modulated Shadow**：角色单独一张小 Shadowmap 同时做身上自阴影 + 地面投影，混合 DstColor Zero。缺点：乘色非遮光有误差、多份叠加会错、特定视角穿模。
- **Contact Shadow**：屏幕空间短距 RayMarching（距离 0.1–0.5m），补 CSM 近距精度（Shadowmap 精度不适合细小叶片/发丝自阴影）。
- 半透明接收阴影：Transparent 不走阴影管线 → 自写 Shader 采样 Shadowmap 强制算，**叠加处阴影会变重**。
- 阴影投递物剔除：走 ComputeShader/GPU Instancing 绘制的内容（树/草）引擎不负责投递物剔除，需自建灯光空间 AABB 裁剪（注意「本体在视锥外但投影落在视锥内」的漏投）。

### 6.4 光照侧

- 逐像素光照成本 ≈ 光源数 × 屏幕覆盖 × 采样数；多光源用 Forward+ / Cluster 或降为逐顶点。
- 烘焙路线：Stationary/Mixed 把静物阴影与间接光烘进 Lightmap/Shadowmask，动态只画差异；多类阴影叠加 → 先烘 Shadowmask 再叠动态。
- PBR 适用性：只给主角/NPC 用 PBR 通常可接受（占屏小、时长短）；**地形等大面积物体低端机慎上 PBR**。低配档 Shader 可整体降 Blinn-Phong。

## 7. 常见坑清单

**测量陷阱**

1. 多线程渲染包下主线程只见 RenderLoop Job，真实提交耗时被藏——**提测/定位用非多线程包**。
2. BuildBatch 高可能是「在等上一帧 Present」的统计错位，非本帧提交慢。
3. WaitForPresent 不明显 ≠ GPU 无压力；Deep Profiler 有放大偏差；Editor 的内存/渲染数据 ≠ 真机。
4. Triangle 统计是当前帧渲染面片数，多 Pass/双相机会翻倍——与 DCC 面数对不上先查这里。

**合批与实例化**

5. SRP Batcher 真机静默失效：CBuffer 声明了但 Properties 里没有的 Uniform（GLES 特有，编辑器显示兼容）。
6. 材质序列化残留多余 Keyword 打断合批，清理后开销可差 20% 量级。
7. MaterialPropertyBlock 打断 SRP；多 Pass Shader 忘写某个 Pass 的 Instancing 代码；AssetBundle 加载丢 Static flag。
8. Instancing 净亏：CPU 降、GPU Present 升、帧率反降——大顶点量场景先确认 GPU 侧余量。
9. 调 RenderQueue 强合批破坏 Early-Z，低端机 Overdraw 转嫁 GPU；手动合超大 Mesh 破坏空间局部性让 CPU 剔除失效。

**GPU 侧**

10. Shader 采样 _CameraDepthTexture 触发深度重渲、DrawCall 翻倍。
11. R11G11B10 无 Alpha 通道 → 后处理链丢 Alpha；多 Pass 后处理串联吃带宽。
12. 带宽指标跨设备不可比，只能同设备纵向；Mipmap 未生效（采样全走 Mip0）是隐性带宽大户。
13. 依赖 HSR/FPK 硬件剔除：容量满 Flush、Early-Z 被关失效、透明不生效——场景复杂度控制仍是根本。
14. CommandBuffer 不总是快：Blit 回拷可致 Present 暴涨，RT 抖动个案与方案相关，逐项真机验证。

**通用决策规则**

15. DC 大但 Batches 小且耗时不高 → 不压 DC。
16. 可见图元比例 < 50% → 拆大模型保剔除粒度。
17. 优化前先定位段（剔除/提交/等待/固定成本）与侧（CPU/GPU）；等待段高先看 GPU 指标。
18. 所有阈值都是参考值：用目标机型跑一遍「逐项关闭验证法」确立自己的基线。