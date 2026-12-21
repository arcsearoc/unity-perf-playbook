# Unity 内存优化手册

> 通用方法论，不绑定具体项目。所有阈值均为经验参考值，须按项目实测复核。

## ① 内存指标口径（Memory Metric Taxonomy）

### 1.1 四层口径

Unity 是跑在系统上的引擎：资源本体在 Native/图形侧，Mono 堆里只是轻量「壳」对象（一张 Texture 的像素数据不在 Mono，Class 头在）。判读内存先分清四层，再谈优化：

1. **Mono 堆（托管分配）**：C#/Lua 侧对象。关注 Total / Used / Reserved：Reserved 持续上行＝泄漏信号；GC 只扩大空闲、不归还总量。扩堆是否可还与后端有关（经验结论）：Mono 2.x 运行时只升不降，.NET 4.x 与 IL2CPP 可降但不频繁，且系统层（PSS）未必立即跟随回落。
2. **Native 内存**：引擎与三方插件的 C++ 分配——Mesh、Font、音频、R&W 纹理的 CPU 副本、Material、Shader 本体等。
3. **图形资源（GfxDriver）**：以纹理＋顶点/索引缓冲为主，不含 RenderTarget 与驱动层缓冲；真机由 GPU 驱动分配，厂商拆分口径不一（GL mtrack / Gfx dev 因芯片与系统版本而异，个别版本重复计数致虚大）。
4. **系统内存**：iOS 看 Footprint（＝Dirty＋Compressed，苹果推荐口径）；Android 看 PSS（共享页按比例平摊，VSS≥RSS≥PSS≥USS）。系统层是最终裁判。

### 1.2 跨口径换算与判读规则（经验参考值）

- PSS 增幅约为引擎记录的 **1.5~2 倍**：引擎 +4MB 的纹理，PSS 可能 +6~8MB，由 OS 与驱动决定。
- **Profiler 没涨而 PSS 持续涨** → 引擎外泄漏（三方库 / Lua VM / Native 插件），Profiler 看不到它们的分配。
- PSS 大于 Reserved 属正常；接近 2 倍则疑三方库过大。
- Detailed 视图判读：**Assets 大＝加载/引用多；Scene Memory 大＝实例化/new 多**，两者优化方向不同（同一资源可被引用而不实例化，故两边都有 Mesh 是正常现象）。
- Shader 内存迁移观：CreateGPUProgram 时 Native 本体转为 GPU 侧数据——资源列表里 Shader 缓降而系统层 GFX 上升，是正常迁移不是泄漏。

### 1.3 峰值、驻留与单调泄漏的区分

- 三种形态：**峰值**（一次性大分配撑高不回落）、**驻留**（常驻复用/加载缓存，合法）、**单调泄漏**（生命周期曲线只升不降）。
- 判定两误区：①进出场景内存回落不完全（+40 回 30MB）≠泄漏；②Profiler 回落正常但 PSS 不回落≠泄漏（OS 缓存策略与 LMK 机制）。
- 推荐法：资源**生命周期**曲线 + **场景两两比较**（同场景比差异、不同场景比共同资源是否都是预设常驻）+ 两场景**来回切换**看 PSS 波动是否趋稳；持续增长疑第三方插件泄漏（概率大于引擎自身）。
- **Container 手动缓存未 Clear** 是「步步高升」主因——被容器引用住后所有卸载 API 全无效。
- **数量峰值 > 1** 即疑似冗余（同一资源同帧出现多份）；实操中 2~3 份高度可疑，即使内存影响不大也拖慢加载。

### 1.4 预算与 OOM 风险分档（经验参考值，须真机复核）

中端机可用内存约 4~6GB 量级，但单进程仍有硬顶：

- **iOS**：Footprint 逼近 Limit line → 内存警告 → 多次警告不降即被杀（策略不透明，唯一手段是降 Dirty）；4GB+ 设备实测闪退线约 1.8GB（可用 entitlement 上调）。同 RAM 档设备的闪退占比约 50%~80%，RAM 越大占比越高——按最低支持机型划档设红线。
- **Android**：LMK 按 oom_adj 分优先级杀进程；渠道对 PSS 常要求 <200MB。
- **引擎侧红线**：Reserved Total <150MB（保证叠加系统库后整包 <200MB）；子分配参考：纹理 50 / 网格 20 / 动画片段 15 / 音频片段 15 / **Mono 堆 40** / 其他 10（MB）；手游 Total Mono 峰值 <40MB。研发期宁严勿宽。
- 单次堆分配 **>2MB 警惕、>8MB 避免**——撑大峰值后下不来。

## ② 纹理、音频内存与压缩格式（Texture & Audio Memory & Compression）

### 2.1 为什么压缩：内存与带宽双账

纹理压缩解决两件事：**内存**（RGBA32 每像素 4 字节，2048² 即 16MB）与**带宽**（发热元凶，总线瓶颈）。算法本质是「固定速率有损向量量化」：4x4 像素块编码进固定字节块（常见 2~8bpp），编码可以慢（打包期一次），解码必须支持任意像素随机访问——所以 PNG/JPG 不能直接当纹理格式用。

### 2.2 格式体系与选型决策

- **ETC 系**（Android 标准）：ETC1 4bpp 无 Alpha；ETC2 需 ES3.0/GL4.3+，RGBA 8bpp、1bit 镂空 Alpha 4bpp；老设备（GLES2.0）不支持 ETC2 会运行时转 RGBA32——内存与加载**双输 ×4**。
- **DXT/BC 系**（PC/Windows）：BC1/BC3 常用，BC7 质量高但解码消耗大。
- **PVRTC**（苹果/PowerVR 传统）：非块算法，低频+调制混合，4bpp 起；低频特性决定**不适合高频细节图**；NPOT 支持受限（Apple 规定）。
- **ASTC**（现代通用首选）：块 128bit、像素块 4x4~12x12 可变（3:1~27:1），支持 Alpha/HDR/NPOT，无专利约束；Android 5.0+ 覆盖率已很高，iOS A8 起支持。解码时间略长。

**选型规则（移动端实测参考）**：

| 用途 | 推荐 |
|---|---|
| 无 Alpha 彩色图 | ASTC 8x8（比 6x6 再省 ~45%，质量仍高于 ETC2 4bpp） |
| 法线贴图 | ASTC 5x5（高要求 4x4；注意部分实测 ETC2 4bpp 反而更优，自测为准） |
| 面部/地面等高要求 | ASTC 6x6 |
| 有 Alpha（特效/UI） | ASTC 5x5（高要求 4x4；细节少的 A 通道可回退 ETC2 8bpp） |

- **Alpha 纪律**：不需要 Alpha 的图把 Import 的 Alpha Source 设 None，质量即与 24bit 一致；缺省填充注意——「black」缺省时 ETC 读 A=0 而 **ASTC 读 A=1**，Shader 默认值要配套。
- **分平台打包**：iOS 与 Android 各自格式分开出包，混打互相迁就两头浪费；效果接近时选硬件压缩而非 RGBA16。
- **POT 优先**：块存储原因 2 的幂更优；NPOT 硬件支持格式即可用但内部有拉伸填充。

### 2.3 ASTC 带宽账模式

ASTC 一次读 16 字节能覆盖更多纹素（RGBA32 同宽度只覆盖 4 个），Cache 命中率大涨——**解压耗时换带宽是划算账**，尤其移动端 SoC 带宽敏感。反例提醒：个别低端机型对部分 ASTC 走软解会崩或退化，需真机覆盖测试。

### 2.4 Mipmap 收益＞压缩：先算清再取舍

- 开 Mipmap 内存 ×**1.33**（附加账），但采样跳级大幅降带宽、提 Cache 命中——**对 3D 场景纹理，Mipmap 的综合收益通常大于更激进的压缩格式**。
- **UI 纹理几乎不需要 Mipmap**：开了白耗 1/3 内存并拖慢加载；审计时按 Mipmap 排序反查 UI 图。
- **Texture Streaming 要点**（进阶手段，坑多）：必须**代码**开启（Editor 勾选真机失效）；Budget 默认 512MB、中低端实际按 ~200MB 内配置，且 Budget 不是上限；**Max Level Reduction 优先级高于 Budget**（设 2 即最多剔 Mip0/1）；只对 AB/Resources 即时加载的 Gfx 侧生效（R&W 的 CPU 副本不受影响）；UI 关闭、只给场景相机加控制器；卸载是被动触发（默认拉远镜头不立即降级，易误判 Bug）；项目后期接入风险高，谨慎评估。

### 2.5 像素密度定义与超规纹理治理

- **像素密度定义**：一立方米 Cube 应使用的贴图尺寸——**在场景制作初期定义**，作为美术规范写死，避免后期逐张救火。
- 治理顺序：**先冗余后格式**。先查数量峰值 2~3 的重复打入，再查格式：高分辨率 RGBA16 在效果允许时换硬件压缩；单张 2048² 可达 16MB，而 6 万面场景网格往往不到 10MB——纹理才是内存大头（资源内存占总内存 70%+ 口径）。
- 经验目标：移动端纹理子分配 ≤50MB（实测单案 87MB 治理到 50MB 以下）。
- **Read/Write 使纹理翻倍**（CPU 副本），非必须全关；Crunch 磁盘更小但开 R&W 时同样多解压副本。

### 2.6 NPOT 与退化坑（真机口径）

- **ASTC + Mipmap + NPOT** 组合在部分真机退化为 RGBA32，内存 **×4**（已定版结论）；PVRTC 的 NPOT 限制是平台规定。
- Alpha8/R8 双坑：低版本不支持即 Fallback RGBA32 ×4；个别 Mali 机型 Swizzle 认定问题也 ×4。
- 极端算例：300² 升到 512² ETC2-RGBA 可能比 300² RGBA16 还大——升档前先算账。
- Cubemap＝6 张 Texture2D 记账；内存与源图文件大小无关，只由**像素数×格式**决定。
- 编辑器 Profiler 纹理内存约为真机 2 倍量级——一切格式账以真机为准。

### 2.7 音频内存与格式取舍

音频是 Reserved Total 里的固定子分配（经验参考 ~15MB），大头在解码样本与中间件 bank：

- **内置音频 Load Type 三档**：**Streaming**＝内存很小但 CPU 消耗较高；**Decompressed On Load**＝适合战斗中频繁播放的短音效（内存非瓶颈时优先保 CPU）；通用默认＝取消勾选 Preload Audio Data，安卓按平台 Override + Streaming。非即时播放的音乐（BGM）勾 Load In Background。
- **格式二分**：WAV 适用短音效（Compressed in Memory 与 Vorbis 选项下占用内存更小）；MP3 适用较长背景音乐（包体小）——**包体与内存两头不可兼得**，按包体/内存/加载速度/运行压力四因素综合取舍。
- **FMOD**：安卓下 LoadBank 若 bank 路径非 `file:///android_asset` 开头会走阻塞式加载并分配大量堆内存——用流式路径装载；不 loadSampleData 时 bank 元数据本身很小（全项目音频堆分配可压到 1~2MB 量级），样本大头走流式。RuntimeManager 按引用计数 unload 不一定卸净所有 bank，热更前建议 clearbank 全清再装载。
- **Wwise**：内存增长三决定因素——版本（动态内存管理是否可用）、资源读取方式（读入内存才占内存，stream 流读取走 IO 不占）、编解码选择；三者在其自带 Profiler 均可见。触发频率高/追求快速响应用 PCM/ADPCM；Vorbis 可能因 CPU 处理时间产生延迟；长文件流播放可 Zero Latency + 增大 prefetch 降延迟（短文件 prefetch 过长反而报错）。
- **判读**：音频内存在 Profiler Simple 视图单列于 FMOD 项、计入 Reserved Total 子分配公式（1.4）；Lua/托管侧听不到它——音频涨先查系统口径与中间件 Profiler。

## ③ 资源生命周期与引用计数（Asset Lifecycle & Reference Counting）

### 3.1 三层标识与断链模型

- 三层标识：**GUID**（磁盘文件）→ **LocalID**（包内定位）→ **InstanceID**（运行时对象）。
- `AssetBundle.Unload(false)` 断的是 LocalID→InstanceID 联系：对象存活但失去归属，**再加载同一资源会重建一份 InstanceID**——旧对象没清干净就出「幽灵纹理/双份资源」。
- 依赖 AB 与使用者必须同在内存（被依赖资源靠依赖包的 SerializedFile 寻址）——「加载完立刻 Unload(false) 依赖包」是错的；典型症状是特效几次进视野后丢图。

### 3.2 卸载选型：false / true / RUUA

- **Unload(false)**：断链保对象。省内存有限、断链再加载易出双份，还被 C# 侧引用住即「泄漏」（RUUA 救不了被引用对象）。
- **Unload(true)**：连对象一起销毁，开销大（存活对象全 Destroy），场景包不能即卸。
- **LZ4 时代的共识翻转**：LZ4 下 Unload(false) 保留的内存极小（只读头不整体解压），false 省下的内存有限、而双份与卡顿代价上升——**推荐自记引用计数 + Unload(true)**。
- 释放时序：`Destroy 对象 → AB.Unload → UnloadUnusedAssets`。
- **依赖包不即卸**：场景全加载→LoadLevelAsync→统一 Unload，前提是之后没有别的资源再依赖它们。

### 3.3 引用计数框架要点

- 统一加载/卸载入口 + 引用计数（加载点分散也能统管）；**同一资源永远只加载一次**。
- **计数归零延迟数秒再释放**，防边界抖动（进出场景反复装卸）。
- 地址化体系（Addressables 类）的 Release/Handle 必须配对：没走 Load 流程的引用（如 Prefab 内直引 Sprite）Release 会报「not previously aware」；实例对象 ReleaseInstance 最终就是 Destroy。
- 卸载时机两式：轮询分帧队列；或引用归零后延迟 X 秒主动遍历。

### 3.4 RUUA（Resources.UnloadUnusedAssets）的真实代价

- 五阶段流程中「静态引用扫描 + 依赖标记」合计占 ~90% 耗时；单次 **300~2000ms** 量级。
- **「假异步」**：分帧只切 Cleanup 阶段，标记阶段仍是单帧大头。
- 时机：LoadScene 底层自带一次，紧接手动调＝重复；Additive 卸旧场景后调一次合理；MMO 类每隔 **5~10 分钟**一次即可；规律性高频调用（单帧占比可达一半）是常见的加载耗时元凶。
- **lowMemory 回调里调 RUUA 是常见错误**（分配更多临时对象反效果）——低内存应急用定向 UnloadAsset / Unload(true)。

### 3.5 卸载语义族与「卸不掉」清单

- 删 GameObject **不删**其材质与贴图；DestroyImmediate 同理——需手动 Destroy 或等 RUUA。
- `UnloadAsset` 只作用于**磁盘裸资源**：卸 Sprite 不动其 Texture；SpriteAtlas 内部生成的 sactx 纹理卸不掉（唯一解：清引用后 RUUA，或图集独立打包 Unload(true)）。
- 代码 `new` 的 Texture/Mesh/Material 不随 GO 销毁，必须显式 Destroy。
- 发射 Mesh 的粒子产生的临时网格无引用，也只能靠 RUUA。
- **不当默认修复**：内存涨了先甩 `GC.Collect + UnloadUnusedAssets`——GC 不降 Mono 总量只扩空闲，RUUA 单次可达秒级且救不了被引用对象；两者都治标，先做引用与生命周期分析。

### 3.6 驻留管理与泄漏定位

- 驻留合法化：登录场景/字体/Shader 等常驻资源要**有意识**管理，而非放任——登录场景资源往往既在 AB 内又被启动流程直引，天然双份。
- 泄漏三板斧：生命周期走势 / 同类比差异、异类比相同 / 不同帧采样对比；长测时长 ≥ 玩家真实时长。
- 泄漏勿因「量小」忽视；Mono 侧定位用快照对比 + 倒序调用栈（前 1~3 层直接对应代码）。

## ④ 对象池与实例管理（Object Pooling & Instance Management）

### 4.1 池的两条铁律

- **池上限**：池必须有容量上限（例：场景 Mesh 从 200MB 治理——规则一）；
- **超时清理**：空闲超时的实例回收到内存而非无限滞留（规则二）。
- 只进不出的池是内存池伪装成的对象池。

### 4.2 完整重置

- 回池 ≠ 只关 GameObject：事件/委托订阅、协程、跨对象引用、临时缓存字段都要在归还路径上清干净——否则池同时是泄漏源。
- 取出路径同样要全量初始化，不能依赖「上次用完的状态」。

### 4.3 跨场景引用

- 池对象跨场景存活时，其引用的**场景内资源**（贴图/Mesh/材质）会变成场景卸载后的钉子户——要么随池归还时释放，要么资源侧常驻白名单。
- static / 单例 / DontDestroyOnLoad 引用锁堆是「Mono 只升不降」的常见来源；池放静态容器时给容器加 Clear 时机。
- 缓存池 UI 只隐藏不 SetActive 时，其顶点仍计入共享 UI Mesh——用 SetActive（或关 Canvas）控制。

### 4.4 实例化 vs 共享引用 vs Material 实例

- 可被引用的资源（Mesh/Texture/Material）多份渲染只需多建 Renderer 引用同一份；**Instantiate 与 new 才产生 Scene Memory 增量**。
- 运行时改 Material 属性会自动 instance 材质——有需求就**预制多种 Material 运行时替换**，别改属性；实例材质数建议 <10，膨胀到数百个会拖垮标记/卸载效率。
- 大缓冲区（byte[]/MemoryStream 类）用池复用：既是 GC Alloc 大头也是碎片易发源。

## ⑤ 资源审计与构建前检查（Asset Audit & Pre-build Checks）

### 5.1 只报告、不自动改

审计工具的定位是**出报告 + 给定位线索**，修复决策留给人：

- 自动改写（重设 BundleName、改引用、清 meta）风险高——图集分组、嵌套 Prefab、SVC 收集等场景下自动 Fix 可能有害；工具改动要可枚举、可回滚。
- 报告按「可疑度」排序输出：数量峰值、生命周期不降、超预算清单、依赖污染，每项附引用链定位。

### 5.2 检查项清单（每次出包跑一遍）

- 资源侧：数量峰值 >1 的冗余；切场景不降的泄漏项；超规纹理（尺寸×密度规范、格式、Mipmap 误开、R&W）；NPOT/单通道退化风险；字体体积与裁切；配置表驻留（≤20MB）；ShaderLab/内置 Shader 冗余（Import Materials 默认材质、Default-Material 锚点）。
- 打包侧：依赖树分析（公共资源是否独立、高扇入是否躺枪、隐式打入清单）；AB 数量与单包体积分布；头文件内存预估。
- 场景侧：Lightmap 总量与分段加载方案；相机 RT/Depth 纹理是否全开；粒子 Max Particle 与内嵌 Mesh 面数。

### 5.3 CI 门禁思路

- **每出一包提交一次检测对比**（行业口径含冗余 AB 占比可达 ~1/5，靠人肉必漏）；门禁只设少量硬指标：新增冗余 > 阈值告警、冗余容量占比 >2% 阻断、Reserved Total / Mono 峰值超红线阻断。
- 美术规范配套**可检测性原则**：不能程序检测的规范都是空规范——像素密度、贴图尺寸档、图集规格（方图+2 的幂）全部脚本化校验。
- 基准留余量：按基准机型跑分选目标档位，红线设在其上留 10%~20% 余量。

## ⑥ 常见坑清单（Common Pitfalls Checklist）

**Lightmap 与光照**

- 大世界烘焙出**上百张 Lightmap 时不能全载**（内存直接挂）——按坐标**分段加载**，进出边界配 LRU 缓存（容量按最坏一次进出块数定）。
- 多块同场时各块索引都从 0 起：需要全局索引表（ScriptableObject 存路径数组，下标即全局索引），块加卸载时重设 Lightmap 数组。
- 坑一：`LightmapSettings.lightmaps` 直接赋值不生效，必须 **new 新数组**；坑二：**索引槽 0 为空时全场变暗**——槽 0 空要填入任意现存贴图并每次装卸检查。
- 自管 Lightmap 时注意 Static Batching 的合并网格数据存在 LightingDataAsset 里，仅靠 Renderer 参数读不到正确 UV——建议手动 Combine。
- Android 上 Lightmap 出色差：EXR 自动转低精度无提示，根因＝低亮度贴图+高亮烘焙；解法＝烘焙标准亮度（约 187）贴图。
- Lightmap 支持 Streaming 但重新生成光照会重置设置；Static Batch 标记会生成额外合并数据撑大 AB——可改加载后手动合批，拿时间换空间。

**测量与判读**

- Editor 内存虚高（「Unity」项大属正常）、编辑器纹理内存约 ×2、Streaming 口径 Editor 300MB vs 真机 30MB——**一切以发布包真机为准**。
- 查泄漏看**数量项**别只看内存大小：曾有 Sprite 总量仅 20MB 但数量飙升，掩盖了 GfxDriver 300MB 的真凶。
- 口诀：**GfxDriver 涨而 Textures/Meshes 平稳 → 代码层不停创建**（排查 Auto Graphics API → GPU Instancing → 运行时 Sprite.Create 类条件错误）。
- 同一 Bug 不同 GPU 表现不同（一方飙升一方不涨）——机型表象不可靠。
- 共享 UI Mesh 大小＝**所有激活 UI 元素顶点总量**；放大项：Tiled 图、带 Outline 文本（×5）、RichText 样式；Canvas 组件禁用后 Profiler 看不到但仍计入。
- 发射 Mesh 粒子的限制因子只有三样：粒子组件数、Max Particle、Mesh 面数；涨幅可超过「数量×单 Mesh 内存」，且无定向卸载接口。
- RT 记账：depth24 实含 8bit Stencil，按 (4+4) 字节/像素算；RT 三板斧＝关无用的相机 Color/Depth Texture、ARGB32→R11G11B10、Bloom 降采样。

**运行时杂坑**

- `Debug.LogWarning` 是常见「最大内存泄漏」：日志字符串被全局累加索引。
- lowMemory 回调里调 RUUA 反效果；用定向卸载。
- TMP Fallback 链上**未用到的后备字体也全部进内存**——确认主字体够用后清空三处 Fallback 配置。
- 动态字体逐字建 Font Texture 会卡：开局按项目实际用字撑大字体纹理（用项目字表，别塞数千常用字）。
- 登录场景资源与 AB 内依赖天然双份（字体最典型）：按场景分别裁切字库。