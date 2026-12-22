<p align="center">
  <img src="logo.png" alt="Unity Perf Playbook" width="128">
</p>

# Unity Perf Playbook

**通用 Unity 性能优化 Agent Skill**——只含机制、判读规则、优化模式与参考阈值，不绑定具体项目案例与商业诊断工具。

工具无关：不依赖任何商业性能诊断服务，配套 Unity Profiler、Frame Debugger、RenderDoc、Systrace/perfetto、Instruments 与 GPU 厂商抓帧工具等通用工具链使用。

**Agensi 发布页：** ICTBS [https://www.agensi.io/skills/unity-perf-playbook](https://www.agensi.io/skills/unity-perf-playbook)

当前版本：**1.1.1**（见 `VERSION`）。

**语言**：English（源）· 简体中文 —— 更多语言规划中（ja / es / pt-br / ko）。英文版：[README](README.md)。

## 结构

| 文件 | 内容 |
|---|---|
| `skills/unity-perf-playbook/SKILL.md` | 入口：核心原则、瓶颈判读决策树、语言路由、分域路由表、阈值纪律 |
| `skills/unity-perf-playbook/references/*.md` | 11 个领域参考（EN 源） |
| `skills/unity-perf-playbook/locales/<lang>/` | 各语言镜像（`entry.md` + `references/`） |
| `references/rendering.md` | 渲染 CPU/GPU：合批与实例化取舍、GPU 架构与带宽、指标判读 |
| `references/ui.md` | UGUI/FairyGUI/NGUI：重建机制、Canvas 划分、图集、ScrollRect |
| `references/memory.md` | 内存指标口径、纹理内存与压缩格式、资源生命周期、对象池、资源审计 |
| `references/loading.md` | AssetBundle 拆包与依赖、配置表策略、加载链拆解与异步 |
| `references/scripts-gc.md` | GC/Mono/Lua：分配热点、泄漏模式、跨界开销、ffi |
| `references/anim.md` | 动画开销构成、蒙皮三条路线、Animator 状态机、粒子 |
| `references/physics.md` | 物理开销因子、追帧放大、布料/破坏/载具 |
| `references/profiling.md` | 真机采集协议、平台口径、测量陷阱、判读流程、发热降频与动态画质、验收门禁 |
| `references/jobs-dots.md` | Job/Burst/DOTS 执行模型与决策前置、数据组织缓存友好性、AoS/SoA 边界、IL2CPP/AOT 工程面 |
| `references/cache-miss-and-simd.md` | SIMD 优化模式、TextureArray 失效机制、Cache Miss 工具选型、球谐函数与 EvaluateSH9 向量化 |
| `references/thresholds.md` | 跨领域阈值红线参考表（138 数据行，每条含复核要点） |

发布产物在 `dist/vX.Y.Z/`（由 .gitignore 排除）：目录里**只放两个同哈希文件**——`unity-perf-playbook-X.Y.Z.zip` 与改后缀的 `.skill`，即 GitHub Release 的两个资产。平台目录对照表见下方「安装」。

## 使用

- 对话触发：用户说「很卡」「掉帧」「内存上涨」「加载慢」「帮忙看性能」时自动路由。
- 显式调用：`/unity-perf-playbook`。

## 安装

技能本体在 `skills/unity-perf-playbook/`（含 `locales/` 多语言镜像），安装到宿主 App 的技能目录即可（symlink 保活或复制均可）。Release 包解压后得到 `unity-perf-playbook/` 目录（SKILL.md + references/ + LICENSE），**整个目录**放进对应位置，重启工具或新开会话生效：

```bash
# 用户级（Qoder，symlink——仓库内编辑即时生效）
ln -s "$PWD/skills/unity-perf-playbook" ~/.qoder-cn/skills/unity-perf-playbook
```

| 工具 | 全局目录 | 项目目录 | 备注 |
|---|---|---|---|
| 通用（Codex/Cursor/Copilot/Gemini CLI/Antigravity 等 28+ 工具共读） | `~/.agents/skills/` | `.agents/skills/` | 通用首选 |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` | 也可 `npx skills add` 分发 |
| Codex CLI / App | `~/.agents/skills/`（部分版本 `~/.codex/skills/`） | `.agents/skills/` | `/skills` 查看已装 |
| Cursor | `~/.cursor/skills/` | `.cursor/skills/` | 支持插件市场/GitHub 安装 |
| VS Code + GitHub Copilot | 个人级技能目录 | `.github/skills/` | `gh skill install`（预览） |
| Grok Build（xAI） | `~/.grok/skills/` | `.grok/skills/` | 也读 `~/.claude/`、`~/.cursor/`、`~/.agents/skills/`；`/create-skill` 或装插件 |
| Kimi Code CLI（月之暗面） | `~/.kimi/skills/` | `.kimi/skills/` | 也合并 `~/.claude/`、`~/.codex/`、`~/.agents/skills/`；同名 kimi 目录优先；支持扁平单 .md |
| Qoder Desktop / CLI | `~/.qoder-cn/skills/` | `.qoder/skills/` | 安装接受 .zip 或 .skill |
| Trae / Trae SOLO | `~/.trae-cn/skills/` | `.trae/skills/` | **仅 SOLO 模式生效**；也可 zip 导入 |
| CodeBuddy（IDE / CLI） | `~/.codebuddy/skills/` | `.codebuddy/skills/` | 技能市场一键安装 |
| Comate 文心快码 | `~/.comate/skills/` | `.comate/skills/`（也读 `.agents/skills/`） | name 须与文件夹名一致 |
| MiniMax Code（MiniMax） | `~/.agents/skills/`（也读 `~/.claude/`、`~/.codex/skills/`） | `.minimax/skills/`（或 `.claude/`、`.agents/skills/`） | 新会话 `/skills` 确认；也可走插件市场 |
| ZCode（智谱） | `~/.zcode/skills/` | `.zcode/skills/` | 也读 `.agents/skills/`；「设置 → 技能」新建/导入，`$技能名` 手动指定 |
| WorkBuddy（腾讯办公） | `~/.workbuddy/skills/` | `.workbuddy/skills/` | 启动时扫描，需新开会话 |
| OpenClaw | `~/.openclaw/skills/` | `<workspace>/skills/` | 可经 ClawHub 发布 |
| Cindy（心动，开源） | 无手动目录——应用内 SkillHub / 设置管理 | — | 技能跨 harness 共享；公开文档未给本地目录路径 |
| T3 Code（pingdotgg，开源） | 无自有目录 | — | Agent 控制台，接管 Claude Code/Codex/Grok Build 等，技能随宿主 agent 目录生效 |
| 豆包工作 / 电脑版 | 无目录——「技能」页上传文件夹或 zip | — | 需 SKILL.md 带 YAML name/description |

`.skill` 文件与 generic zip **字节相同**（zip 改后缀，压缩方式 store/deflate 均可，打包时不限定），供死认 `.skill` 扩展名的宿主使用；Release 两种都挂，免改名。

## 使用纪律

- **所有数字都是经验参考值**，不是项目事实：引用前必须按目标设备档位、画质与 Unity 版本复核；验收基线由项目自测确定（见 SKILL.md「阈值纪律」）。
- 许可：MIT（根 `LICENSE` 与技能内 `LICENSE` 同文本）。
---

English version: [README.md](README.md)
