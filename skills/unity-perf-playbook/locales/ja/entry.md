---
name: unity-perf-playbook
description: 汎用 Unity 性能最適化プレイブック——特定の商用診断ツールに依存せず、ボトルネック判読の決定ツリー、レンダリング CPU/GPU・UI・メモリ・ロード・GC/スクリプト・アニメーション/物理・Jobs/DOTS・SIMD とキャッシュの各領域のメカニズムと最適化パターン、閾値リファレンス表、実機キャプチャと判読プロトコルを収録。Unity のカクつき・フレーム落下、フレームタイムスパイク、GC 確保とメモリリーク/増加、UI Rebuild コスト、ロード遅延、初回使用時の Shader hitch、サーマルスロットリング、デバイスティア別ベンチマーク、Cache Miss と SIMD ベクトル化作業、性能レビュー・最適化受け入れの依頼時に使用。Unreal/Godot などの他エンジン、純粋なアート側 Shader 制作、非性能系の機能開発には使わない。
---

# Unity 性能最適化汎用プレイブック

> **ロケール：日本語** · translated from `unity-perf-playbook` **v1.1.0** (EN source)。
> 本ファイルは言語エントリで、ルート `SKILL.md` の Language Routing 節からルーティングされる。内容・`references/` はミラー構成で、節番号・ファイル名・表の行数は EN source と一致し、本文の言語のみが異なる。

## Overview

**エンジン非依存**の性能最適化メソッド論：メカニズム・パターン・判読ルール・参照閾値のみで、個別プロジェクト事例を含まず、特定の商用診断ツールに紐付けない。すべての数値は**参照値**であり、使用前にプロジェクトのターゲットデバイスティア・品質レベル・Unity バージョンで必ず再検証すること（後述の「閾値規律」を参照）。

## 言語ルーティング

ユーザーの言語（または指定された設定）をロケールフォルダと照合し、存在する場合下記の EN 版**の代わりに**そのロケールの `entry.md` と `references/` を読み込む：

| 言語 | Locale dir |
|---|---|
| English / 言語不一致 | このファイル (default) |
| 简体中文 | `locales/zh/` |
| 日本語 | `locales/ja/`（本エントリ） |
| Español | `locales/es/` |
| Português (Brasil) | `locales/pt-BR/` |
| 한국어 | `locales/ko/` |

> **状態ノート**: 本エントリと `references/` の本文は完成済み（EN source からの翻訳）。

ロケール不変条件：ファイル集合・節番号・表の行数・相互参照（`xxx.md §N`）が同一で、本文の言語のみが異なる。技術用語——API 名、profiler marker、閾値——は全ロケールで英語のまま保持（リポジトリの `docs/glossary.md` 参照）。ロケールエントリが現行 `VERSION` より古い版を指す場合、内容が source より遅れている可能性があるため、重要であればレポートに注記する。

## 核心原則

- **まず再現、次に切り分け、最後は修正。** DrawCall 数、GC.Alloc、Update 回数、単一の profiler marker から直接 root cause を導かない。
- **観察・仮説・検証済み結論を分けて記録する。** 実測値なしに効果・メモリ削減・フレームレート改善を主張しない。プロジェクトが動かない場合は「実機未検証」と書く。
- **デフォルトは読み取り専用。** ユーザーが許可してからコードを修正。最小パッチで、ゲームプレイやアセット構成のついでリファクタはしない。
- **主要変数は一度に一つ。** デバイス・シーン・品質・ビルド種別・キャプチャ方法・温度状態を固定する。
- **ms と bytes を使う。** サンプル数、avg、p95/p99、peak、予算超過フレーム率を報告。FPS は目標予算への換算のみ。
- **CPU 待機 marker だけでは GPU ボトルネックを証明しない。** WaitForTargetFPS/Present/VSync は待機であり処理ではない。GPU 結論には GPU タイミングかベンダーのフレームキャプチャ証拠が必要。
- **参照閾値は事実ではない。** 閾値表は経験ベースの参照値。プロジェクトの baseline は自測で決める。
- **生証拠を残す。** 実際に読んだファイルパスと行番号、trace/スクリーンショット名、CSV パス、再現手順を示す。要約だけを見た資料を根拠にしない。
- **バージョンごとに検証。** Unity・SRP・Adaptive Performance・プラットフォーム・グラフィック API の挙動はバージョンで変わる。プロジェクトが実際に同梱する版のドキュメントとパッケージソースを優先。歴史ある記事は线索提供のみ。

## Iron Laws

以下はハード制限であり、「ユーザーが十分速いと感じた」「明らかにそれだ」「記事にも書いてある」では覆らない。**いずれか一条を破ればプロセス失敗**とみなし、レポートで明示的に認め、黙って回避しない。

1. **非同期 API はメインスレッドコストゼロではない。** ロード経路を download / disk / 展開 / デシリアライズ / `Awake`・`OnEnable` / 初回フレームレンダリングに分け、それぞれ個別に計測する。
2. **手動 `GC.Collect`、`UnloadUnusedAssets`、インポート設定の一括変更、グローバルなレンダリングパイプライン差し替えはデフォルトの修正ではない。** 個別の根拠付けと実測による副作用確認が必要。
3. **プール化でメモリリークを GC と引き換えしない。** 容量上限、取得/返却時のリセット、イベント購読解除、リソース参照、シーン遷移ポリシーを定義する。
4. **フレームタイムが改善してもゲームプレイが壊れていれば失敗。** 検証は機能・品質・メモリ・ロードの回帰を同時にカバー。サンプル不足やシーン不一致は「通過」ではなく「比較不能」とする。
5. **レポートの欠損項目は明示的に書く。** baseline・サンプル・実機データがなければ「不明/未検証」と書き、補完手順を示す。曖昧な言い回しでごまかさない。

## タスク契約

以下を記録する。欠損項目が次の一手を変える場合のみ追加質問し、さもすれば仮説を明記して読み取り専用分析を継続する。

- 症状と期待：慢性的な低 FPS、スパイク、ロード、メモリ、発熱、消費電力。目標フレームレート / メモリ予算。
- 環境：Unity とパッケージのバージョン、レンダリングパイプライン、プラットフォーム、デバイス、Development/Release、Editor/実機。
- 再現：シーン、操作経路、発生時点、必ず再現するか、コールドスタートかホットスタートか。
- 権限：読み取り専用分析、パッチ許可、サンプリングコード追加許可、CI 実行許可。
- 受け入れ：ユーザー体感の問題、性能予算、機能と品質の制約。

## ボトルネック判読決定ツリー

```
ユーザーが「カクつく/遅い/熱い」と報告
│
├─ 0. まず三つを確認：どのデバイスティア？どのシーン/操作で発生？
│     慢性的かスパイクか？ 再現できないなら最小再現ケースを固めてから
│     最適化の話に進まない。
│
├─ 1. baseline を採取（同シーンの通常フレーム vs 異常フレーム）
│     フレーム間隔 avg/p95/p99/peak + 予算超過フレーム率；
│     デバイス/品質/ビルド種別/温度状態を固定。
│
├─ 2. メインスレッド (CPU) が高い？
│     ├─ yes → self time でドリルダウン：スクリプト Update/イベント？UI rebuild？
│     │        ロード/IO？物理？
│     │        → 領域ルーティング：rendering(CPU) / ui / memory / loading /
│     │          anim / physics / scripts-gc / jobs-dots
│     └─ 待機系 marker が高い（WaitForTargetFPS / Present / Gfx.WaitForPresent）
│           → 処理ではなく待機。3 へ進み GPU 側を確認、または目標フレームレート/
│             VSync 設定をチェック。
│
├─ 3. GPU が高い？（GPU タイミングかベンダーのフレームキャプチャが必要——
│     CPU 待機から推測しない）
│     ├─ fragment/帯域_bound（Overdraw、透明レイヤー、ポストエフェクト、
│     │     高解像度 RT）→ rendering.md GPU 節
│     ├─ vertex bound（頂点数、スキニング、影のキャスター、重複 pass）
│     │     → rendering.md / anim.md / physics.md
│     └─ Clocks × 目標フレームレートがデバイス予算を超過
│           → cycles 予算でティア分けして対処（thresholds.md §2）
│
├─ 4. メモリ/ロード型（OOM、ピーク、ロード遅延、初回 hitch）
│     → memory.md / loading.md。GC スパイク/リーク → scripts-gc.md
│
├─ 5. 発熱/スロットリング型（遊び続けるほど遅くなる）
│     → profiling.md サーマル節：慢性的な高負荷 vs サーマルスロットリング；
│       動的品質ダウングレードは順序とヒステリシスが必要。
│
└─ 6. キャプチャ後の判読（計測 → 次の一手。ユーザーの主訴ではない）
      ├─ p99 が予算超過だが avg 正常 → スパイク型：scripts-gc.md GC 節
      │     + loading.md ウォームアップ節
      ├─ フレーム間隔が全体的に高い → 慢性的負荷型：2/3 へ戻り CPU か GPU 側をドリル
      ├─ GPU Clocks × 目標フレームレートがデバイス予算超過 → thresholds.md §2 の
      │     cycles ティア対処
      └─ 予算超過フレーム率は高いが avg/p95 正常 → 散発イベント型：
            タイムラインを揃え、単発コスト（ロード/GC/Shader コンパイル）を確認
```

判読の詳細、プラットフォーム間のメトリクス差異、計測の罠リスト：[profiling.md](references/profiling.md)。データが妙に感じられる場合は、まず Editor・Deep Profile・温度・ビルド種別・メトリクス定義という環境要因を除外してからボトルネックと断定する。上記分岐外の実際のサンプルは**フレームワーク外データ**として別途記録する——そのステップのルーティング判断には使わないが、納品結論に注記付きで残す。

## 納品結論

最適化作業後は以下の順序で納品する：

1. 一言の root cause 状態：確認済み / 高確度の仮説 / 候補のみ。
2. 最強のエビデンスとその影響範囲。
3. 実際の変更点と挙動リスク。
4. 同一条件の前後データ。データがなければ「未検証」と明記。
5. 次の最小一手——泛指の「最適化を続ける」ではなく。

## 領域ルーティング

| 症状/タスク | 先に読む | 続いて |
|---|---|---|
| メインスレッド CPU が高い、Update/スクリプトのホットスポット | [rendering.md](references/rendering.md) CPU 節 | [scripts-gc.md](references/scripts-gc.md) |
| GPU が高い、Fill Rate/帯域、Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) プラットフォームメトリクス |
| UI のカクつき、rebuild、アトラス、スクロールリスト | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) バッチング節 |
| メモリ増加、リーク、テクスチャ、ロードピーク | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) GC 節 |
| ロードが遅い、AB 分割、初回フレーム、ウォームアップ | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| GC Alloc が高い、Mono ヒープ、Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| 大規模同質計算、Job/Burst、IL2CPP バックエンド | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| アニメーションコスト、スキニング、多数のキャラクター | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) バッチングとインスタンシング |
| 物理コスト、クロス、乗り物、ネット同期 | [physics.md](references/physics.md) | — |
| 発熱、スロットリング、動的品質 | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| 閾値設定、ベンチマーク、受け入れ比較 | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| キャッシュフレンドリー設計：AoS/SoA、トラバーサル順、prefetch、SIMD 分岐発散とベクトル化 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 | [jobs-dots.md](references/jobs-dots.md) §3.1, §7 |
| テクスチャキャッシュ miss が高い、TextureArray の選定と失效モード、cache-miss ツール選定 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §2, §3 | [thresholds.md](references/thresholds.md) §10 L1 miss 閾値 |
| 球面調和：PRT/ライトプローブ/SH ライティング原理と EvaluateSH9 のベクトル化 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §4 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 SIMD 層 |

## 閾値規律

1. [thresholds.md](references/thresholds.md) のすべての数値は**経験ベースの参照値**——プロジェクトの事実でも、エンジンの保証でもない。
2. 閾値を引用する前に、プロジェクトの**ターゲットデバイスティア・品質レベル・Unity バージョン**で必ず再検証。ティア（low/mid/flagship）ごとに適用行が異なる。
3. 閾値は**仮説を生成し、チェック順序を決める**ためのもので、結論ではない。結論にはプロジェクト自身の計測が必要。
4. 受け入れ基準はプロジェクトの自測 baseline から決める：同一条件の前後比較で avg/p95/p99/peak + 機能と品質の回帰を確認し、平均値だけを見ない。

## リソース索引

> 相対パスは本ディレクトリ（`locales/ja/`）基準。

- `references/thresholds.md` — 領域横断の閾値リファレンス表（レンダリング CPU/GPU、UI、メモリ/ロード、GC/Mono/Lua、アニメーション、物理）。レポート判読レッドラインと CI ゲート定義、メトリクス重複排除の注記、L1 miss 補完を含み、各行に再検証要点付き
- `references/profiling.md` — 実機キャプチャプロトコル、プラットフォームメトリクス差異、計測の罠リスト、ボトルネック判読フロー、サーマルスロットリングと動的品質、受け入れ・CI ゲート
- `references/rendering.md` — レンダリング CPU/GPU：四分割分解、カリング体系と Impostor、バッチング vs インスタンシングのトレードオフ、SRP、Overdraw/透明/ポストエフェクト、GPU アーキテクチャと帯域、影とライティング
- `references/ui.md` — UGUI/FairyGUI/NGUI：rebuild メカニズム、Canvas 分割、アトラス、ScrollRect、Mask、テキスト
- `references/memory.md` — メモリメトリクスの分類、テクスチャメモリと圧縮フォーマット、オーディオメモリのトレードオフ、アセットのライフサイクルと参照カウント、オブジェクトプール、アセット監査
- `references/loading.md` — AssetBundle 分割と依存関係、設定テーブル戦略、ロードパイプライン分解と非同期、オープンワールドのメッシュストリーミング
- `references/scripts-gc.md` — GC/Mono/Lua：確保のホットスポット、リークパターン、ブリッジのオーバーヘッド、ffi/JIT、GC 走査の prefetch とバッチ化
- `references/jobs-dots.md` — Job/Burst/DOTS の実行モデルと決定前提条件、キャッシュフレンドリーなデータ配置、AoS/SoA の境界条件、IL2CPP/AOT エンジニアリング
- `references/anim.md` — アニメーションコストの構成、スキニングの patch レベル最適化と三つのアーキテクチャ路線（テクスチャスキニング/Instancing/DOTS）、Animator 状態機械、パーティクル
- `references/physics.md` — 物理コストの要因、キャッチアップ増幅、クロス/破壊/乗り物、物理×ネット同期
