# SIMD 与缓存机制层手册

> 通用手册。所有数字均为经验参考值，落地前必须在目标机型上复核。
> 本文只讲**能落到优化动作上**的机制、决策规则与优化模式；指令集背景、工具操作细节与语料索引已删减，只留结论与选型表。

## 1. SIMD 优化模式

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **遍历顺序 > 数据结构**：直接线性遍历连续数组比树形结构对 CPU Cache 更友好——小数据量时线性扫描赢过空间结构；数据按访问顺序排列增命中率（机制层详见 jobs-dots.md §7.3）。
- **warp / SIMT 分支发散**：一个 warp 内 32 线程锁步执行同一条指令；if/else 两个分支都会走（不匹配的 lane 被掩码），`break` 在 warp 内失效——分支发散即双倍代价。GPU kernel 内**少分支、多算术**；GPU Cache 小、靠 massive parallelism 掩盖延迟，分支预测弱于 CPU。
- **numThreads 取整**：ComputeShader 线程组数最好是 32/64 的整数倍，避免尾部 warp 半载（Mali 架构例外，其发射粒度不同）。
- **float4 平铺与对齐**：逐对象参数平铺成 float4 通道（URP 模式）、顶点属性按 float4 对齐排布（ES3.0），让取数走宽加载指令、可被向量化。
- **DOTS 一句话公式**：DOTS 收益 = 缓存友好 + SIMD + 多线程 + struct 去 GC + LLVM Burst，五者叠加；缺任何一环（尤其数据组织先行）收益都会打折——与 jobs-dots.md §误区 2「上了 DOTS 就快」互证。
- **无分支写法是 SIMD/GPU 双友好前提**：同输入的纯算术组合可被编译器自动向量化（CPU 侧 Burst/ISPC 同理吃满向量宽度）；分支版逐项判断则向量化直接失效。教科书案例见 4.3 EvaluateSH9。

## 2. 缓存机制层结论与 TextureArray

> AoS/SoA 机制层见 jobs-dots.md §7；GC 遍历的 Prefetch/Batch 见 scripts-gc.md §8；Texture L1 Miss <15% 阈值见 thresholds.md §10。

- **Texture L1 Cache Miss < 15%（推荐上限）**，超标排查顺序：过滤模式（关各向异性/三线性）→ Mipmap → 压缩格式（ASTC）。
- **小文件合并成大文件**达到 IO 预取效果；引擎文件句柄有 Cache。
- **寻路类非聚簇访问是 Cache Miss 主瓶颈**：NodeStruct 84B→拆 SoA 类改造有效。
- **TextureArray 失效机制与注意点**（2.1）：

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 版 L17/L29 互证）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **价值定位**：TextureArray 的意义在于**一次 draw call 混合多张不同纹理、省状态切换**——同构材质批量绘制时它是正确工具，不是缓存杀手本身。
- **失效机制**：相邻像素跨 Array 层采样时，每次换层都要重新取纹素块——实测地形 ID 图方案（所有地表贴图做成 TextureArray）导致 **Texture L1 Cache Miss 高达 77%**（iPad Air 5，不用即降）。
- **注意点 1**：相邻像素的 Array ID **高度一致**时，Array 的省状态切换优势吃不到、缓存代价全付——更适合单纹理或图集布局。
- **注意点 2**：按材质分区绘制，减少相邻像素跨 ID——让同一屏幕区域内的采样集中在同层。
- **注意点 3**：ID 图方案优先考虑**单纹理布局**（把多张地表图拼进一张大图/图集），用 UV 偏移代替换层采样；确需 Array 时配合 Mipmap 与压缩格式降低单层纹素体积（阈值与排查链见 thresholds.md §10）。

## 3. Cache Miss 工具选型

> 通用方法论：**先确认 Memory Bound 占比高 → 再定位到函数/DrawCall → 最后按数据组织与访问模式改**。工具只回答「哪里 miss」，改法仍在 1、2 两节的机制层。

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 选型速查

| 场景 | 首选 | 备选 |
|------|------|------|
| x86 桌面/Editor CPU miss 归因 | VTune Memory Access | perf record |
| AMD Zen 主机端 | uProf IBS（Zen 2+ 采样级精确到指令流，`_LAT` 直接给单次 miss 真实延迟） | VTune（事件降级可用） |
| Linux 快速判档 | perf stat 先算 miss 率（**misses/references 超 ~5–10% 才值得深挖**），再 record 落到函数与汇编行 | likwid |
| 无 PMU 环境 A/B 对比（CI/虚拟机） | Cachegrind/Callgrind 源码行级归因；**只做布局改动前后的相对差值对比**，不与真机绝对值混用 | — |
| Unity 函数级热点入口 | Unity Profiler CPU 模块（本身不给 cache miss 计数器，回答 where；**why 外接 VTune/uProf**） | Deep Profiler |
| 手游纹理缓存聚合指标 | UWA GPU Counter（Texture L1 Cache Miss %，阈值见 thresholds.md §10） | AGI System Profile |
| 全平台版本回归报警 | PerfDog（看时间线趋势锁定恶化窗口，再回 UWA/Streamline 抓细粒度；**是报警器不是显微镜**） | — |
| Mali/Adreno 深分析到 DrawCall | Streamline（非 root Android 可采；时间线对齐计数器与 CPU/GPU pass）/ AGI（cache behavior 类计数器） | Graphics Analyzer |

### 3.2 C# / .NET 生态

> C# 工具回答「哪个托管函数贵」，硬件计数器归因仍要接 VTune/uProf/perf；Unity 场景下 C# 层用 Profiler+EventPipe，native/引擎层才轮到硬件工具。

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**：.NET 官方 CPU+内存分析，热点函数与 GC/分配模式对齐——「先圈函数再交硬件工具」链条第一环。不给 L1/L2 miss 计数器。
- **EventPipe 家族（dotnet-trace / dotnet-counters / dotnet-gcdump）**：跨平台低开销采集，无硬件 PMC——定位「GC 压力/分配速率异常」这类间接缓存信号。
- **BenchmarkDotNet HardwareCountersDiagnoser**：基准测试内嵌 ETW 硬件计数器，每 benchmark 直接报 L1/L2/L3 miss——**C# 侧最接近「cache miss 归因到函数」的开源路径**（Windows + ETW PMC）。
- **TraceEvent 库**：ETW/EventPipe 采集处理的 C# 库（PerfView 底层），适合自研工具内嵌；不用 BenchmarkDotNet 直接采 PMC 计数器。
- **dotMemory**：托管堆分析——对象图大小、碎片、分配热点，即「缓存友好度的上游」。
- **结论**：C# 侧做 cache miss 分析 = ETW PMC（Windows）或外接 perf/VTune（Linux），无独立开源轮子。移动端 Unity 的 C# 层没有 ETW——用 Unity Profiler + Deep Profiler 圈函数，硬件 miss 计数走真机侧（UWA/Streamline）。

## 4. 球谐函数与 EvaluateSH9 向量化

> 球谐函数的完整参考：机制层结论 + 基函数表 + 代码 + 相邻方案选择表；SIMD 向量化背景见 1 节。

### 4.1 直觉与数学定义

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **是什么**：定义在球面上的函数 L(θ,φ)（某方向来的光有多少）的一组正交基函数加权和——权重即系数；低频平滑光照用前几块就够，cubemap 几千纹素压成 9~27 个数。傅里叶级数的球面版，l = 频率分辨率。
- **正交归一是最值钱的性质**：基函数两两点积为 δ——两个函数的内积等于系数逐元素点积，**投影 = 乘积分、卷积 = 系数乘法**（旋转对称核下），光照运算不用回球面采样。
- **基函数表**：L0 常数 1 个；L1 线性 y/z/x 3 个（**Unity 轴序 [y,z,x]**，Geomerics 约定，与 Wikipedia 不同，移植系数要注意）；L2 二次 xy/yz/3z²−1/xz/x²−y² 5 个。前 L 阶共 **(L+1)²** 个系数；每 L 阶新增 2L+1 个。图形学用实 SH（系数直接存 float）。
- **命名陷阱**：文献里 L1 有时叫 first-order 有时叫 second-order（按 band 数还是 l 值数）——读论文先对表。

### 4.2 应用场景

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH 环境光 / IBL**：cubemap 投影成系数，运行时 EvaluateSH(法线) 直接出漫反射辐照度——省整张环境贴图采样。
- **光照探针**：Unity Light Probes 每探针 27 float（9 系数 × RGB）；APV 同族升级（SH + SkyVisibility，支持动态天光遮蔽、不支持动态光源）。
- **PRT 预计算辐射传输**：把「入射光→出射」传递算子（阴影、互反射）也投影到 SH；运行时 = transfer 与 lighting 系数向量**点积**，动态光照 + 软阴影 + 低频互反射实时化。
- **高频扩展**：反射探针按粗糙度分档；3DGS 的 view-dependent 颜色每 splat 存 SH 系数。
- **三乘积瓶颈**：两个 SH 函数相乘（visibility × radiance）没有便宜的公式，中等高频时 triple product 成为主要开销。
- **预除 PI 技巧**：余弦卷积在 SH 域是逐 band 乘常数；APV 直接在系数上预除 PI，省运行时 ALU。

### 4.3 EvaluateSH9：从分支版到向量化版

<!-- source: …/articles/PRTGI1.md L80–130（参考 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

老版本逐基函数 if 链判断，循环里每次调用走完整条件逻辑：

```hlsl
// 老版本 - 大量分支判断
float SH(in int l, in int m, in float3 s) {
    if (l == 0) return kSHBasis0;
    if (l == 1 && m == -1) return kSHBasis1 * y;
    // ... 9 项逐个 if
}
for (int shIndex = 0; shIndex < 9; shIndex++)
    contribution = SHProject(shIndex, dir) * totalRadiance * ...;
```

向量化版本——一次算全 9 项基函数值，unroll 乘归一化常数，使用处数组连续访问：

```hlsl
void EvaluateSH9(in float3 dir, out float sh[9]) {
    float x = dir.x, y = dir.y, z = dir.z;
    sh[0] = 1.0;                    // L0 常数
    sh[1] = y;  sh[2] = z;  sh[3] = x;          // L1（Unity 轴序）
    sh[4] = x * y;                              // L2
    sh[5] = y * z;
    sh[6] = 3.0 * z * z - 1.0;                  // Y_2^0，= 2z²-x²-y²（½ 并入常数系数）
    sh[7] = x * z;
    sh[8] = x * x - y * y;
    [unroll] for (int i = 0; i < 9; ++i)        // 乘归一化常数
        sh[i] *= kSHBasisCoef[i];
}
// 使用处：一次求值，数组连续访问
float shCoeffs[9];
EvaluateSH9(dir, shCoeffs);
[unroll] for (int i = 0; i < 9; ++i)
    contribution += shCoeffs[i] * totalRadiance * ...;
```

- **计算过程**：基函数值（dir 的多项式）→ unroll 乘 kSHBasisCoef 归一化 → 与 radiance/transfer 系数逐元素乘加求和；全程只有乘法、减法、数组访问——**无分支**。
- **`3z²−1` 等价变形**：Y₂⁰ = (3z²−1)/2 省略 ½（并入常数），且用 z² 与 x²+y²=1−z²−x² 的关系少算一次平方。
- **向量化意义（SIMD/GPU 双友好）**：9 项基函数是同一 dir 的纯算术组合——编译器可自动向量化（float4 打包 xyz+常数），CPU 侧 Burst/ISPC 同理；分支版每项判 l/m 则向量化失效。GPU 上 if 链即使 warp 内一致也占指令槽、拉高寄存器占用（warp/SIMT 机制见 1 节）。基函数只依赖 dir，可算一次存数组复用，点积阶段退化为纯 FMA 流水。

### 4.4 优缺点与适用边界

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **优势**：极小存储（27 float/探针 vs cubemap 几千纹素）；求值便宜（一次 EvaluateSH9 + 点积 ≈ 几十条 FMA）；频域运算（旋转、卷积、加法、插值）都在系数域完成，探针间系数线性插值即得平滑过渡。
- **只适合低频平滑**：环境光、漫反射 GI、软阴影、大尺度互反射没问题；**高频细节（锐利阴影边界、镜面高光、清晰投影纹样）会糊掉或振铃**（Gibbs 现象）。
- **阶数换频率的天花板**：系数 (L+1)² 平方增长、三乘积开销同步涨——实用甜点就在 L2（9 系数）；L36 是离线/特殊场景。
- **PRT 的密度权衡**：PRT 数据多 → 探针密度低于 APV → 高频 Diffuse 被忽略，更适合半室外；室内高频要靠 Surfel/Brick 等补充结构。
- **判定口诀**：**信号变化尺度 ≥ 探针间距就用 SH 够；小于探针间距的高频走贴图/缓存路线**。

| 需求 | 选择 | 理由 |
|------|------|------|
| 静态漫反射 GI | Lightmap / APV | 探针最省，APV 免 UV2 |
| 动态光照 + 低频互反射 | PRT（SH transfer） | 点积实时化，L2 够用 |
| 动态光源方向变化 | SH 环境光重投影 | 系数域旋转/加法便宜 |
| 锐利阴影/高光 | Shadowmap / 反射探针 cubemap | SH 高频天花板不够 |
| View-dependent 外观 | per-splat SH（3DGS）/ BRDF 投影 | 方向函数标准表示 |

> SH 系数存储改 3D 纹理（RGB111110Float）的 CacheMiss 权衡见 PRTGI1.txt L43。