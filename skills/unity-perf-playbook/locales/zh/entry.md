---
name: unity-perf-playbook
description: 通用 Unity 性能优化手册——不依赖任何特定商业诊断工具，收录瓶颈判读决策树、渲染/UI/内存/加载/GC脚本/动画物理/Job与DOTS/SIMD与缓存各领域机制与优化模式、阈值参考表和真机采集判读协议。用于 Unity 卡顿掉帧诊断、帧尖刺、GC 与内存泄漏、UI 重建、加载优化、Shader 首次卡顿、发热降频、设备档位基准、Cache Miss 与 SIMD 向量化优化、性能代码审查与优化验收；用户说「很卡」「掉帧」「内存上涨」「加载慢」「缓存不命中」「帮忙看性能」时触发。不用于 UE 等其他引擎、纯美术 Shader 实现或非性能功能开发。
---

# Unity 性能优化通用手册

> **Locale：简体中文** · translated from `unity-perf-playbook` **v1.0.0**，content verified in sync with **v1.1.0** EN source。
> 本文件为语言入口，由根 `SKILL.md` 的 Language Routing 节路由进入；内容与 `references/` 同目录镜像，节号、文件名、表格行数与 EN 源一致，仅正文语言不同。

## Overview

**通用**性能优化方法论：只含机制、模式、判读规则与参考阈值，不含具体项目案例，不绑定任何特定商业性能工具。所有数字都是**参考值**——必须按当前项目的目标设备档位、画质与 Unity 版本复核后使用（见「阈值纪律」）。

## 核心原则

- **先复现，再定位，最后修改。** 不从 Draw Call、GC.Alloc、Update 数量或单个 Profiler marker 直接推导根因。
- **分开记录观察、假设和已验证结论。** 没有测量不得声称收益、内存节省或帧率提升；无法运行项目时只写「未做实测验证」。
- **默认只读。** 用户允许修改后再改代码；最小补丁，不顺手重构玩法或资源架构。
- **一次验证一个主要变量。** 固定设备、场景、画质、构建类型、采集方式和温度状态。
- **使用 ms 和字节。** 报告样本数、avg、p95/p99、峰值与超预算帧比例；FPS 仅用于换算目标预算。
- **CPU 等待 marker 不能单独证明 GPU 瓶颈。** WaitForTargetFPS/Present/VSync 是等待不是工作；GPU 结论需要 GPU 计时或厂商抓帧证据。
- **不把参考阈值当事实。** 阈值表是经验参考值，立项基线必须由项目自测确定。
- **保留原始证据。** 给出实际读取过的文件路径、行号、trace/截图名称、CSV 路径与复现步骤；不得引用只看摘要的材料。
- **按版本核实。** Unity、SRP、Adaptive Performance、平台与图形 API 行为随版本变化；优先查项目所装版本文档与包源码，历史文章只提供排查线索。

## Iron Laws

以下为硬限制，不被「用户觉得够快了」「看起来很明显」「文章里也这么说」推翻。**违反任一条即为流程失败**，必须在报告中显式承认，不得静默绕过。

1. **异步 API 不等于无主线程成本。** 加载路径要拆下载、磁盘、解压、反序列化、`Awake`/`OnEnable` 与首帧渲染分别计量。
2. **手动 `GC.Collect`、`UnloadUnusedAssets`、批量改导入设置或全局换渲染管线不得作为默认补丁。** 需单独论证并实测副作用。
3. **池化不得用内存泄漏换 GC。** 必须定义容量上限、获取/归还重置、事件注销、资源引用与场景切换策略。
4. **帧时间改善但玩法错误仍为失败。** 验证要同时覆盖功能、画质、内存与加载回归；样本不足或场景不一致标「不可比较」，不标「通过」。
5. **报告缺项要显式写出。** 缺少基线、样本或真机数据时写「未知/未验证」并给出补齐步骤，不用模糊措辞掩盖。

## 任务契约

记录以下信息；只有缺失项会改变下一步时才追问，否则说明假设并继续只读分析。

- 症状与期望：持续低帧、尖刺、加载、内存、发热或功耗；目标帧率/内存预算。
- 环境：Unity 与包版本、渲染管线、平台、设备、Development/Release、Editor/真机。
- 复现：场景、操作路径、时间点、是否必现、冷启动或热启动。
- 权限：只读分析、允许补丁、允许添加采样代码、允许跑 CI。
- 验收：用户可感知问题、性能预算、功能与画质约束。

## 瓶颈判读决策树

```
用户报告「卡/慢/烫」
│
├─ 0. 先问清三件事：什么设备档位？什么场景/操作触发？持续卡还是尖刺？
│     无法复现 → 先固定一个最小复现用例，不谈优化。
│
├─ 1. 采集基线（同场景正常帧 vs 异常帧）
│     帧间隔 avg/p95/p99/峰值 + 超预算帧比例；固定设备/画质/构建类型/温度状态。
│
├─ 2. 主线程（CPU）高？
│     ├─ 是 → 按 self time 下钻：脚本 Update/事件？UI 重建？加载/IO？物理？
│     │        → 分域路由到 rendering(CPU) / ui / memory / loading / anim / physics / scripts-gc / jobs-dots
│     └─ 等待类 marker 高（WaitForTargetFPS/Present/Gfx.WaitForPresent）
│           → 是等待不是工作；转 3 判断 GPU 侧，或检查目标帧率/VSync 设置。
│
├─ 3. GPU 高？（需 GPU 计时或厂商抓帧证据，不能只看 CPU 等待推断）
│     ├─ 片元/带宽型（Overdraw、透明层数、后处理、高分辨率 RT）→ rendering.md GPU 段
│     ├─ 顶点型（顶点数、蒙皮、阴影投射、重复 pass）→ rendering.md / anim.md / physics.md
│     └─ Clocks×目标帧率 超设备预算 → 按 cycles 预算分档处置（thresholds.md §2）
│
├─ 4. 内存/加载型（OOM、峰值、加载慢、首次卡顿）
│     → memory.md / loading.md；GC 尖刺/泄漏 → scripts-gc.md
│
├─ 5. 发热/掉频型（久玩变卡）
│      → profiling.md 发热段：区分持续高负载 vs 热降频；动态画质降级要有顺序与滞后。
│
└─ 6. 采集后判读（测量结果 → 下一步，不依赖用户主诉）
      ├─ p99 超预算但 avg 正常 → 尖刺型：scripts-gc.md GC 段 + loading.md 预热段
      ├─ 帧间隔均匀偏高 → 持续负载型：回到 2/3 按 CPU/GPU 侧下钻
      ├─ GPU Clocks×目标帧率 超设备预算 → thresholds.md §2 cycles 分档处置
      └─ 超预算帧比例高但 avg/p95 正常 → 偶发事件型：对齐时间轴查加载/GC/Shader 编译等一次性开销
```

判读细则、平台口径差异与测量陷阱清单见 [profiling.md](references/profiling.md)。数据异常时先排除 Editor、Deep Profile、温度、构建类型和口径差异这些环境因素，再判瓶颈。落在上述分支之外的真实采样数据记为**框架外数据**：单独记录，不用于当步路由决策，但保留在交付结论中并注明。

## 交付结论

优化完成后按以下顺序交付：

1. 一句话根因状态：已确认 / 高概率假设 / 仅有候选。
2. 最强证据与影响范围。
3. 实际修改及行为风险。
4. 同条件前后数据；没有数据就明确写未验证。
5. 下一项最小动作，而非泛泛的「继续优化」。

## 分域路由

| 症状/任务 | 先读 | 再读 |
|---|---|---|
| 主线程 CPU 高、Update/脚本热点 | [rendering.md](references/rendering.md) CPU 段 | [scripts-gc.md](references/scripts-gc.md) |
| GPU 高、填充率/带宽、Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) 平台口径 |
| UI 卡顿、重建、图集、滚动列表 | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) 合批段 |
| 内存上涨、泄漏、纹理、加载峰值 | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) GC 段 |
| 加载慢、AB 拆包、首帧、预热 | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| GC Alloc 高、Mono 堆、Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| 大规模同构计算、Job/Burst、IL2CPP 后端 | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| 动画开销、蒙皮、大量角色 | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) 合批与实例化段 |
| 物理耗时、布料、载具、联机同步 | [physics.md](references/physics.md) | — |
| 发热、降频、动态画质 | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| 定阈值、做基准、验收对照 | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| 缓存友好性选型：AoS/SoA、遍历顺序、prefetch、SIMD 分支发散与向量化 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) 1 节 | [jobs-dots.md](references/jobs-dots.md) 3.1、7 节 |
| 纹理缓存 miss 高、TextureArray 选型与失效判读、Cache Miss 工具选型 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) 2、3 节 | [thresholds.md](references/thresholds.md) 10 节 L1 Miss 阈值 |
| 球谐函数：PRT/光照探针/SH 光照原理与 EvaluateSH9 向量化 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) 4 节 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) 1 节 SIMD 层 |

## 阈值纪律

1. [thresholds.md](references/thresholds.md) 中全部数字是**经验参考值**，不是项目事实，也不是引擎保证。
2. 引用任何阈值前必须按当前项目的**目标设备档位、画质、Unity 版本**复核；不同档位（低端/中端/旗舰）适用不同行。
3. 阈值用于**产生假设和划定检查顺序**，不作为结论；结论必须有自己的测量数据。
4. 验收标准由项目自测基线确定：优化前后同条件对照 avg/p95/p99/峰值 + 功能与画质回归，不只看平均值。

## 资源索引

> 相对路径以本目录（`locales/zh/`）为基准。

- `references/thresholds.md` — 跨领域阈值红线参考表（渲染 CPU/GPU、UI、内存/加载、GC/Mono/Lua、动画、物理），含报告判读红线与 CI 准出口径、口径去重说明、L1 Miss 增补，每条含复核要点
- `references/profiling.md` — 真机采集协议、平台口径差异、测量陷阱清单、瓶颈判读流程、发热降频与动态画质、验收与 CI 门禁
- `references/rendering.md` — 渲染 CPU/GPU：四段拆解、剔除体系与 Impostor、合批与实例化取舍、SRP、Overdraw/透明/后处理、GPU 架构与带宽、阴影光照
- `references/ui.md` — UGUI/FairyGUI/NGUI：重建机制、Canvas 划分、图集、ScrollRect、Mask、文本
- `references/memory.md` — 内存指标口径、纹理内存与压缩格式、音频内存取舍、资源生命周期与引用计数、对象池、资源审计
- `references/loading.md` — AssetBundle 拆包与依赖、配置表策略、加载链拆解与异步、大世界网格流式
- `references/scripts-gc.md` — GC/Mono/Lua：分配热点、泄漏模式、跨界开销、ffi/JIT、GC 遍历的 Prefetch 与 Batch 化
- `references/jobs-dots.md` — Job/Burst/DOTS 执行模型与决策前置、数据组织缓存友好性、AoS/SoA 边界条件、IL2CPP/AOT 工程面
- `references/anim.md` — 动画开销构成、蒙皮补丁级优化与三条架构路线（纹理蒙皮/Instancing/DOTS）、Animator 状态机、粒子
- `references/physics.md` — 物理开销因子、追帧放大、布料/破坏/载具、物理×网络同步
- `references/cache-miss-and-simd.md` — SIMD 优化模式（遍历顺序、warp/SIMT 分支发散、numThreads 取整、float4 对齐、DOTS 公式）、缓存机制层结论与 TextureArray 失效模式、Cache Miss 工具选型表（VTune/uProf/perf/Valgrind/UWA/PerfDog/Streamline/C# 生态）+ §4 球谐函数与 EvaluateSH9 向量化