# Unity Perf Playbook (Skill)

Engine-agnostic Unity performance optimization skill: mechanisms, interpretation rules, optimization patterns, and reference thresholds. No commercial diagnostics dependency — works with Unity Profiler, Frame Debugger, RenderDoc, Systrace/perfetto, Instruments, and vendor frame-capture tools.

## What it does

- Bottleneck-triage decision tree (CPU / GPU / memory / loading / thermal)
- 11 domain references: rendering, UI, memory, loading, scripts & GC, animation, physics, Jobs/DOTS, cache-miss & SIMD, profiling protocol, threshold tables (138 data rows, each with a re-validation note)
- On-device capture protocol, measurement pitfalls, acceptance & CI gates

## Languages

English (root, default) plus localized mirrors under `locales/`:

| Locale | Status | Source version |
|---|---|---|
| English | source | — |
| 简体中文 `locales/zh/` | available | v1.0.0 (verified in sync with v1.1.1) |
| 日本語 `locales/ja/` | available | v1.1.1 |
| Español `locales/es/` | available | v1.1.1 |
| Português (BR) `locales/pt-BR/` | available | v1.1.1 |
| 한국어 `locales/ko/` | available | v1.1.1 |

Language routing lives in the root `SKILL.md`. Locale mirrors keep identical file sets, section numbers, and table row counts; technical terms stay English in every locale.

## Permissions & requirements

- **Files:** read-only (this skill's `references/` and `locales/`; your project files when analyzing)
- **Terminal:** none required (host agent's own tools do the work)
- **Network:** none
- Any agent that can read SKILL.md and markdown files.

## Usage

- Conversational trigger: "my game stutters", "frame drops", "memory keeps growing", "slow loading"…
- Explicit: `/unity-perf-playbook`

## Install

Copy the whole `unity-perf-playbook/` folder into your agent's skills directory (see the repo README for the 20+ host directory matrix), or use the release `.zip` / `.skill` (byte-identical).

## License

MIT.