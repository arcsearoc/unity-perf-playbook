<p align="center">
  <img src="logo.png" alt="Unity Perf Playbook" width="128">
</p>

# Unity Perf Playbook

**Engine-agnostic Unity performance optimization Agent Skill** — mechanisms, interpretation rules, optimization patterns, and reference thresholds only. No project case studies, no commercial diagnostics dependency.

Tool-agnostic: pairs with Unity Profiler, Frame Debugger, RenderDoc, Systrace/perfetto, Instruments, and GPU vendor frame-capture tools.

**Agensi:** ICTBS [https://www.agensi.io/skills/unity-perf-playbook](https://www.agensi.io/skills/unity-perf-playbook)

Current version: **1.1.1** (see `VERSION`).

**Languages:** English (source) · 简体中文 · 日本語 · Español · Português (BR) · 한국어 — each locale is a full v1.1.0 translation under `skills/unity-perf-playbook/locales/`.

## Structure

| File | Contents |
|---|---|
| `skills/unity-perf-playbook/SKILL.md` | Entry: core principles, triage decision tree, language routing, domain routing table, threshold discipline |
| `skills/unity-perf-playbook/references/*.md` | 11 domain references (EN source) |
| `skills/unity-perf-playbook/locales/<lang>/` | Per-language mirrors (`entry.md` + `references/`) |

Reference domains: rendering (CPU/GPU) · UI (UGUI/FairyGUI/NGUI) · memory · loading · scripts & GC (Mono/Lua) · Jobs/DOTS · animation · physics · profiling protocol · cache-miss & SIMD · thresholds (138 data rows).

Release artifacts live in `dist/vX.Y.Z/` (gitignored): **two byte-identical files** — `unity-perf-playbook-X.Y.Z.zip` and the same bytes renamed `.skill` — attached as the two GitHub Release assets. Host directory matrix below.

## Usage

- Conversational: the agent routes on symptoms ("stuttering", "frame drops", "memory growth", "slow loading", "帮忙看性能"…).
- Explicit: `/unity-perf-playbook`.

## Install

The skill body is `skills/unity-perf-playbook/` — install it into your host's skills directory (symlink or copy). Unzip a release to get `unity-perf-playbook/` (SKILL.md + references/ + locales/ + LICENSE) and place **the whole directory**:

```bash
# User-level (Qoder, symlink — repo edits take effect immediately)
ln -s "$PWD/skills/unity-perf-playbook" ~/.qoder-cn/skills/unity-perf-playbook
```

| Tool | Global dir | Project dir | Notes |
|---|---|---|---|
| Generic (Codex/Cursor/Copilot/Gemini CLI/Antigravity & 28+ tools) | `~/.agents/skills/` | `.agents/skills/` | Default choice |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` | Also `npx skills add` |
| Codex CLI / App | `~/.agents/skills/` (some versions `~/.codex/skills/`) | `.agents/skills/` | `/skills` to list |
| Cursor | `~/.cursor/skills/` | `.cursor/skills/` | Plugin marketplace / GitHub install |
| VS Code + GitHub Copilot | personal skills dir | `.github/skills/` | `gh skill install` (preview) |
| Grok Build (xAI) | `~/.grok/skills/` | `.grok/skills/` | Also reads `~/.claude/`, `~/.cursor/`, `~/.agents/skills/` |
| Kimi Code CLI | `~/.kimi/skills/` | `.kimi/skills/` | Merges `~/.claude/`, `~/.codex/`, `~/.agents/skills/` |
| Qoder Desktop / CLI | `~/.qoder-cn/skills/` | `.qoder/skills/` | Accepts .zip or .skill |
| Trae / Trae SOLO | `~/.trae-cn/skills/` | `.trae/skills/` | **SOLO mode only**; zip import also works |
| CodeBuddy (IDE / CLI) | `~/.codebuddy/skills/` | `.codebuddy/skills/` | One-click from skill market |
| Comate | `~/.comate/skills/` | `.comate/skills/` (also `.agents/skills/`) | name must match folder name |
| MiniMax Code | `~/.agents/skills/` | `.minimax/skills/` | `/skills` in a new session to confirm |
| ZCode | `~/.zcode/skills/` | `.zcode/skills/` | Settings → Skills; `$skill-name` to invoke |
| WorkBuddy | `~/.workbuddy/skills/` | `.workbuddy/skills/` | Scanned at startup |
| OpenClaw | `~/.openclaw/skills/` | `<workspace>/skills/` | Publishable via ClawHub |
| Cindy | in-app SkillHub / settings | — | Shared across harnesses |
| T3 Code | no own dir | — | Skills follow the host agent dirs |
| Doubao (desktop) | upload folder/zip in Skills page | — | Needs YAML name/description |

`.skill` files are **byte-identical** to the generic zip (renamed); both are attached to Releases so hosts that insist on the `.skill` extension work without renaming.

## Discipline

- **Every number is an experience-based reference value**, not a project fact: re-validate against target device tier, quality, and Unity version; acceptance baselines come from the project's own measurements (see SKILL.md "Threshold Discipline").
- License: MIT (root `LICENSE` and the in-skill `LICENSE` are the same text).

---

简体中文版：[README.zh.md](README.zh.md)