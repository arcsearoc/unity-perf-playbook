# 动画优化手册

> 通用手册。所有数字均为经验参考值，落地前必须在目标机型上复核。
> 本文只讲机制、决策规则与优化模式；具体排查动作按项目工具链执行。

## 1. 动画开销构成

### 1.1 成本类型拆分（先看钱花在哪一段）

动画每帧的 CPU/GPU 开销至少拆成六段，Profiler 里分别对应不同条目，排查前先对号：

| 段 | 内容 | 成本特征 |
|---|---|---|
| 采样/求值 | 按时间采样 Clip 曲线、状态机求值、层混合 | 与 Clip 数、骨骼数、层数、Animator 数正相关；Mecanim 可多线程 |
| 重绑定 | Animator.Initialize / RebuildInternalState：Clip 加载 + 内部组织结构创建 | Instantiate / SetActive 时的一次性尖峰，频繁实例化会放大成持续开销 |
| 蒙皮 | SkinnedMeshRenderer 按骨骼矩阵变换顶点 | 成本 ≈ 蒙皮网格面片数 × 骨骼数，是「大量角色」场景的 CPU 大头 |
| 约束 | 父子约束、Aim/Constraint 解算 | 每个约束一次矩阵解算，链多时线性放大 |
| IK | 脚部/手部 IK 解算 | 角色数 × IK 链数；离屏角色若未裁剪则全额付费 |
| Culling | Animator 可见性裁剪（Cull Update Transforms / Cull Completely） | 裁剪策略决定离屏角色是否继续求值/蒙皮 |

两套动画系统在 Profiler 中分开列：`Animator.Update`（Mecanim）与 `Animation.Update`（Legacy）是不同模块，先确认项目用的是哪套再归因。

### 1.2 看什么数、什么算超标

- **动画模块四个核心读数**（真机 Profiler / 性能报告通用口径）：动画片段数量峰值、Animator.Update CPU 均值、Animation.Update CPU 均值、蒙皮网格更新（MeshSkinning.Update）CPU 均值。
- **阈值口径看主体范围而非均值**：取 5%~95% 主体范围数值；经验参考值为各读数 CPU 主体范围均 < 3ms。均值正常不代表没问题，长尾会被均值抹平。
- **蒙皮开销职责**：MeshSkinning.Update 受面片数×骨骼数驱动；骨骼数主要影响 ProcessAnimationsJob，Optimize Game Object（OGO）影响的是脏对象/写回环节——两者无必然相关性，必须以真机实测为准，不能靠骨骼数推断全部动画耗时。
- 「蒙皮网格数量过高」类警告主要影响 MeshSkinning.Update 与 Animator.Update；若动画页 CPU 占比不高则不必紧张。

### 1.3 AnimationClip 的内存口径（别拿错尺子）

| 读数 | 含义 | 结论 |
|---|---|---|
| FileSize | 硬盘文件占用 | 与运行时无关 |
| MemorySize（Profiler） | 运行时内存读数 | Editor 下含序列化 + 原文件双份，**不可信**；真机下约等于 BlobSize |
| BlobSize（Inspector Size） | 反序列化二进制大小 | **真机内存的可信参考** |

规则：做动画内存结论前必须连真机复测；Editor 下想知道真机占用看 Inspector 显示的容量。

**内存压缩机理**：动画压缩的本质是把过于接近零的数值归零、使曲线变成 constant 曲线，而非简单减位数。因此：
- Generic 动画压缩收益明显；Humanoid 动画信息已转到 Muscle 空间（本身已精简、很少近零值），降精度收益小，要再降应调大压缩 Error。
- 经验参考值：对 FBX 导入动画做关键帧精简 + 精度压缩，内存可省约 80%~90%；在引擎最优压缩基础上再做导入后处理（剔 scale 曲线、浮点精度截断）还可再省约 40%。自建 AnimationClip 内存本来就小，免做。
- Rotation 压缩误差单位是度；Position/Scale 压缩误差是偏差百分比，标称 1~100 但实际可更高且有效。调节准则：体积尽量小、视觉偏差对比可接受。

### 1.4 加载与打包机制

- Unity 资源加载 = 反序列化；FBX 的 AnimationClip 序列化文件已含曲线数据，可直接加载；**独立 .anim 文件不存曲线数据、指向源文件**，加载时走源文件解析 + 格式转换。
- 后果（经验参考值）：文本序列化下独立 .anim 加载耗时可达 FBX 内嵌的 50 倍以上（编辑保存过则更甚），二进制下约 2~3 倍。主要伤 Editor 下运行；打包后影响有限。
- 销毁 AnimatorController 不会释放其引用的 Clip，需靠引用计数归零 + UnloadUnusedAssets。
- 动画事件时序：事件在求值之后激活——事件回调里 Instantiate 的 Animator 要到下一帧才求值；需要同帧生效可对新 Animator 调 `Animator.Update(0)`。

## 2. 蒙皮与大量同构角色：三条路线

出发点同一个公式：蒙皮成本 ≈ 蒙皮网格面片数 × 骨骼数，再叠加每帧 Transform 层级连乘与写回。优化分两层：**补丁级（CPU 蒙皮优化，先做）** 与 **架构级（把蒙皮与动画求值搬离常规管线）**。三条架构路线都是大改而非最小补丁——**必须先原型测量再决策**，不要直接全量铺开。

### 2.1 CPU 蒙皮优化（补丁级）

| 手段 | 机制 | 参考量级 |
|---|---|---|
| Transform 更新优化 | 全局 Transform 读写（局部矩阵递归连乘、无缓存路径）可占动态骨骼/蒙皮帧 CPU 约 30%；缓存局部矩阵、减少连乘、合并写回 | 约 30% 占比即优化靶子 |
| SIMD 矩阵批处理 | 骨骼矩阵 × BindPose 的矩阵乘用 SIMD 指令批量计算，替代逐元素乘法 | 可省 40%~50%（真机实测参考） |
| Job 化 + 提前调度 | 把主线程 LateUpdate 逐骨骼循环移入 Worker 线程；调度脚本用执行顺序尽量提前分发 Job，最大化利用工作线程 | 主线程耗时可压至原版个位数百分比 |
| 烘焙与压缩 | 静态部位从动态链剔出；减骨骼数；降每顶点影响骨骼数（低端 2 根够用） | 随面片数 × 骨骼数线性降 |

- 顶点动画替代：旗子/草/波动的极简效果可用 BakeMesh 把动画烘成序列帧网格（内存换计算）；烘焙耗时长要放在加载期做，百量级 × 数百面的小单位在低端机可流畅。

### 2.2 GPU 动画三条路线（架构级）

| 维度 | 路线 A：纹理蒙皮 | 路线 B：Instancing + ComputeBuffer | 路线 C：DOTS/ECS 变形 |
|---|---|---|---|
| 骨骼矩阵载体 | 全帧骨骼矩阵写入纹理（3×4 打包省带宽） | 纹理（骨骼行 / 关键帧列） | ByteAddressBuffer，Shader 自行解析 |
| 递交方式 | Shader 采样纹理蒙皮 | DrawMeshInstancedIndirect 实例化递交 | 混合实例化递交 |
| 顶点数据 | 常规蒙皮网格 | boneIDs + 权重烘入 UV2/UV3，每顶点仅 2 骨；ComputeBuffer 每实例数据仅每顶点几十字节量级 | 每顶点最多 4 骨 |
| 图形门槛 | GLES 2.0 兼容 | GLES 3.x Instancing | **SM5 硬门槛** |
| 合批与规模 | 绕过 uniform array 骨骼数上限；中低端安卓 2600 面/24 骨 × 300 角色显著优于 Mecanim（真机实测） | 实例化递交，demo 达千级至上万角色 | 200+ 角色仅 1 个 Batch |
| 代价 | GPU 带宽/填充增加；动画事件与融合需自研 | 自研管线 | 动画系统全自建（Clip 格式、分层、混合全自研） |

各路线要点：
- **路线 A**：所有帧骨骼矩阵写入纹理后，不同角色采样不同帧区间，天然解决多角色动画不同步；矩阵末行恒为 (0,0,0,1)，3×4 传递省带宽。坑：从 Clip 提取旋转量要确认欧拉角还是四元数，用于旋转的四元数模必须为 1。
- **路线 B**：每顶点骨骼索引与权重烘进 UV 通道，实例数据压到每顶点几十字节量级，Indirect 一次 Draw 千级角色。
- **路线 C**：CPU 端以 Burst 并行 Job 计算 SkinMatrix =（根骨骼世界矩阵的逆 × 骨骼 LocalToWorld）× BindPose 后传 GPU；分层惯例「只播最高层」，Cross Fade 用新旧双曲线线性插值，Additive 未实现；DOTS 版 Animator 尚无通用组件，须自建整套系统。

### 2.3 合批与换装（相邻问题）

- 蒙皮合批前提 = **共用骨骼 + 相同材质**；SkinnedMesh 不支持静态/动态合批，唯一出路是重建网格。
- 换装：按骨骼名匹配后 CombineMeshes 重建 SkinnedMeshRenderer——合批收益与网格重建成本要一起算。
- 直接覆盖 sharedMesh 即可生效（SkinnedMeshRenderer 没有「刷新」函数），但会触发 renderer 内部重建，大量高频使用时需具体分析。

## 3. Animator 状态机与混合

### 3.1 跳帧求值与骨骼插值

- 动画求值成本 = 采样 + 层级连乘，本质与渲染帧数无关。引擎级优化模式（外部引擎动画模块的成熟做法）：求值端按固定低频运行（如 30Hz），渲染端对骨骼变换做 **LerpBoneTransforms 跳帧插值**，状态机四态组合与求值频率解耦——求值 CPU 不再随渲染帧数等比增长。
- 可迁移结论：Unity 端高帧率设备（60/120fps）的动画侧增益主要在蒙皮/Transform，求值端可降频摊薄；自建动画框架时应把求值频率与递交频率拆开设计。

### 3.2 状态机简化 = 省内存 + 动态加载

- 一个大 Controller 承载全部 Clip：内存常驻、初始化（Initialize/RebuildInternalState）慢。拆分模式：状态机只留核心少量 Clip，外围动作 Clip 按需动态加载/替换——**状态机简化本身就是内存与初始化优化**。
- **运行时替换终局**：逐项 `override[name]=clip` 的耗时随 Controller 内 Clip 数增长（70+ Clip 量级真机可达 50ms 级）；`ApplyOverrides` 非银弹，耗时仍高且产生堆分配。终局方案 = **预做好 N 套成品 AnimatorOverrideController，运行时整体替换 runtimeAnimatorController 引用**，规避逐项 override + ApplyOverrides 双重开销。
- 时机规则：动态 AddClip / 替换放在切场景时做，战斗中不频繁调用。
- NPC 场景内存：Humanoid 重定向让多角色共用一套 Clip（公共站姿/挥手等），需维护的动画量从「角色数 × 动作数」降为动作数。

### 3.3 混合与状态机行为坑

- **BlendTree 权重** = Clip 时间归一化后的加权平均；混合**变长 Clip** 时输出时长随参数漂移——依赖动画事件或读取 Duration 的逻辑要警觉。
- **UI 开闭动画**：空状态 Do nothing + OnStateExit 关组件；坑 = 重入时仍走空状态，且 **Write Defaults 默认勾选 → 动画属性不恢复**；首帧闪烁 → Prefab 应保存为打开完毕态。
- **离屏更新检查**：Cull Update Transforms / Cull Completely 决定离屏角色是否继续求值/蒙皮；**Cull Completely 会让 RootMotion 角色出屏后停死**——任何裁剪策略都要验证「离屏→回视野」的行为，updateWhenOffscreen 还影响 SMR Bounds 每帧更新。
- 工具侧：UnityEditor.Animations API 批量改 Transition 时，子状态机与 BlendTree 需递归遍历。

## 4. 粒子

### 4.1 成本分口径

| 段 | 内容 | 成本特征 |
|---|---|---|
| 发射 | rate × 生命周期、startCount、Burst | 粒子数量的源头；Burst 的单帧峰值要单独看 |
| 模拟 | 逐粒子更新 + 各模块（颜色/大小/UV/碰撞响应） | CPU 侧，随同屏粒子数线性；模块数量叠加 |
| 碰撞 | 世界碰撞 / 粒子间碰撞 | 贵，按需开启，别默认全开 |
| 过屏覆盖 | Alpha 透明大粒子互相叠加 | GPU 填充大头，常比模拟更痛 |
| 渲染 | 粒子数 × 材质/贴图 | 每材质、每 Mesh 粒子都是 Batch 候选 |

### 4.2 决策规则

- **离屏暂停**：镜头外粒子应暂停/停止省 CPU；但**回视野瞬间有尖刺**——模拟恢复、追帧、Batch 重建集中在一两帧。验证暂停策略必须录「离屏时长 → 回帧」的帧率曲线，不能只看稳态。
- **同屏粒子数参考上限**：经验参考值为同屏活跃粒子总量 ≤400、粒子系统数量峰值 ≤600（低端）/ ≤1000（中高端）、单发射器 ≤50（与 thresholds.md §2/4 粒子行同口径）；超过则拆分发射、分批淡入淡出。真机看 5%~95% 主体范围而非瞬时峰值。
- **与 Overdraw 联动**：缩小粒径、软化边缘、加淡出曲线降低过屏覆盖，收益常大于减粒子数。先分清粒子页高在 CPU（模拟）还是 GPU（填充/合批），两个口径别混。
- **回调里的 GC**：ParticleSystem 回调/事件 API 默认返回数组会产生堆分配，用 NonAlloc 重载。
- **池化的父子拆分**：父节点挂组件、子节点挂 ParticleSystem；Activate/Deactivate 只操作子节点，父节点用组件 Enable/Disable——用 Scale=0 隐藏会让粒子继续跑、白耗 CPU。

## 5. 常见坑清单

1. Editor 下拿 Profiler 的 AnimationClip MemorySize 当真机值（序列化双份，不可信）——真机结论看 Inspector 显示的容量。
2. 独立 .anim 文件加载远慢于 FBX 内嵌（走源文件解析 + 格式转换），主要伤 Editor 下运行。
3. 销毁 AnimatorController 不释放其引用的 Clip，需引用计数归零 + UnloadUnusedAssets。
4. 动画事件在求值之后激活：事件回调里 Instantiate 的 Animator 下一帧才求值，需同帧生效调 `Animator.Update(0)`。
5. Cull Completely + RootMotion 角色出屏停死；换裁剪策略必须验证离屏→回视野行为。
6. BlendTree 混合变长 Clip，输出时长随参数漂移。
7. UI 动画重入走空状态 + Write Defaults 默认勾选，属性不恢复；首帧闪烁要 Prefab 存打开完毕态。
8. 纯顶点动画的网格被视锥剔除误杀——手动修正 bounds。
9. 骨骼按设置计费：40 根只用 30 根仍按 40 根算成本。
10. GPU 蒙皮路线提取的旋转四元数模不为 1 直接报错；低端机 tex2Dlod 采样适配要实测。
11. 覆盖 SkinnedMeshRenderer.sharedMesh 没有刷新函数、直接生效但触发内部重建。