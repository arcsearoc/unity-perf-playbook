# Unity UI 性能最適化プレイブック

本プレイブックはモバイル Unity プロジェクトを対象とし、UGUI / NGUI / FairyGUI 共通の性能問題をカバーする。すべての閾値は経験参照値——採用前にプロジェクトのターゲットデバイスティア（高/中/低端）で必ず再検証。

## 1. UI 性能指標と参照閾値

UI 性能に単一のレッドラインはない——基準別のグループで読む。以下の数値は経験参照で、**プロジェクトのデバイスティア（高/中/低端）での実測再検証が必须**、それからプロジェクト基準になる。

### 1.1 CPU / DrawCall

| 指標 | 参照値 | 説明 |
|---|---|---|
| UI DrawCall（画面切替瞬間ピーク） | < 40（レッドライン） | モバイル実測の経験値 |
| UI DrawCall（単一画面定常目標） | 20–30 | 30 以内なら通常 UI レンダリングは 3ms 内に収まる |
| シーン総 DrawCall | 0–200 参照のみ（低端機主体範囲 0–150） | ボトルネック種類と強く相関、安全値ではない |
| UI CPU 時間（SendWillRenderCanvases + BuildBatch 等） | 0–5ms 推奨 | モバイル実測範囲。低端機は別途上限要 |
| UI Culling 占有率 | 10%–20% | 異常に高い → UI 階層深度と要素総数を確認 |

**DC 基準メモ**：ツール間比較では Frame Debugger / エンジン Batch 統計を優先。Unity Profiler の DrawCall カウントは glDrawElements 呼び出し数に近似し、Batch 基準へ直接換算不能。過剰 DrawCall の特定時は CanvasBatchIntermediateRenderer.RenderSubBatch の分割様子を見る。

### 1.2 メモリ規模

| 指標 | 参照値 | 説明 |
|---|---|---|
| UGUI ヒープメモリ（UI モジュール） | ≤ 3MB | モバイル実測の健全サンプル ~1.3MB 規模 |
| NGUI ヒープメモリ | 合計 ≤ 30MB（20MB を目標） | 試験期累计確保基準。NGUI メッシュバッファは元々大きい。約一段緩和 |
| フォントテクスチャメモリ | < 10MB | 反例：中国語フォント 2 套が各 +50MB。アート文字/インパクト文字の専用フォントアトラスを避ける |

### 1.3 構造アンカー

- Canvas 毎の頂点数：**< 1000 は分割不要**（通常の機能パネル級）；**2000+ は分割要**（複雑な多ページパネル級）。プロジェクトの典型パネルで実測校正。
- テキスト要素毎の頂点：**> 300 で動的バッチング破断**（Outline/Shadow が頂点を倍増。実測 2→7 DC の劣化事例）。

**判読原則**：すべての閾値は「特定 → Profiler 確認 → フレーム級帰属」の出発点にすぎず、最終判定は実機計測へ戻る。

## 2. Rebuild メカニズム：Rebuild と Dirty フラグ

UGUI の rebuild コストは観察基準も対処も異なる二段階に分かれる：

- **Rebuild 段階**（`Canvas.SendWillRenderCanvases`）：UI 要素単位。Color・幅/高さ・Alpha・Enable・scale の変更すべてがトリガーし、全 Canvas 要素の Transform 状態も副作用としてリフレッシュ。**純粋な移動は SendWill をトリガーしない。**
- **Rebatch 段階**（`Canvas.BuildBatch`）：Canvas 単位。**いかなる要素変化（位置移動含む）**が Canvas 全体のメッシュ再合并をトリガーし、サブスレッド時代は SortJob/GeometryJob も同伴。

特定法：Profiler で Canvas.BuildBatch を選択すると右側に本フレーム Rebatch された Canvas 一覧が見えるが、*誰が原因か*は不 Visible——静的/動的分離で範囲を絞る。

### 核心概念

1. **メッシュ更新 ≠ メッシュ再構築**：単一要素の頂点属性書き換えは安い。Canvas 全体のメッシュ再合并は高い。
2. **完全静的な UI も毎フレーム DrawCall を submission する**——DC は submission 基準で、「変化時のみ発生」ではない。これが静的/動的分離の理論基盤。
3. **Rebuild コストは非線形**：Panel 内メッシュの増大とともに rebuild 時間が超線形に上昇——Canvas 毎の要素規模の制御が第一レバー。
4. **サブスレッド rebuild 待ちの特徴**：`PutGeometryJobFence` + `WaitingForJob` のペア出现 & 時間高 → UI がサブスレッド rebuild 待ち（Android で明著）。ペア占有率 > 80% は基本的に UGUI rebuild へ帰属可能。

### よくある dirty フラグの罠

- **Animator 駆動の RectTransform.Scale は代入で dirty**：毎フレーム SendWill をトリガー。Scale=0 式「偽隠し」は rebuild を節約せず逆に高くつく（§4 参照）——唯一の出口は Animator または GameObject 全体の停止。
- **同一値の書き戻し**：毎フレーム同じ Color/値をコンポーネントへ書き戻しても dirty フラグ経路を通る——まず冗長更新を除去。
- **ScrollRect.LateUpdate** は EnsureLayoutHasRebuilt 経由で SendWill を早期トリガー——スクロール画面の rebuild が高いときはまずここ。

### NGUI 対応

NGUI は四関数で rebuild を担う：`UIPanel.LateUpdate`（状態更新 + メッシュ再構築 + DC 合并、主役）、`UICamera.Update`（クリック検出時）、`UIRect.Update`（アンカー OnUpdate モード）、`UIRect.Start`（インスタンス化時）。**CreateVBO 時間が高い = NGUI rebuild 信号**。非 UI の TextMesh rebuild も CreateVBO に現れる。

## 3. Canvas 分割と静的/動的分離

静的/動的分離は UGUI 最適化の第一法則（前提：Unity 5.2+）。ただしまず、何を管轄し何を管轄しないかを明確に。

### 分割が管轄するもの：BuildBatch であって Rebuild ではない

- 静的/動的分離の標的は **BuildBatch（Rebatch 段階）**：動的要素が変化するとき、同一 Canvas の要素のみがメッシュを再合并する——動的要素を隔離すれば爆発半径が縮小。
- **SendWillRenderCanvases 内の UV/レイアウト再計算は分割で救われない**——更新頻度制御のみが有効（スロットリング・冗長書き込み除去）。
- **メッシュ非線形**：単一 Canvas 内メッシュの増大とともに rebuild 時間が超線形に上昇——Canvas 毎の要素規模制御が分割の第一動機（アンカー §1.3：頂点 < 1000 分割不要、2000+ 分割）。

### 分割原則

- Batch は Canvas 単位で、マテリアル + レンダー順に再整列。複雑な画面（多タブ・多サブパネル）は自前 Canvas。
- **更新頻度でさらに分割**：高頻度要素（カウントダウン・HP バー・アニメ駆動部品）を独立 Canvas へ、静的要素を巻き込まない。
- **過剰細分化しない**：過剰分割 → DC 上昇 + Canvas 跨ぎオクルージョン管理難化。微小動的要素が多いときの最終解はしばしば shader 駆動 UI（GPU/頂点側計算と CPU rebuild の交換——常に得とは限らず、まずボトルネックが rebuild 側か確認）。
- 分割は必要な要素のみ范围。3D オブジェクトと UI レイヤが穿插するときは、`Image.sortingOrder` が UGUI バッチングで上書きされる点に注意——Canvas を分割して Canvas 側に sortingOrder を設定。

### 動的要素の爆発半径の特定

- 静的/動的混在時、いずれかの動的要素変化 → Canvas 全体 Rebatch。
- Profiler で `Canvas.BuildBatch` を選択して本フレーム Rebatch Canvas 一覧を見る。SceneView ワイヤフレームモード + Profiler UI パネルを併用して Canvas 毎・Batch 毎の頂点数を確認し、Canvas 単位で range を絞る。

### 頂点カラー vs TintColor（高頻度 recolour のトレードオフペア）

| Recolour 方式 | Rebuild コスト | DrawCall コスト |
|---|---|---|
| `Image.color`（頂点カラー） | Rebuild をトリガー | 追加 DC なし |
| `Material` Tint Color | Rebuild なし | マテリアル毎 +1 DC |

高頻度変化 → 頂点カラー。低頻度の大アイコンは Tint 可。

### 付属細目

- `EventSystem.Update` コスト = イベントトリガー + イベント検出の二部分。検出は子 Canvas に専用 GraphicRaycaster を付け raycast 探索を絞り、非操作要素は Raycast Target をクリア。
- ScrollRect + Pixel Perfect 同時オン → OnDimensionChanged が SendWill を常時高値に（詳細 §7）。
- 静的/動的分離の五法則：Unity ≥ 5.2 / 静動を別 Canvas かつ更新頻度で further 分割 / Canvas 毎の要素数の厳格制御 / RectMask2D 優先 / テクスチャの引き締め。

## 4. 表示/非表示戦略のスペクトル

画面/要素の隠し方に無料設定はない——最安から完全までスペクトル：**SetActive →画面外移動 → Canvas 無効化 → Layer/Culling Mask 隠蔽 → 専用 Canvas + Culling Layer のフル方式**。切替頻度と要素規模でティアを選ぶ。

| ティア | 方式 | 説明 |
|---|---|---|
| 最安（幻想） | `SetActive(false)` | 非表示時：全子要素の OnDisable + 同一フレーム rebuild チェーン。表示時：チェーン逆走——「隠すのは安い」は幻想 |
| 画面外移動 | RectTransform を viewport 外へ | 移動は SendWill をトリガーしないが Rebatch はする。しかも **DC が下がるとは限らない**——CPU は submission 継続、GPU 側は区別しない |
| Canvas 無効化 | Canvas レンダリング停止 | レンダリングは節約するが Profiler から不 Visible になり、頂点は共有メッシュに算入されたまま——**メモリは帳簿に残る** |
| Layer 隠蔽 | Culling Mask 切替 | 専用 Canvas と組み合わせて初めて有効 |
| フル方式 | 専用 Canvas + Culling Layer 隠蔽 + GraphicRaycaster 停止 + Animator/Tween の明示停止 | 非表示後に SendWill/BuildBatch が真に低下 |

### Scale=0 の反例

「Scale 0 化で隠す」は効かない：頂点消去 → 再表示時に全ブロック rebuild で常時表示より高くつく。しかも Scale が Animator 駆動なら代入が毎フレーム dirty → SendWill 毎フレームでさらに悪化。唯一の出口は Animator または GameObject 全体の停止。

### 判定基準

- 隠蔽戦略が正しかったかの確認：切替後 `SendWillRenderCanvases` / `BuildBatch` の低下を見る。
- プーリング UI は真に SetActive 非表示 or Layer 切替して初めて負荷を落とす。Canvas 無効化だけではメモリは節約されない。
- 画面外移動は高頻度切替の少数の画面にのみ適合（定常コストは残る）。

### NGUI 側の差異

- Panel は NGUI の rebuild 単位：単独 UIPanel の移動では rebuild しないため「移動で隠す」が成立。
- 隠蔽は UIPanel 粒度（子要素の Layer は実行時に Panel へ強制追従）で、画面外移動と併せて「Panel の Layer 入替」となる。
- ただし `UIPanel.LateUpdate` の定常コストは残る——再び、高頻度切替画面のみ。

## 5. アトラスとテクスチャフォーマット

### SpritePacker の殻メカニズム

- **Sprite は殻。アトラスが包に入る**：同一 Packing Tag を参照する Sprite を持つ 2 つの AssetBundle → 各自が独自アトラスを build する（AB 冗長化的主因之一）。冗長化防止則：同一 Packing Tag のソーステクスチャは同一 AB 名へ。
- 同一 Packing Tag の sprite 同士のみ pack される。Packer Mode が合并時期を決定（pack 時合并 / Editor ランタイム合并）。
- **Include in Build のセマンティクス**：チェックするとアトラスはアプリ包へ（AB ではなく）。アトラスが既に AB 管理なら **チェックしない**——さもないとアセットが二重存在。
- SpriteAtlas の late bind：Include in Build のチェックは手動 bind を除去するが、Bundle 冗長化問題と対になる。`atlasRequested` コールバックで非同期 bind 可。
- 少数 sprite しか使わない画面は単独テクスチャを直接使用可（アトラス不要）。多数の sprite が画面共有のときのみの convention 分割。

### 分割とサイズ convention

1. アトラスは正方形 & 2 べき乗サイズ必须（PVRTC 硬要件、下記参照）。
2. ETC2 と ETC1 を混在させない（混在すると透明/不透明で二フォーマット併存）。
3. 画像命名の標準化。企画が設定表でアトラス帰属を割り当て、アーティストが気にしなくてよいように。
4. 常用アトラス + 機能別アトラスの階層。画面はアトラス参照 index を保持。使用範囲を制限。
5. サイズ階層：常駐汎用 2048/4096。機能別 ≤ 1024。1024 が 3 枚溜まってから 2048 へ昇格。
6. 小サイズ sprite の動的アトラス投入のコスパ：20+ DC を消して初めて元。10 未満は無理（10–20 は判断グレーゾーン）。
7. MeshType：**Full Rect**（Tight の輪郭検出は追加メモリ potentially）。Clamp サンプル + アトラス縁の透明パディングピクセルで bleed 防止。

### テクスチャフォーマット決定チェーン

- **iOS PVRTC**：正方形 + 2 べき乗必须。透明歪みが悪いのはデコード側の問題 → Alpha チャンネル分割可（ランタイムで独立 alpha アトラス読み込み、または pack 前処理で Sprite.alphaTexture 書き込み——後者はプラットフォーム横断で整合し推奨）。PVRTC RGB と RGBA はメモリ同一——チャンネル分割はデコード品質と歪みの交換。両側を「歪み vs メモリ」として計上。
- **Android**：ETC1 は alpha なし。透明画像は 2×ETC1（RGB + Alpha 分離）≈ RGBA32 の 1/4。デバイスに ETC2 無ければ RGBA32 フォールバック（約 4 倍）。ASTC は GLES 3.2 必须、旧機は ETC2 フォールバック。
- **Dither565 縮小**：Floyd–Steinberg 誤差拡散で 32bit → RGB565、ほぼ不可視の歪み。パイプラインはファイル名 convention でトリガーされる後処理で、**命名漏れ = 黙ってスキップ**。仕上げに RGB565 圧縮。
- **検証基準**：圧縮プレビューパネルの最終フォーマット表示を信頼（インポート設定ではない）。Unity バージョン別の圧縮ツールチェーンにフォールバックの罠あり。
- ビットマップフォントの AB が Atlas を参照すると冗長化——AssetBundleName の明示設定で是正。

## 6. テキストとフォント

テキストは UI の三点hotspot 之一（CPU・GC・メモリの各コスト）。

### GC：インスタンス化チェーンとリフレッシュチェーン

- **OnEnable メッシュ配列**：Text を含む Prefab のインスタンス化は往々テキストメッシュ配列確保で GC をピークさせる——高頻度生成はプール / SetActive 再利用で Instantiate を避ける。
- **ゼロ GC リフレッシュチェーン**：確保源三つ = 文字列連結 / 数値→文字列 / フォーマットboxing。TMP の `SetText(StringBuilder / char[] / 数値オーバーロード)` で文字列を回避し、フォーマットロジックを再構築して再利用可能バッファへ直接書き込む。注意：**Editor がデバッグコードブロックの確保を often 残す**——ゼロ GC は実機で判定。
- リフレッシュ原則：表示値が実際に変化したときのみ更新——まず冗長な同一値書き戻しを除去。

### メモリ：FontTexture の膨張

- 単一テキストメッシュキャッシュに > 2s（`Font.CacheFontForText`）= FontTexture 膨張が進行中。
- フォントセット多数 & ワイドなグリフ網羅 → フォントテクスチャ膨張。中国語フォント 2 套 +50MB 各が実測反例、目標 < 10MB（§1.2 参照）。アート/インパクト文字の専用フォントアトラス回避——ベイク画像を優先。
- NGUI フォント破損の二原因：一度に多すぎる文字の展開（当初から大きな FontTexture）とマルチスレッドレンダリングとの衝突。

### 頂点とエフェクト

- **単一テキスト要素 300 頂点超で動的バッチング破断**。Outline/Shadow は頂点倍増（実測 2 → 7 DC 劣化）。
- 輪郭線ダウングレード四步：必要性確認 → ベイク済み輪郭の静的フォントへ → 更新頻度低下 → 低端機では Shadow へ差替。
- **TMP バリアント喪失**：ビルドで輪郭/影が欠けるのは uncollected の shader_feature keyword が通常原因——Always Included Shaders へ追加 or IPreprocessShaders で収集。
- 太字の真実：動的フォントの太字 = 不足グリフの引き伸ばし再現。真の太字は太字ウェイトの同梱が要る。
- 模糊化の二原因：未整列ピクセル/テクスチャスケーリングと、Canvas Scaler の全体スケーリングによる動的フォントの非整数サンプル強制。

### 画像テキストと HUD テキスト

- 大タイトル/インパクト文字の規模 → **画像テキスト**：言語/コンテンツ別に画像をレンダリング、言語別 Textures でバリアント読み込み。設計 convention で画像テキストはアトラス外。
- ワールド Space TextMesh の名前のりが名称毎 1 DC を消費 → 画面座標を計算して HUD Canvas へ収め統一レンダリング。

## 7. ScrollRect と仮想リスト

### Jank の三源

1. **単一フレーム内の移動要素が多い** → Canvas 全体 Rebatch。
2. **Pixel Perfect** → OnDimensionChanged が SendWill を常時高値に。
3. **Mask** → 要素毎の stencil DC（RectMask2D へ、§8 参照）。

### 再利用（仮想リスト）の要点

- 正確な cell サイズが核心：ContentSizeFitter/LayoutElement は padding を含め必须——不正確なサイズは jitter / jump を招く。
- 可視範囲 + バッファ閾値で entry の追加/除去。**先頭挿入/除去後は content.anchoredPosition を補正し jump を防止**。
- オブジェクトプール + index コールバックでのデータ/選択状態リフレッシュ。極端時は追加/除去後に `Canvas.ForceUpdateCanvases()` 呼び出し。
- Canvas rebuild 途中で要素プロパティを書き換えない。
- 再試験点：初回 open 時間・連続スクロール中フレーム時間 p95・毎フレーム確保。高速スクロール戻し・タップ選択・動的挿入除去下の位置安定性。

### 時間のアンカー

Cell が Animator アニメーションを持つとき、**スクロール状態とアイドル状態は別の帳簿**：モバイル実測ではスクロール中 `Animators.Update` ~1.9ms + `SendWillRenderCanvases` ~1.6ms に対し、アイドル時 0.3ms / < 0.05ms のみ——数倍の差。このアンカーでまず「スクロール中の jank」と「常時 jank」を区別。Animator 駆動 cell は CPU 余裕のある場面にのみ適合——ステートマシンを簡潔に。

### 解のスペクトル

- 基本の LoopScrollRect 式パッチ：ScrollRect を clone してループ再利用へパッチ。
- コンポーネント型ソリューション（FancyScrollView 系ライブラリ）：Cells が content/position 更新段階を提供、Scroller が総数と値取得を駆動、Loop とスナップ対応。
- NGUI ループリストの罠：.selectedIndex での位置特定に依存しない（modulo 整合ズレ）。
- overhead-name 系の高頻度小リストへの三手：Outline/Effect の頂点膨張除去 → Canvas グループ分割 → 移動距離閾値での更新スロットリング。

## 8. Mask とクリッピング

Mask には三つの帳簿：**DC**（二段階 stencil）、**rebuild**（クリップ範囲変化のreach）、**実装**（実 Mask / RectMask2D / 形状偽装 / Shader）。

### RectMask2D 優先

RectMask2D の Mask 優位は場面を越える総意（静的/動的分離の法則・ScrollRect 最適化・スクロールリスト助言に再出现）：stencil なし、DC も rebuild も安い。トレードオフ：

- Mask はマスク下全要素の DC にhit。要素が多いと rebuild 影響も大——画面形状で選ぶ。
- RectMask2D は矩形クリップのみ。円等の正形状 → **Filled/多边形偽装**で近似（頂点多数、静的 Panel 内に置く必须）。
- RectMask2D 下の独自 UI Shader は自動クリップされない——`UnityGet2DClipping` を手動追加。

### 反転マスク

「マスク領域の外が見える」——二法：UI-Default.shader をコピーして Stencil の `Comp` を `NotEqual` へ。または Image サブクラスを派生して `GetModifiedMaterial` をオーバーライドし CompareFunction を NotEqual に。

### UI over パーティクル

三法：フレームシーケンス純 UI 化 / RenderTexture + カメラレンダリング / stencil Shader + SortingLayer。

### マテリアルの罠

- Mask 内の Image に独自マテリアルを直接代入しても Mask のマテリアルで上書きされる——マテリアル方式は stencil 技術と噛み合わせる必须。
- 透明ブレンド + Clamp サンプル + アトラス縁の透明パディングで bleed 防止。

## 9. FairyGUI / NGUI 要点とトラブルシュート

### FairyGUI

位置付け：「動的に post 最適化」で、実行時自動バッチング（エディタで自由レイアウト → ランタイム再整列）。UGUI の「高 authoring 規律・最適化なしでは散災」と補关系。

- **選定基準**：内蔵レンダーパイプラインがあればどちらも機能。FairyGUI は開発/リファクタ効率が高い（UI リファクタが頻繁なら明確な優位）。**URP で UI 最適化専任チーム無ければ UGUI を選択**——SRP バッチングの整列規則が動的バッチングと異なり調整困難。非バッチ時は UGUI より悪化しかねない。コスト：エディタが一つ增加、コンポーネントが MonoBehaviour でない（デバッグが一段間接）、内蔵キャッシュが「メモリリークの幻想」を作りうる。
- **Rebatch 再トリガー面**（FairyBatching 無効化リスト）：子ノード追加/除去、可視性、blend モード変化、Image の Texture 入替、アニメーション再生、クリップ/マスク、ドローモード等——バッチ異常時はまずこのリストを歩く。
- **トラブルシュートチェーン**：画像 + テキストのバッチング失敗 → まずエディタ段階を確認（プレースホルダ/region spec 残留）→ エフェクト穿插は既知の解なし case → Frame Debugger が「300 頂点超、動的バッチングなし」を示唆 → Shadow/Outline の頂点倍増を確認。全エフェクトが要れば受け入れる。
- 罠：ループリストは selectedIndex 不可（modulo ズレ）。全 Image の COLOR_FILTER が新マテリアルを生成してバッチングを破壊。レイヤードバッチングはタイトル/背景/アイコンを複数の同期 List スクロールに分裂させ、touch を受けるは 1 レイヤのみ。

### NGUI

- **四関数での rebuild 分担**：§2「NGUI 対応」参照——主役は `UIPanel.LateUpdate`。`Mesh.CreateVBO` 時間高 = rebuild 信号（非 UI TextMesh rebuild もここに出る）。
- **DC は Panel 単位**：同一 Atlas の sprite も異なる Panel では合并されない。Panel メッシュ増大は rebuild コストを非線形に上昇——Panel グルーピングが第一レバー。
- **ヒープ削減方向**：頂点バッファのプール、動的 IndexBuffer に unmanaged list、List.capacity 事前確保。実測でヒープ 23.5MB → 9.7MB 規模への低下。
- **マルチ解像度**：UIRoot Scaling Style + アンカー + クロップマージン付き背景画像。歪み UI の三対策 = Flexible スケーリング・ターゲット解像度超の sprite サイズ・Mipmaps。
- **Editor 幻想**：Editor Profiler の UICamera GC（MissingComponent プロキシ確保）は実機に不存在——Editor vs 実機の古典サンプル。
- セーフエリア適応（ノッチ）：RectTransform アンカー調整 + ネイティブ SafeArea 読み取りを優先。カメラ ViewPort 入替や Tween/切替での全体スケーリングには罠あり。

## 10. 3D UI と Shader 駆動 UI：静的/動的分離の最終解

微小動的要素を Canvas へ分割し続けるとついに逆効果（DC 上昇 + Canvas 跨ぎオクルージョン管理難化）——最終解は高頻度アニメーションを「UI メッシュ + rebuild」から **マテリアル/shader 駆動**へswap し、GPU と頂点側計算と CPU rebuild を交換。まずボトルネックが rebuild 側か確認（§3 でフラグ済み）。

- **ミニマップ Mask → RawImage + UV オフセット**：viewport 移動は頂点シェーダ内の UV オフセットで（ゼロ rebuild）。額縁を同一マテリアルへ合并すればさらに DC 節約。
- **回転アニメーション → vs UV 回転行列**：`_Time.y` に fmod で精度ドリフト防止。worldPosition は Canvas ローカルな点に注意（中心は ScreenPointToLocalPointInRectangle で計算）。
- **進捗バー → PS alpha カットアウト**：バー/リング（atan2）を macro で切替。Clamp サンプル + 透明縁パディングで bleed 防止。
- **付属コスト**：shader 駆動 UI は自前のレンダー経路を歩き、UGUI バッチング系から別途計上。`mesh.uv2 = null` 等の頂点チャンネル使用は Batch 数に直接影響（§11 罠リスト参照）。RectMask2D 下の独自 Shader は 2DClipping 追加要。
- **判読**：前後で「rebuild 時間 + DC」のペア記録——利益は SendWill/BuildBatch 低下 & GPU わずかな上昇として現れるべき。GPU の顕著な上昇は画面被覆の暴走——粒度と被覆を抑制。

## 11. よくある罠チェックリスト

「症状 → 根本原因」でのクイック検索：

**Rebuild / CPU**

- Canvas 内に静的と動的が混在：1 つのアニメーションが大 rebuild を巻き込む → 更新頻度で Canvas 分割。
- 同一 Color/値の毎フレーム書き戻し → dirty フラグが無駄に回る。まず冗長更新を除去。
- Animator が RectTransform.Scale を駆動：代入で dirty、SendWill 毎フレーム。
- ScrollRect + Pixel Perfect：SendWill 常時高値。まず Pixel Perfect 無効化。
- `PutGeometryJobFence` + `WaitingForJob` のペア高値：UI がサブスレッド rebuild 待ち（Android 明著）——UGUI rebuild へ帰属。
- SendWill だけ見て BuildBatch を見ない：基準が定まらない = 対処方向（分割 vs スロットリング）を誤る。

**表示/非表示**

- Scale=0 で隠す：復元時の全ブロック rebuild が割に合う。
- 画面外移動で DC が下がると思い込む：CPU は submission 継続、DC は下がるわけじゃない。
- Canvas 無効化でメモリ節約と思う：頂点は共有メッシュに算入されたまま。
- SetActive のフルチェーン：OnEnable + 同一フレーム rebuild チェーン——「隠すのは安い」は幻想。

**DrawCall / バッチング**

- テキスト要素 300 頂点超で動的バッチング破断。Outline/Shadow が頂点倍増。
- `Image.sortingOrder` がバッチングで上書き——レイヤーは Canvas 側に設定。
- 高頻度 recolour の Material Tint：マテリアル毎 +1 DC——頂点カラーへ。
- Mask 内 Image の独自マテリアルが黙って失敗。RectMask2D 下独自 Shader の 2DClipping 欠落。
- FairyGUI 全 Image の COLOR_FILTER が新マテリアル生成。
- shader 化実験で `mesh.uv2 = null` が Batch を 1 つ減らした——頂点チャンネル使用に注意。

**アトラス / メモリ**

- 同一 Tag Sprite を参照する 2 AB → アトラス重複の冗長化。
- AB 管理アトラスに Include in Build までチェック → アセット二重。
- ETC2 と ETC1 の混在 → 二フォーマット併存。Dither 命名漏れ → 黙って未処理。
- 常用アトラス AB の頻繁 Load/Unload → 孤児アセット二部。
- UI メモリ未開放の五チェック：未解決参照チェーン（ Destroyed カウントの常時上昇は早期警告）/ 誤った HideFlags / アトラスの AB 完全未 unload / RenderTexture 未 Released / 高頻度 byte[] 確保の断片化。
- 中国語フォント 2 套 +50MB 各：フォントテクスチャセットの未管理。

**リスト / テキスト**

- 仮想リストの先頭挿入/除去で anchoredPosition 補正忘れ → jump。
- NGUI/ループリストの selectedIndex 位置特定 → modulo 整合ズレ。
- Text 入り Prefab の高頻度 Instantiate → メッシュ配列 GC スパイク。再利用へ。
- TMP のビルド時輪郭/影喪失 → uncollected shader_feature keyword。
- ゼロ GC が Editor でのみ失敗 → まずデバッグコードブロック残留を確認。
