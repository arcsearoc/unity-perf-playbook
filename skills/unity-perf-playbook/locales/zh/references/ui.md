# Unity UI 性能优化手册

本手册面向移动端 Unity 项目，覆盖 UGUI / NGUI / FairyGUI 的常见性能问题。所有阈值均为经验参考值，落地前必须按项目目标设备档位（高中低端机）复核。

## 1. UI 性能指标与参考阈值

UI 性能没有单一红线，要按口径分组看。以下为经验参考值，**必须按项目设备档位（高/中/低端机）实测复核**后再纳入项目标准。

### 1.1 CPU / DrawCall

| 指标 | 参考值 | 说明 |
|---|---|---|
| UI DrawCall（界面切换瞬间峰值） | < 40（红线） | 移动端实测经验值 |
| UI DrawCall（单屏常态目标） | 20–30 | 达到 30 以内通常 UI 渲染可控制在 3ms 内 |
| 场景总 DrawCall | 0–200 仅参考（低端机主体 0–150） | 与瓶颈类型强相关，不是保险值 |
| UI CPU 耗时（SendWillRenderCanvases + BuildBatch 等） | 建议 0–5ms | 移动端实测区间；低端机需另设上限 |
| UI Culling 开销占比 | 10%–20% | 异常偏高时检查 UI 层级深度与元素总数 |

**DC 口径要点**：跨工具对表时以 Frame Debugger / 引擎 Batch 统计口径为准；Unity Profiler 里的 DrawCall 计数近似 glDrawElements 次数，与 Batch 口径不可直接换算。定位超量 DrawCall 时看 CanvasBatchIntermediateRenderer.RenderSubBatch 的拆分情况。

### 1.2 内存量级

| 指标 | 参考值 | 说明 |
|---|---|---|
| UGUI 堆内存（UI 模块） | ≤ 3MB | 移动端实测健康样例约 1.3MB 量级 |
| NGUI 堆内存 | 总值 ≤ 30MB（力争 20MB） | 测试期累计分配口径；NGUI 网格缓冲天然偏大，放宽约一个量级 |
| 字体纹理内存 | < 10MB | 反例：两套中文字体各 +50MB；美术字/特效字避免独立字体贴图 |

### 1.3 结构性锚点

- 单 Canvas 顶点数 **< 1000 不必拆**（普通功能面板级）；**2000+ 需要拆**（复杂多页面板级）。以项目典型面板实测定标。
- 单条文本顶点 **> 300 会断动态合批**（描边/阴影使顶点成倍上升，实测出现过 2→7 DC 的劣化）。

**判读原则**：所有阈值只用于「定位 → Profiler 确认 → 帧级归因」的排查起点，最终判定回到目标设备实测。

## 2. 重建机制：Rebuild 与脏标记

UGUI 的重建开销分两段，观测口径不同，处置手段也不同：

- **Rebuild 段**（`Canvas.SendWillRenderCanvases`）：以 UI 元素为单位。改 Color、改宽高、改 Alpha、Enable/缩放都会触发，并连带刷新全 Canvas 元素的 Transform 状态。**单纯移动不触发 SendWill**。
- **Rebatch 段**（`Canvas.BuildBatch`）：以 Canvas 为单位。**任何元素变化（含位置移动）**都触发整个 Canvas 重新合并 Mesh，子线程时代还伴随 SortJob/GeometryJob。

定位法：Profiler 选中 Canvas.BuildBatch 可在右侧看到当帧 Rebatch 的 Canvas 列表，但「由谁引起」不可见，需靠动静分离缩小范围。

### 核心认知

1. **网格更新 ≠ 网格重建**：单元素顶点属性改写便宜；Canvas 整体合并 Mesh 贵。
2. **UI 完全不动也会每帧提交 DrawCall**——DC 是提交口径，不是「有变化才产生」。这是动静分离的理论基础。
3. **重建开销非线性**：Panel 内网格增大后重建耗时超线性上升，控制单 Canvas 元素规模是首要手段。
4. **子线程重建等待特征**：`PutGeometryJobFence` + `WaitingForJob` 成对出现且耗时高 → UI 在等子线程重建（Android 上更明显）；成对占比 > 80% 基本可归因 UGUI 重建。

### 脏标记常见陷阱

- **Animator 驱动 RectTransform.Scale 赋值即 Dirty**：每帧触发 SendWill；Scale=0 式「假隐藏」不但省不了重建，反而更贵（见 4），只能停 Animator 或连 GameObject 一起停。
- **重复写入相同值**：每帧把相同 Color/值写回组件也会走脏标记流程，先去掉冗余更新。
- **ScrollRect.LateUpdate** 经 EnsureLayoutHasRebuilt 会提前触发 SendWill，滚动界面重建高先查这里。

### NGUI 对应关系

NGUI 以四函数承担重建：`UIPanel.LateUpdate`（状态更新 + 网格重建 + DC 合并，最主要）、`UICamera.Update`（点击检测时）、`UIRect.Update`（锚点 OnUpdate 模式）、`UIRect.Start`（实例化时）。**CreateVBO 耗时高 = NGUI 重建信号**；非 UI 的 TextMesh 重建同样体现在 CreateVBO。

## 3. Canvas 划分与动静分离

动静分离是 UGUI 优化的第一法则（前提：Unity 5.2+），但要先弄清它管什么、不管什么。

### 拆分口径：管的是 BuildBatch，不是 Rebuild

- 动静分离针对 **BuildBatch（Rebatch 段）**：动态元素变化时只带动同 Canvas 的元素重新合并 Mesh，把动态元素隔离出去即可缩小影响面。
- SendWillRenderCanvases 里的 **UV/布局重算拆分救不了**，只能靠控制更新频率解决（降频、去冗余写入）。
- **Mesh 非线性**：单 Canvas 内网格增大后，重建耗时超线性上升——控制单 Canvas 元素规模是拆分的首要动机（锚点见 1.3：顶点 < 1000 不必拆、2000+ 需拆）。

### 拆分原则

- Batch 以 Canvas 为单位、按材质 + 渲染顺序重排；复杂界面（多页签、多子面板）自成 Canvas。
- **按更新频率再分**：高频变化元素（倒计时、血条、动画驱动件）独立 Canvas，避免拖累静态元素。
- **勿过碎**：拆得过碎 → DC 上升 + 跨 Canvas 遮挡关系难控。零碎动态元素特别多时，终局方案往往是 Shader 驱动 UI（拿 GPU/顶点侧计算换 CPU 重建，但未必都划算，先确认瓶颈在重建侧）。
- 拆分范围只圈必要元素；需要 3D 物体与 UI 交错层级时，注意 `Image.sortingOrder` 会被 UGUI 合批覆盖失效，应拆 Canvas 后设在 Canvas 的 sortingOrder 上。

### 动态元素影响范围定位

- 动静混布时，任一动态元素变化 → 整个 Canvas Rebatch。
- Profiler 选中 `Canvas.BuildBatch` 看当帧 Rebatch 的 Canvas 列表；配合 SceneView 线框模式 + Profiler UI 面板核对各 Canvas 各 Batch 的顶点数，逐 Canvas 缩小范围。

### 顶点色 vs TintColor（高频改色的权衡对）

| 改色方式 | Rebuild 代价 | DrawCall 代价 |
|---|---|---|
| `Image.color`（顶点色） | 触发 Rebuild | 不增 DC |
| `Material` 的 Tint Color | 不触发 Rebuild | 每材质 +1 DC |

高频变化选顶点色；低频变化的大图标可用 Tint。

### 配套细节

- `EventSystem.Update` 开销 = 事件触发 + 事件检测两部分；检测开销可给子 Canvas 挂独立 GraphicRaycaster 缩小射线搜索范围，并去掉不可点选元素的 Raycast Target。
- ScrollRect 同时开 Pixel Perfect → OnDimensionChanged 使 SendWill 持续偏高（详见 7）。
- 动静分离五法则：版本 ≥ 5.2 / 动静分 Canvas 且按更新频率细分 / 严控单 Canvas 元素数 / RectMask2D 代 Mask / 纹理精简。

## 4. 显隐切换策略光谱

隐藏一个界面/元素没有免费的档位，从贵到完整是一条光谱：**SetActive → 移出屏 → Canvas 禁用 → Layer/Culling Mask 隐藏 → 独立 Canvas + Culling Layer 完整方案**。按切换频率与元素规模选档。

| 档位 | 做法 | 要点 |
|---|---|---|
| 最便宜（错觉） | `SetActive(false)` | 关时全子物体 OnDisable + 同帧重建连锁；开时反向全链——「关界面便宜」是错觉 |
| 移动出屏 | 挪 RectTransform 出视口 | 移动不触发 SendWill 但触发 Rebatch；且**DC 未必降**——CPU 仍提交，GPU 端无感 |
| Canvas 禁用 | 停 Canvas 渲染 | 省渲染但 Profiler 看不到它，顶点仍计入共享 Mesh——**内存视角仍在账上** |
| Layer 隐藏 | Culling Mask 切走 | 需配合独立 Canvas 才有效 |
| 完整方案 | 独立 Canvas + Culling Layer 隐藏 + 禁 GraphicRaycaster + 显式停 Animator/Tween | 隐藏后才真正回落 SendWill/BuildBatch |

### Scale=0 反例

「缩到 0 当隐藏」不可用：顶点被清空 → 恢复显示时整块重建，比一直显示更贵；若 Scale 由 Animator 驱动，赋值即脏 → 每帧 SendWill 更糟。唯一出路是停 Animator 或连 GameObject 一起停。

### 判据

- 隐藏策略选对没有，看切换后 `SendWillRenderCanvases` / `BuildBatch` 是否回落。
- 缓存池里的 UI 只有真正 SetActive 关闭或切 Layer 才降开销；只禁 Canvas 不省内存。
- 移动出屏仅适用少数高频切换的界面（持续开销仍在）。

### NGUI 侧差异

- Panel 是 NGUI 的重建单元：移动独立 UIPanel 时整体不重建，「移动隐藏」因此成立。
- 隐藏以 UIPanel 为粒度（子元素 Layer 运行时强制跟随 Panel），配合移出屏用法即「整 Panel 换 Layer」。
- 但 `UIPanel.LateUpdate` 的持续开销仍在，同样只适用高频切换界面。

## 5. 图集与纹理格式

### SpritePacker 壳机制

- **Sprite 是壳，Atlas 才是入包实体**：两个 AssetBundle 各引用一个 Sprite 且 Packing Tag 相同 → 各打一份 Atlas（AB 冗余的主因）。防冗余规则：同 Packing Tag 的源纹理打进同一个 AB 名。
- Packing Tag 相同才互相打包；Packer Mode 决定合并时机（打包时合 / Editor 运行时合）。
- **Include in Build 语义**：勾选后图集打进 App 包体（不是 AB）；图集已由 AB 管理时**不要勾**，否则资源双份。
- SpriteAtlas 的 late bind：勾 Include in Build 免手动绑定，但配 Bundle 有冗余问题；`atlasRequested` 回调可走异步绑定。
- 同屏用图很少的界面可直用单图（不走图集）；同屏图多才按规则拆图集。

### 划分与尺寸规范

1. 图集只允许方图、尺寸为 2 的 n 次幂（PVRTC 硬要求，见下）。
2. ETC2 不与 ETC1 混用（混用则透明/不透明两套格式并存）。
3. 图片命名规范化、由策划配表规划图集归属，美术不关心归属。
4. 公共图集 + 功能系统图集分档，界面带图集引用索引，限制使用范围。
5. 尺寸分档：常驻通用图集 2048/4096；功能内部图集 ≤ 1024；内部图集攒到 3 张 1024 再升 2048。
6. 小图入动态图集的性价比：能压掉 20 个以上 DC 才值得，< 10 个不值（10–20 为酌情灰区）。
7. MeshType 用 **Full Rect**（Tight 的轮廓检测可能多耗内存）；Clamp 采样 + 图集边缘留透明像素防串图。

### 纹理格式决策链

- **iOS PVRTC**：必须方图 + 2 的幂。透明图失真差是解码侧问题 → 可拆 Alpha 通道（运行时加载分离的 alpha 图集，或打包预处理直接写 Sprite 的 alphaTexture，后者多平台逻辑一致更推荐）。PVRTC 的 RGB 与 RGBA 内存相同——拆通道是拿解码质量换失真，账按「失真 vs 内存」两头算。
- **Android**：ETC1 无 Alpha；透明图可用 2×ETC1（RGB + Alpha 分离）≈ RGBA32 的 1/4 内存。设备不支持 ETC2 时转 RGBA32（约 4 倍）；ASTC 需 GLES 3.2，老设备回退 ETC2。
- **Dither565 降位**：32 位图 Floyd-Steinberg 误差扩散到 RGB565，肉眼近无失真；流程靠文件命名约定触发后处理，**漏命名 = 静默不处理**；收尾压 RGB565。
- **验证标准**：以压缩预览面板显示的最终格式为准，不凭导入选项猜（不同 Unity 版本压缩工具链有回退坑）。
- 位图字体的 AB 里若引用了 Atlas 会造成冗余，显式设置 AssetBundleName 修复。

## 6. 文本与字体

文本是 UI 三大热点之一（CPU、GC、内存各占一头）。

### GC：实例化与刷新两条链

- **OnEnable 网格数组**：实例化含 Text 的 Prefab 时，GC 峰值常来自文本网格数组分配——高频创建场景用对象池/SetActive 复用替代 Instantiate。
- **0GC 刷新链**：分配三来源 = 字符串拼接 / 数字转 string / format 装箱。用 TMP 的 `SetText(StringBuilder / char[] / 数值重载)` 绕开 string，把格式化逻辑改造为直写可复用缓冲。注意：**Editor 下常残留调试代码块产生分配**，0GC 判定以真机为准。
- 刷新原则：显示值真正变化时才更新，先去掉每帧写回相同值的冗余更新。

### 内存：FontTexture 扩容

- 单条文本网格缓存耗时 > 2s（`Font.CacheFontForText`）= FontTexture 正在扩容的信号。
- 字体套数多、字形覆盖广 → 字体贴图膨胀；两套中文字体各 +50MB 是实测反例，目标 < 10MB（见 1.2）。美术字/特效字避免独立字体贴图，优先转图。
- NGUI 字体错乱两因：一次性展开太多字符（初始即大 FontTexture）与多线程渲染冲突。

### 顶点与效果

- **单条文本 > 300 顶点断动态合批**；Outline/Shadow 使顶点成倍上升（实测出现过 2 → 7 DC 的劣化）。
- 描边四步降级：确认必要性 → 转静态带描边字体 → 降更新频率 → 低端机换 Shadow。
- **TMP 变体丢失**：出包后描边/阴影丢失，多为 shader_feature 关键字未收集，需自行加入 Always Included / IPreprocessShaders 收集。
- 粗体真相：动态字体粗体 = 字形缺失拉伸模拟；真粗体须把粗体字重一并打进包。
- 模糊两因：像素未对齐/纹理缩放，以及 Canvas Scaler 全局缩放导致动态字体非整数采样。

### 图片字与 HUD 文本

- 大标题/特效字量大时用**图片字**：按语言/内容出图，语言变种用按语言加载的 Texture 方案；设计上规范图片字不入图集。
- 世界空间 TextMesh 头顶名字每名字 1 DC → 算好屏幕位置后收进 HUD Canvas 统一渲染。

## 7. ScrollRect 与虚拟列表

### 卡顿三源

1. **同帧移动元素多** → 整个 Canvas Rebatch。
2. **Pixel Perfect** → OnDimensionChanged 使 SendWill 持续偏高。
3. **Mask** → 逐元素 Stencil DC（换 RectMask2D，见 8）。

### 复用（虚拟列表）要素

- cell 尺寸精确计算是核心：ContentSizeFitter/LayoutElement 要含 padding，尺寸算不准会抖动或跳变。
- 按可视区 + 缓冲区阈值增删条目；**头部增删后必须修正 content.anchoredPosition 防跳变**。
- 对象池 + 复用时按索引回调刷新数据/选中态；极端情况增删后需 `Canvas.ForceUpdateCanvases()`。
- 勿在 Canvas 重建过程中改元素属性。
- 复测点：首次打开耗时、连续滚动帧时间 p95、每帧分配；快速回滑、点击选中、动态插入删除的位置稳定性。

### 耗时锚点

cell 带 Animator 动画时，**滑动态与静止态是两本账**：移动端实测滑动时 `Animators.Update` 约 1.9ms + `SendWillRenderCanvases` 约 1.6ms，而静止时仅 0.3ms / < 0.05ms——相差数倍。先用这个锚点区分「滑动卡」还是「常驻卡」；Animator 驱动 cell 的方案只适合 CPU 余量大的场景，状态机勿复杂。

### 方案光谱

- 基础 LoopScrollRect 类补丁：复制 ScrollRect 打补丁实现循环复用。
- 组件化方案（如 FancyScrollView 类库）：Cell 提供内容/位置更新相位，Scroller 驱动总量与取值，支持 Loop 与吸附。
- NGUI 循环列表坑：勿依赖 selectedIndex 定位（取模错位）。
- 头顶名字类高频小列表三板斧：去 Outline/Effect 顶点放大 → 拆 Canvas 分组 → 按移动距离阈值降频更新。

## 8. Mask 与剪裁

Mask 要算三笔账：**DC**（Stencil 双 pass）、**重建**（裁剪区域变化牵连范围）、**实现方式**（真 Mask / RectMask2D / 假形 / Shader）。

### RectMask2D 优先

RectMask2D 代 Mask 是跨场景共识（动静分离法则、ScrollRect 优化、滚动列表建议中反复出现）：不走 Stencil，DC 与重建都更便宜。取舍：

- Mask 对每个被遮元素都有 DC 影响；元素多时重建影响也大——按界面形态选。
- RectMask2D 只支持矩形裁剪；圆形等规则形状用 **Filled/多边形假形**近似（顶点多，须放静态 Panel）。
- 自写 UI Shader 在 RectMask2D 下不会自动裁剪，需手动补 `UnityGet2DClipping`。

### 反向 Mask

「遮罩外区域可见」两种做法：复制 UI-Default.shader 把 Stencil `Comp` 改 `NotEqual`；或派生 Image 类 Override `GetModifiedMaterial` 把 CompareFunction 改 NotEqual。

### UI 遮粒子

三法：序列帧纯 UI 化 / RenderTexture + 相机渲染 / Stencil Shader + SortingLayer。

### 材质坑

- Mask 内 Image 直接赋自定义材质会被 Mask 材质覆盖失效——材质方案要与 Stencil 写法语合。
- 半透明/透明采样配合 Clamp + 图集边缘留透明像素防串图。

## 9. FairyGUI / NGUI 要点与排查

### FairyGUI

定位：运行时自动合批的「动态后期优化」（编辑器随便拼、运行时重排批次），与 UGUI「制作要求高、不优化就灾难」互补。

- **选型判据**：内置渲染管线两者皆可，FairyGUI 开发/重构效率更高（UI 重构频繁时优势明显）；**走 URP 且没有 UI 专项优化组时选 UGUI**——SRP Batching 排序规则与动态合批排序不同、难调，不合并时性能反而不如 UGUI。代价：多一个编辑器、组件非 MonoBehaviour 调试隔一层、自带缓存可能造成「内存泄漏错觉」。
- **合批重触发面**（FairyBatching 失效清单）：增减子节点、可见性、混合模式变化、Image 换 Texture、动效播放、裁剪/遮罩、绘画模式等——合批异常先对照这份清单回查。
- **排查链**：图 + 文字合批失败 → 先回编辑器阶段检查（占位/区域规格残留）→ 特效穿插是已知无解项 → Frame Debugger 提示「超 300 顶点不能动态合批」→ 查 Shadow/Outline 顶点翻倍；表现全要就接受。
- 坑：循环列表勿用 selectedIndex（取模错位）；每 Image 挂 COLOR_FILTER 滤镜会生成新材质毁合批；分层合批可把 title/bg/icon 拆多个 List 滚动同步、仅一层接收触摸。

### NGUI

- **重建四函数分工**：见 2「NGUI 对应关系」——`UIPanel.LateUpdate` 最主要；`Mesh.CreateVBO` 耗时高 = 重建信号（非 UI 的 TextMesh 重建同样体现在这里）。
- **DC 以 Panel 为单位**：同 Atlas 分属不同 Panel 也不合并；Panel 内 Mesh 增大重建开销非线性上升——Panel 分组是首要手段。
- **降堆方向**：顶点缓冲池化、动态 IndexBuffer 用非托管列表、预分配 List.capacity；实测堆内存可从 23.5MB 降到 9.7MB 量级。
- **多分辨率**：UIRoot Scaling Style + 锚点 + 背景图留裁切边；UI 走样三解 = Flexible 缩放、Sprite 尺寸高于目标分辨率、Mipmap。
- **Editor 假象**：Editor Profiler 里 UICamera 的 GC（MissingComponent 代理分配）真机没有——Editor 与真机差异的经典样例。
- 安全区适配（刘海屏）：优先改 RectTransform 锚点方案，配原生 SafeArea 读取；改相机 ViewPort 或整体缩放 Tween/切换有坑。

## 10. 3D UI 与 Shader 化 UI：动静分离的终局

零碎动态元素拆 Canvas 到一定程度会反噬（DC 上升 + 跨 Canvas 遮挡难控）——此时的终局方案是把高频动效从「UI 网格 + 重建」换成**材质/Shader 驱动**，用 GPU 与顶点侧计算换 CPU 重建。先确认瓶颈在重建侧再走这条路（3 已提示）。

- **小地图 Mask → RawImage + UV 偏移**：在 vertex shader 内做 UV 偏移实现视口移动（零重建）；外框并入同一材质可再省 DC。
- **旋转动效 → vs UV 旋转矩阵**：`_Time.y` 用 fmod 防精度漂移；注意 worldPosition 是相对 Canvas 的局部坐标（用 ScreenPointToLocalPointInRectangle 算中心点）。
- **进度条 → PS alpha 截取**：条状/环形（atan2）用宏切换；Clamp 采样 + 边缘留透明像素防串图。
- **配套代价**：Shader 化 UI 走自身渲染路径，与 UGUI 合批体系分开算账；`mesh.uv2 = null` 之类的顶点通道占用会直接影响 Batch 数（见 11 坑清单）；RectMask2D 下自写 Shader 要补 2DClipping。
- **判读**：改造前后各录一次「重建耗时 + DC」对照——收益应体现在 SendWill/BuildBatch 下降而 GPU 侧微涨；GPU 涨幅明显说明过屏面积失控，回头收粒径与覆盖。

## 11. 常见坑清单

按「症状 → 根因」速查：

**重建 / CPU**

- 动静态混在同一 Canvas：一个动画带动大范围重建 → 按更新频率拆 Canvas。
- 每帧写回相同 Color/数值 → 白白走脏标记，先去冗余更新。
- Animator 驱动 RectTransform.Scale：赋值即脏，每帧 SendWill。
- ScrollRect + Pixel Perfect：SendWill 持续高，暂关 Pixel Perfect。
- `PutGeometryJobFence` + `WaitingForJob` 成对且高：UI 在等子线程重建（Android 更明显），归因 UGUI 重建。
- 只查 SendWill 不查 BuildBatch：口径分不清则处置方向错（拆分 vs 控频）。

**显隐 / 隐藏**

- Scale=0 当隐藏：恢复时整块重建更贵。
- 以为移出屏能降 DC：CPU 仍提交，DC 不降。
- 以为禁用 Canvas 省内存：顶点仍计入共享 Mesh。
- SetActive 全链：OnEnable + 同帧重建连锁，「关界面便宜」是错觉。

**DrawCall / 合批**

- 单条文本超 300 顶点断动态合批；Outline/Shadow 顶点翻倍。
- `Image.sortingOrder` 被合批覆盖失效，层级要设在 Canvas 上。
- 高频改色用 Material Tint：每材质 +1 DC，应改顶点色。
- Mask 内 Image 直接赋材质失效；RectMask2D 下自写 Shader 忘补 2DClipping。
- FairyGUI 每 Image 挂 COLOR_FILTER 生成新材质。
- Shader 化实验时 `mesh.uv2 = null` 反而少一个 Batch——注意顶点通道占用。

**图集 / 内存**

- 两个 AB 各引同 Tag Sprite → 双份 Atlas 冗余。
- 图集已被 AB 管理又勾 Include in Build → 资源双份。
- ETC2 与 ETC1 混用 → 两套格式并存；Dither 命名漏写 → 静默不处理。
- 公共图集 AB 频繁 Load/Unload → 游离资源两份。
- UI 内存不释放五查：引用链未解（Destroyed 对象数持续上涨是预警）/ HideFlags 误标 / 图集所在 AB 未卸净 / RenderTexture 未 Release / 高频 byte[] 分配碎片。
- 两套中文字体各 +50MB：字体贴图未控套数。

**列表 / 文本**

- 虚拟列表头部增删后忘修 anchoredPosition → 跳变。
- NGUI/循环列表用 selectedIndex 定位 → 取模错位。
- 含 Text 的 Prefab 高频 Instantiate → 网格数组 GC 尖刺，改复用。
- TMP 出包丢描边/阴影 → shader_feature 关键字未收集。
- Editor 里 0GC 验证不过 → 先查调试代码块残留。