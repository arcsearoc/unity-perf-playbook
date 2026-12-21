# Unity Perf Playbook — 多语言化计划（定稿）

> 状态：**已拍板，执行中** · 基线版本 v1.0.0 → 目标 **v1.1.0**
> 本文档是 P0–P5 的验收基准。改动决策先改本文档，再动代码。

---

## 1. 决策记录（P0，已定）

| 决策点 | 定稿 |
|---|---|
| 布局 | **方案 A：单技能 + `locales/<lang>/` 子目录**；locale 入口命名 `entry.md`（消除宿主递归扫描把 locale SKILL.md 注册成独立技能的歧义） |
| 源语言 | **English**：根 `SKILL.md` + `references/*.md` 为唯一事实源 |
| Locale | **ZH / JA / ES / PT-BR / KO** —— 累计覆盖 ~90% Unity 开发者（EN 50% + ZH 17% + JA 8% + ES 5% + PT-BR 5% + KO 4% ≈ 89%） |
| 排除项 | DE/FR/RU：英语流利率高、Agensi 无先例、边际成本高；写入 roadmap 按反馈扩 |
| 定价 | **Free**（Agensi + GitHub 同源同包；free 是漏斗顶端：声誉 → 未来垂直深度包/Bundle 变现） |
| 发布 | 双挂牌：GitHub Release（免费通道）+ Agensi listing（free 提交，无需 payout 配置），同一 zip 构建产物 |
| 版本纪律 | 每个 locale entry 头部标注 `translated from vX.Y.Z`；EN 源修订后 locale 标 stale，发布时逐 locale 刷新 |
| 工具链 | `tools/qa.py`（parity/xref/stale/zip 检查）+ `tools/build.sh`（构建 + 自动 QA） |

### 平台背景（Agensi 调研结论摘要）

- 交付模型 = **远程 progressive disclosure**：买家 agent 经 Agensi MCP 连接；frontmatter `description` 是常驻路由层，正文按需经 MCP 加载，**不落盘、不可导出**。
- 因此：**发现层（被搜到）全靠英文 listing 元数据**；locale 的价值 = agent 用母语讨论性能的回答质量 + 免费池里的差异化曝光。根 description 保持英文精品触发词，不塞外语。
- Format 硬约束：`name` = 文件夹名（`unity-perf-playbook`）；zip 单顶层文件夹；无符号链接/二进制/`.DS_Store`；skill 内建议带 `README.md`；8 点安全扫描（我们是纯 md、无网络 → 满分画像）。
- 全站扫描（2,945 个 listing）：非英文内容 ~2–3%，且全是"母语场景原生创作"而非翻译品；游戏类目零多语言先例 → **"Unity 性能 + 6 语言"是空白赛道组合**。

---

## 2. 目录结构（目标态）

```
unity-perf-playbook/                  # 仓库
├── README.md                         # 仓库主页（EN 为主，链接各语言）
├── README.zh.md                      # 仓库中文页
├── VERSION                           # 1.1.0
├── docs/i18n-plan.md                 # 本文档
├── dist/                             # gitignore，构建产物（zip + .skill 同哈希）
└── skills/unity-perf-playbook/       # 技能本体（= zip 内唯一顶层文件夹）
    ├── SKILL.md                      # EN 源 + frontmatter + Language Routing 节
    ├── README.md                     # 平台要求：用途/权限/语言列表/版本
    ├── LICENSE
    ├── references/*.md               # EN 源 ×11
    ├── locales/
    │   ├── zh/
    │   │   ├── entry.md              # 中文入口（现 SKILL.md 内容 + 源版本标注）
    │   │   └── references/*.md       # ×11 镜像，节号/表行数与源一致
    │   ├── ja/ … es/ … pt-br/ … ko/  # 同构
    └── （scripts/ 暂不需要）
```

根 `SKILL.md` 新增 **Language Routing** 节（定稿文案见 P1）：显式映射表 zh/ja/es/pt-br/ko，未匹配 → English 默认；声明各 locale 节号/文件名/表行数一致、技术术语全语言英文。

---

## 3. 翻译纪律（写进 locales 约定，QA 脚本兜底）

1. **结构同构**：节号（`## 1.` / `## ①`）、标题层级、文件集合、表格行数与 EN 源逐一对应。跨文件引用统一为 `xxx.md §N` 形式（中文版现有「2 节」「1、3 节」写法在 P1 顺手规范化）。
2. **术语政策**：API 名、Profiler marker、管线/包名（DrawCall、SRP Batcher、IL2CPP、AssetBundle…）**所有语言保持英文原文** = "不翻译清单"，进核心 glossary（~70 词）。领域词按语言惯例处理：JA 片假名+括注英文；KO 惯例写法（如 드루콜 (DrawCall)）；ES/PT-BR 判读动词类术语各配 ~30 词对照表。
3. **数字纪律**：thresholds.md 只翻表头与「性质/复核要点」类描述列，**数字列逐行不动**；单位、样本量、预算值全语言一致。
4. **触发词本地化**：各 locale entry 的 frontmatter description 用该语言触发词（zh 现成；ja「かくつき/コマ落ち」；es「tirones/tirones de frames」；ko「튕김/프레임 드랍」…），根 SKILL.md 保持英文触发词 + "Do not use when" 负触发（Agensi description 规范）。
5. **源版本标注**：entry.md 头部 `> translated from unity-perf-playbook vX.Y.Z (EN source)`；QA 脚本比对 EN 源 VERSION 报 stale。
6. **ES 与 PT-BR 同语族**：同波翻译、互校。

---

## 4. 执行计划

### P1 结构迁移（机械操作）✅ 已完成（2025-12-21）

- [x] `git mv` 现有中文 SKILL.md + references → `locales/zh/`（SKILL.md → entry.md，头部加源版本标注 v1.0.0）
- [x] 根 `SKILL.md` 新建为 EN 源骨架：frontmatter（EN 触发词 + 负触发）、Language Routing 节、全部结构性章节（决策树/路由表/阈值纪律/资源索引）已译，prose 章节 P2 逐文件替换
- [x] 交叉引用规范化：全仓 `xx.md N 节` → `xx.md §N`（含 §①/§② 圈号节、§误区 2）
- [x] skill 内 `README.md` 新建（EN：用途/语言状态表/权限声明/安装）
- [x] 仓库 README 拆 EN 主 + `README.zh.md`（git mv 历史保留）
- [x] `docs/glossary.md` 不翻译清单落盘
- [x] `tools/qa.py` + `tools/build.sh` 落盘（P3 提前）
- [x] VERSION → 1.1.0；构建产物 zip+.skill 同哈希，QA 通过（仅 1 个预期 stale 警告：zh 基于 v1.0.0）

### P2 英文源（关键路径，阻塞全部翻译波次）✅ 已完成

- [x] **先人工定调 `SKILL.md` 一篇**（风格基准：语气、术语处理、触发词写法），审过后铺开
- [x] 11 个 references zh→en 重写，可分片并行（子代理）
- [x] 核心 glossary（~70 词不翻译清单）随 P2 产出：`docs/glossary.md`

### P3 QA 基建（`scripts/` 或仓库根 `tools/`）✅ 已完成

校验脚本（发布前必跑）：

- [x] 交叉引用可解析：每个 `xxx.md §N` 指向存在的文件与节
- [x] 一致性：各 locale 与源的文件集合、每文件标题数、表格行数一致（`tools/check-translation.py`，locale-aware）
- [x] stale 检测：locale 标注版本 vs 当前 VERSION
- [x] **Agensi zip 检查器**：单顶层文件夹、SKILL.md 在文件夹根、无 `.DS_Store`/隐藏文件、无二进制、frontmatter YAML 合法、name=文件夹名（`tools/qa.py`）

### P4 翻译波次（每波 = 分片翻译 + 母语审校 + P3 跑通）✅ 已完成

1. [x] **ZH** 回迁校对（P1 已迁入，EN 源就位后对照刷新一遍术语与 §N 引用）
2. [x] **JA**
3. [x] **ES + PT-BR**（同波互校）
4. [x] **KO**

### P5 发布（双挂牌）

- [x] Agensi 提交物料：`docs/agensi-listing.md`（标题/tagline/tags/try-asking×3/permissions/About 文案/提交后动作）
- [x] 仓库 README 语言行更新（5 locale 全量状态）
- [x] GitHub：v1.1.0 tag + Release（zip + .skill 同哈希 688,040B，构建脚本排除 .DS_Store）→ https://github.com/arcsearoc/unity-perf-playbook/releases/tag/v1.1.0
- [ ] Agensi 实际提交（复制 `docs/agensi-listing.md` 物料 → 上传 `dist/v1.1.0/unity-perf-playbook-1.1.0.zip` → 回复平台联系人）
- [ ] 后续变现路线（不在本版）：垂直深度包 / Bundle，复用 glossary 与 QA 脚本

---

## 5. Roadmap（本版不做）

- DE / FR locale：按 Agensi 安装数据与社区反馈决定
- Locale 更新工作流自动化（EN 源 diff → 各 locale stale 报告）
- 付费垂直包：微信小游戏/主机平台/VR 性能包（free 版建声誉后）

## 6. 风险与兜底

| 风险 | 兜底 |
|---|---|
| EN 源后续修订、locale 漂移 | 源版本标注 + P3 stale 检测 + 发布时刷新 |
| 机翻丢语气（阈值表/判读规则高密度） | 每波保留一轮母语审校 |
| 嵌套入口宿主兼容 | 已用 `entry.md` 命名规避；P3 后 2–3 宿主实测 |
| §N 引用断链 | P3 脚本兜底 |
| zip 打包混入 .DS_Store | 构建命令固定 `-x "*.DS_Store"`，P3 检查器复核 |