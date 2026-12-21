# Job / Burst / DOTS 与脚本后端手册

> 面向 Unity 执行模型层：什么时候值得把计算搬进 Worker 线程（Job/Burst）、大规模同构计算的 ECS/DOTS 路线决策、以及 IL2CPP/AOT 脚本后端的工程面。

## 1. 什么时候用 Job/Burst：决策前置

- **先改数据组织，再上 Burst。** 实测阶梯（200 方块 × 400 次查找）：原始 `World.Active.GetLookup` 2.89ms → 减半查找 1.31ms → 把查找移出循环预组织数据结构 0.718ms → 加 Burst **0.045ms**。Burst 在算法已优化的代码上仍有数量级收益，但数据组织的改造是前置项——顺序反了收益会被吃掉。
- **DOTS 不是银弹。** 业务逻辑仍宜留在 Mono/IL2CPP 常规 C#；DOTS 只用于**大规模同构计算**场景（海量实体、群体模拟、大批量矩阵运算）。判断口径：同屏同类单位上千、或每帧逐对象循环成为热点，才值得评估。
- **Job 化的既有范例**：蒙皮骨骼矩阵计算移入 Worker 线程 + 提前调度分发，主线程耗时可压至原版个位数百分比（anim.md §2.1）；布料求解 Job 化后与插件路线相比有数倍差距（physics.md §2.1）。这些是「不上 DOTS、只用 Job」的中间档。

## 2. Jobs 执行模型：机制与判读坑

- **Jobs 是调度框架，不是编程框架。** 把逻辑封装成 Job 由引擎调度到 Worker 线程；跨线程数据必须走 NativeContainer（`IJobParallelFor` 等），容器外的普通托管类型访问全是 copy（封送开销），不是共享内存。
- **Profiler 要看 Timeline 线程视图。** DOTS/Job 负载在 Worker 线程，**主线程帧率高不代表没瓶颈**；用 Timeline 视图看各 Job 排布与核间负载。断点调试与 `BeginSample` 需加 `[WithoutBurst]` 才生效。
- **RenderThread 高 ≠ 渲染压力**：可能在等 MeshSkinning/Cloth 等 Job（rendering.md §1.2）；多线程渲染包下主线程只见 RenderLoopJob，真实提交耗时被藏——提测用非多线程包。
- **EntityCommandBuffer 有一帧延迟。** ECB 命令不立即执行，由 ECBSystem 下一帧回放。典型坑：Job 内 `ECB.CreateEntity` 生成的实体下一帧才存在，依赖它的跟随逻辑慢一帧。凡「本帧生成的实体本帧就要读」的需求都要显式检查 ECB 时序；推荐先建 Tag 实体占位、ECB 只做迁移。
- **量级参考**：中端 PC 上 12.8 万实体正常运行约 85fps，一万把飞剑出阵仍 ~60fps——ECB+Jobs 支撑大规模实体可行；但案例中的坑多来自「GameObject 习惯带进 ECS」。

## 3. DOTS/ECS 路线：数据组织与架构要点

- **缓存命中决定遍历效率**：二维数组按行遍历（连续内存）与按列遍历（跳跃访问）效率差可达几十倍；ECS 收益的本质是把随机访问重组为线性访问。组件组织为同构连续数组（Chunk），System 内按数组遍历而非按对象遍历。
- **struct 模拟多态**：ECS 组件不能有继承；把各子类字段布局对齐到同一结构（公共头部 + 各态字段），按 state 字段解释内存，实现「多态状态机」且保持值类型零 GC。
- **System 间传数据用消息实体 / DynamicBuffer**：不在一个 System 里直接依赖另一 System 的中间结果；输入输出写成 DynamicBuffer 挂到消息实体上，靠 System 依赖顺序保证时序，天然支持 Job 化。
- **逻辑与表现分离的收益**：同一套逻辑可跑客户端/服务器（无渲染、无 GameObject）；确定性重放支持录像回放与断线重连；多端一致性可验证；逻辑可单测。逻辑帧按固定步长推进，表现掉帧时追帧补齐——追帧循环必须有上限保护。
- **System 内预缓存 Entity 引用**：每次全量拉取实体列表是反模式（案例中 500 实体全量取用有 ~10ms 初始化开销）；缓存引用、增量刷新。
- **服务器成本红线按「场」度量**：同一逻辑跑 8 核服务器，单场 50ms → 单机 13 场；压到 20ms/场 → 机器数减半的成本模型。高压线按每场逻辑耗时算，不按进程帧率。
- **一致性验证**：多端帧同步类系统，同输入跑 1 万次、不一致场次超万五必须解决（行业口径）。

### 3.1 通用优化技巧：数据访问的缓存友好性

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> 3 首条「缓存命中决定遍历效率」的机制层展开——原则不限于 ECS，任何数据密集遍历都适用。

- **只收集关心的数据，整块进高速缓存**：System 执行时只收集它关心的 Component，CPU 运行时把这一整块连续内存装入高速缓存——减少 Cache Miss 次数、提高命中率。反面是「对象习惯」：操作一个字段就把整个对象图拖进缓存。ECS 与 SIMD 数据密集架构相性极好，可进一步叠加收益。
- **警惕高层 API 的间接拉取**：`transform.position` 这类属性访问会把 GameObject 所有相关数据都加入缓存，浪费宝贵缓存空间；ECS 下只有 Position 字段进内存。通用规则：**访问路径越「高层」，顺带拖进缓存的无关数据越多**——热点循环优先拿裸数据（组件字段/数组元素），不走对象属性链。
- **存储层级决定命中价值**：内存→L3→L2→L1 每级访问周期按数量级下降（缓存越小离 CPU 越近、越快、容量也越小）；CPU 逐级预测查找，Miss 就要亲自去内存找。访问局部性（时间+空间）决定数据落在哪一级——这是「行遍历 vs 列遍历差几十倍」的底层原因。
- **按 ID/连续顺序访问**：面向数据让内存排列天然紧密，适合现代 CPU 缓存机制；ECS 用 ID 引用实体而非指针，多 Job 并行访问同一实体既免 Data-Race 又保持访问流连续、避免缓存颠簸。硬遍历（不做优化直接循环）本身就符合缓存设计天然快；反过来四叉树等空间结构会打乱缓存顺序——算法复杂度降了，CPU 执行未必快多少（光追管线两次重要排序都是为了排列数据）。

## 4. Burst 与编译管线

- **Burst 基于 LLVM**，官方口径「最好的时候比 C++ 快 30%」（激进优化 + 寄存器分配）。
- **Burst 编译的是 IL2CPP 管线产物**——IL2CPP 基线（计算平均 1.5–2× vs Mono）是先决条件；Mono 项目上 Burst 收益打折。
- **IL2CPP 的内存红利**：与 Mono 不同，IL2CPP 下 GC 空闲内存可归还 OS——「堆只升不降」的红线在 IL2CPP 下可放宽一档（scripts-gc.md §2 后端对照互证）。
- **Mono 退役背景四因**：版权 / 性能 / 维护成本 / 64 位支持；官方方向是 IL2CPP + Burst。这是「后端选型」而非「立刻迁移」的依据。

## 5. IL2CPP / AOT 工程面

### 5.1 后端决策链

- **决策顺序**：64 位商店政策 → Android 强制 IL2CPP；iOS 只能 AOT。无 C# DLL 热更需求则立项期 Mono 出包、正式版 IL2CPP。
- **有 C# 热更需求**：IL2CPP 下走 HybridCLR（运行时级）或 ILRuntime（解释执行，性能差一大截）；第三方 VM 元数据与 IL2CPP 不通时靠补充元数据机制支持 AOT 泛型。
- **体积对照口径**：Android `libil2cpp.so` 40MB vs `libmono.so` 3MB——**直接比大小无意义**：前者含全部逻辑编译成的 C++，后者只是虚拟机；IL2CPP 包体增大主因 = C#→C++ 代码量剧增，新版本持续改善。
- **IL2CPP PSS 高于 Mono 的构成**：64 位 + 泛型展开体现在 Code / Native Heap / Private Other（memory.md §① 口径互证）；iOS 侧托管大数组在 VM_ALLOCATE 区，Instruments 需切 All VM Regions。

### 5.2 Strip 与构建坑

- **Strip Engine Code 权衡**：勾选后连 Engine Code 一起 Strip；官方口径「开了减代码量，出问题就关」。**有反射 / 热更的项目慎开**。
- **IL2CPP 体积缩减清单**（内存/包体双收益）：1MB C# ≈ 3MB IL2CPP 二进制；去除用不到的 Built-in Packages；减少 Lua Wrap 生成；link.xml preserve 到类级别；Managed Stripping Level=Medium（High 更狠但有风险）；iOS 只留 ARM64；符号剔除留 symbol.zip。建议项目中期开始，勿临近上线做。
- **Xcode 增量编译坑**：IL2CPP 生成代码后 C# 没变但 `Preprocessor.h` 等文件修改时间变化会触发全量编译——用内容差异同步（svn/对比工具）绕过。
- **测评工具后端失明**：部分商业报告在 IL2CPP 模式下资源管理、GPU 性能、堆内存检测不可用——**关注这三项的测试务必用 Mono 模式出包**，否则是数据盲区（通用原则：换后端先确认监控链路还活着）。

## 6. 常见误区清单

1. **主线程帧率高 = 没瓶颈** ✗ —— Job 负载在 Worker 线程；看 Timeline 视图的核间负载。
2. **上了 DOTS 就快** ✗ —— 先改数据组织再上 Burst；业务逻辑留在常规 C#，DOTS 只吃大规模同构计算。
3. **Job 里随便访问托管对象** ✗ —— 容器外全是 copy 封送；跨线程数据走 NativeContainer。
4. **ECB.CreateEntity 本帧就能读** ✗ —— 下一帧才回放；时序敏感逻辑先占位实体。
5. **libil2cpp.so 比 libmono.so 大 = IL2CPP 更臃肿** ✗ —— 前者含全部逻辑代码，后者只是 VM；口径不同。
6. **IL2CPP 下堆也只升不降** ✗ —— IL2CPP 可归还 OS（Mono 2.x 才是只升不降）；红线分后端读。
7. **Burst 在 Mono 项目上同样生效** ✗ —— Burst 编译 IL2CPP 管线产物，IL2CPP 基线先决。
8. **Strip Engine Code 无脑开** ✗ —— 反射/热更项目慎开；出问题第一反应是关它复测。

## 7. AoS/SoA 与缓存机制层（增补）

> 来源：语料合并清单 A5/B9/B14/B15（2026-12 追加）。原语料文件已随 case-library 移除，仅存条目结论；缓存机制层的工具选型与纹理缓存结论见 cache-miss-and-simd.md §2、§3。

### 7.1 AoS/SoA 边界条件（A5）

<!-- source: data/forum/topics/890905-if-soa-is-faster-than-aos...md L100–114 (DreamingImLatios)；751653-...fibonacci-man.md L36–40 -->

- **prefetch 流耗尽**：硬件预取器跟踪的访问流有限，组件数 >8 时交错/多流访问会让预取流失效——需要 XXXXYYYY_ZZZZ 式分块交错布局，让每条流保持连续。
- **随机访问放大**：纯 AoS→多 SoA 数组后，同一索引的随机访问产生 cache miss ×数组个数；顺序遍历才吃得到 SoA 红利。
- **反例**：动画混合等小结构高频读写场景，AoS type punning（整体 reinterpret）反而赢——SoA 不是无条件更快。
- **Burst 的定位**：让 SoA + SIMD 好写（向量化由编译器完成），而不是替代数据组织决策。

### 7.2 ECS 缓存友好机制层（B9）

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> 机制层展开已并入 3.1「通用优化技巧：数据访问的缓存友好性」（同源语料）；此处仅留 B9 条目指针与增量结论。

- **ID 访问免 Data-Race**：Entity 用 ID 引用而非指针，多 Job 并行访问同一实体不需要锁——这是 ECS 相对 OO 指针遍历的独有优势（3.1 未展开的一条）。

### 7.3 DOTS 顺序排列与遍历方式（B14/B15）

<!-- source: …/articles/EDU_LogicalTree.txt L32；UWA_LCTree.md L40；data/forum/topics/759761...md L72 -->

- **顺序排列增命中率**：逻辑树/DOTS 数据按访问顺序排列，提升缓存命中（与 1 数据组织先行、cache-miss-and-simd.md §1「遍历顺序 > 数据结构」互证；该节同时收有 DOTS 收益公式）。
- **DoD 收益量化边界**：单对象场景 OO 只慢一点，海量同构对象才拉开数量级差距——小规模先别急着全面 DoD 化。
