# レンダリング性能最適化プレイブック

> モバイル主体・PC を対照とした汎用 Unity レンダリング性能参照。レンダリングの CPU 側と GPU 側のコスト構成、バッチとインスタンシングのトレードオフ、GPU アーキテクチャ原理、指標判読、影とライティング、よくある罠をカバー。商業診断ツールに非依存——計測手段は Unity Profiler、Frame Debugger、RenderDoc、エンジン内蔵統計、GPU ハードウェアカウンタ（入手법은 §5）；文中の数値はすべて経験ベースの参照値で、デバイス/プロジェクトを跨ぐ際は対象機材で必ず再検証すること。

**汎用の排障原則：まず側を特定し、次に節を特定し、最後に経路を選ぶ。**

1. まず CPU/GPU どちらがボトルネックかを見る：メインスレッド Camera.Render の所要時間 vs WaitForPresent/WaitForGPU 系の待機項（§1.2）。
2. CPU ボトルネックなら 4 節に分解：カリング / submission / 待機 / 固定コスト（§1.1）。
3. GPU ボトルネックは fill rate → アーキテクチャ → 指標の順に層を掘る（§3–§5）。

CPU submission オブヘッドを下げる汎用経路 3 本（全篇を貫く）：

- **量を下げる**：カリング、LOD、ヒエラルキー制御、重複オブジェクトの削減；
- **バッチ**：静的バッチ / SRP Batcher / GPU Instancing / 動的バッチを条件で選択（§2）；
- **1 回 submission の代価を下げる**：Shader 状態の簡素化、重複 Set/Upload の削減（SRP Batcher はこの類）。

## 1. レンダリング CPU 側コスト構成

### 1.1 1 フレームのレンダリング CPU の 4 分割

Unity Profiler の Camera.Render 配下で、レンダリング CPU 所要時間を 4 節に分解できる——**まず節の帰属を特定してから最適化経路を選ぶ**：

| 節 | 内容 | 典型的な症状と行き先 |
|---|---|---|
| カリング節（Culling） | 可視性判定、UI Canvas カリング、影カスターのトリミング | Culling 占有率の経験参照 10%–20%、**20% 超に注意**（§1.3） |
| submission 節（Batching / DrawCall 準備） | 静的バッチ、動的バッチ、SRP Batcher、Instancing パック、状態切替 | submission 所要時間が高い → §2 のバッチ体系 |
| 待機節（Wait / Present） | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | この節が高いのは往々にして **CPU ボトルネックではなく** GPU ボトルネックまたは VSync（§1.2） |
| 固定コスト節（レンダリング準備） | 単一カメラの固定オーバーヘッド：影、後処理、Occlusion 管理、RT 切替 | 単一モデル/単一カメラで所要時間が高い時の主な出所——制御項目と有効化タイミングを逐一照合 |

### 1.2 待機節の増長——真のボトルネックの判定

- **WaitForTargetFPS と BuildBatch の相互消長**：VSync オンでは待機が WaitForTargetFPS に現れ、オフでは BuildBatch に現れる；どちらか一方が高くても単独ではボトルネックではなく、待機の「次のリンク」を見よ。
- **Gfx.WaitForPresent（マルチスレッドレンダリング）/ Graphics.PresentAndSync（シングルスレッド）**：メインスレッドの Present 待ち + VSync 待ち；**この値が高い = GPU 負荷が重い**——面数削減、Shader 簡素化、解像度低下から入る。Android の多くのデバイスは VSync を切れない。
- **WaitForGPU が高い = GPU ボトルネック**。WaitForPresent が目立たなくても GPU に圧がないとは限らない——GPU 側指標（§5）とのクロス検証を要する。
- **RenderThread が高い ≠ レンダリング圧**：MeshSkinning、Cloth 等の Job を待っているだけかもしれない。
- **WaitingForJob が高い**：UI の Canvas 再構築 Job が未完了でレンダンスレッドが待っている可能性（UGUI の一部計算は初期のバージョン以降メインスレッドから移動）。

### 1.3 DrawCall と Batches の判読

- 一般に **DrawCall ≥ Batches**；両者は規約が異なる（Batch はフラット化後のマージ結果に近い）。
- **重要な決定ルール：SRP パイプライン下で DrawCall が数百、殊には近千でも Batches が 200–300 でレンダリング所要時間が高くなければ → DC を单独に圧縮する必要なし。** Batches が少ない = 状態切替が少ない；CPU が本当に払っているのは切替と submission の代価で、DC カウントそのものではない。
- ドライバ級 submission 回数（glDrawElements 等）≠ Batches——規約が違い直接比較不可。
- **Triangle 統計は当前フレームがレンダリングした面片数**であり、シーンモデルの面数ではない：マルチパス Shader やデュアルカメラで倍計される。
- UGUI シーンでは Canvas.RenderSubBatch のピークをそのまま UI submission 回数として読む（モバイル実測で数百回の submission が数 ms 対応を確認；一部の Unity バージョンの marker 名は CanvasBatchIntermediateRenderer.RenderSubBatch、同族規約）。
- カリング側判読アンカー：Camera.Render のドリルダウンで Culling 占有率 10%–20% が健康帯、20% 超に注意。

### 1.4 桁の参照値（対象機材で必ず再検証）

| 指標 | 参照値 |
|---|---|
| DrawCall 主体範囲（低端機） | 0–150（シーン総口径 0–200） |
| シーン面片ピーク | < 10 万 |
| スキンメッシュ単一面数 | < 1500 面 |
| パーティクルレンダリング所要時間（Update + Draw） | < 3ms；Playing パーティクルシステム数、フレームピーク ≤ 50（Active 口径、低メモリ機） |
| UI DrawCall 健康帯（メイン画面） | 20–30 |

### 1.5 カリング体系の選定（Culling 節のドリルダウン後）

Culling 占有率が予算超過か submission 量が見かけ上過大になっているとき、アルゴリズムの全家福から経路を選ぶ：

| アルゴリズム | 段階 | 要点と代価 |
|---|---|---|
| フラストラムカリング | アプリケーション段階 | バウンディング体近似の交差判定——最も有効な手段の一つで汎用に必須 |
| 距離カリング | アプリケーション段階 | オブジェクト-カメラ距離で直接トリミング、シーンごとに調整が必要；大量植栽インスタンスのシーンに適合 |
| Occluder ソフトウェアカリング | アプリケーション段階 | CPU が低解像度 Z-Buffer を構築し、大きな遮蔽物を描いてから小物体のバウンディングボックスを照会；アートが遮蔽物を指定する必要があり CPU を占有するが GPU Stall なし——シーンに大きな遮蔽物がある时用いる |
| Occlusion Query（ハードウェア遮光クエリ） | デプステスト→アプリケーション | バウンディングボックス/Proxy をレンダリングして Sample 数をリードバック；**リードバックは PCIe を通って遅い——汎用解法＝前フレームの結果をリードバックして当前フレームの可視性を決定**（バウンディングボックスは保守的で誤判定の影響小）——中規模シーン |
| 自前カリング / PVS | アプリケーション段階 | オープンワールドはセル単位で可視集合を事前計算；Chunk ストリーミングロードと併用 |

- **影カスターは隠れたカリングの帳簿**：カスター面数 × Shadowmap 解像度が影の二大乗数（§6）——大シーンではまず影カスターのトリミングを調べ、次に主レンダリングのカリングを調べる。
- **バッチとカリングの矛盾**：超大型 Mesh に手動マージすると CPU カリングは Renderer 全体のバウンディングボックス単位になり、交差するだけで全データが GPU フロントエンドへ——分割粒度を残してカリングを効かせ、バッチは SRP Batcher / Instancing に任せる（§2.5 の反例が相互検証）。
- **CullingGroup 系のリスナー API** はインスタンス数で線形課金（4000 インスタンス ≈ 2ms、中端機口径）；可視性の切替が多い物は逐个 SetActive より優先してこちらを使う。

### 1.6 Impostor 代替体

カリングは「何を描かないか」を解き、Impostor は「より安い物に置き換えて描く」を解く：事前ベイクの朝向テクスチャ、Billboard 面片、または点群（impostor/billboard 代替体）で、遠景や大量のフルモデルを置換し、頂点 submission と PS コストを極限まで圧縮する。典型的なシーンは植栽/草/碎石の大面积遠景と「海量の重複だが穿插でかき乱された」物体（Instancing の負最適化反例シーン——§2.5 が相互検証）。代価と制限：代替体テクスチャがメモリを占有、視点変化時の朝向切替がジャンプしうる、ライティングと影の表現が割引になる——遠景 LOD のもう一つの経路で、選定時は対象距離ティアと画質の許容度でトレードオフし、実機で再検証。## 2. バッチとインスタンシングのトレードオフ

## 2. バッチとインスタンシングのトレードオフ

### 2.1 The Four Ways — Selection Table

| Way | Batching condition | Pros | Cons / limits |
|---|---|---|---|
| Static batching | Different meshes + **same material** (check Static to merge into a combined mesh, each as a SubMesh) | Saves vertex binding and geometry transfer, removes adjacent same-material switches | Offline merge carries duplicate vertices → bigger build and memory; runtime merge has a short CPU spike; lightmapped faces can't batch traditionally (lightmapIndex occupies UV2) |
| SRP Batcher | Different meshes + **same shader and variant** (material property differences ignored) | No CPU Write within a Batch; material data stays resident in VRAM without re-upload | CBuffer fixed VRAM overhead; no MaterialPropertyBlock support; Mesh/SkinnedMeshRenderer only; silent-failure pit on device (§2.4) |
| GPU Instancing | **Same mesh + same material**, heavy duplication | Batches while also saving per-object submission; per-object differences go through CBuffer/Instanced data | **Can be a net loss** (§2.5); easily disrupted by interleaving; multi-pass shaders need instancing code in every pass |
| Dynamic batching | Small meshes, < 65536 vertices | Zero configuration | Least recommended on the new pipelines; no skinned meshes; the merged mesh is freed after upload to VRAM (the source meshes stay resident) |

**Combination strategy (URP project experience)**: SRP Batcher as the main force (excluding batching failures from unsupported shaders or interleaving), plus runtime static batching (batched-up non-duplicate small props) + GPU Instancing (heavily duplicated models). UI and particles walk their own batching paths and need separate analysis. When both are compatible, prefer SRP; MaterialPropertyBlock breaks SRP, so those objects fall to Instancing. They can combine: 3D scenes on SRP + duplicates on Instancing.

### 2.2 SRP Batcher Internals

The traditional pipeline redoes extensive material-data preparation before every Draw (the more materials, the heavier the CPU Setup). The SRP Batcher persists material data in GPU memory and re-uploads only when content changes; engine built-in properties take a dedicated fast collection path. A capture shows three cbuffers:

- cbuffer0 = global shader variables (refreshed once per frame);
- cbuffer1 = UnityPerDraw (a fixed-size ring buffer reused repeatedly, only the range pointer moves);
- cbuffer2 = UnityPerMaterial (completely stable for the same material).

Once enabled, Draw event counts can drop by nearly half and even single objects go through instanced draw. The takeaway: **optimizing CPU submission means watching for "repeated Set/Map/Upload", not the API call count** — eliminating redundant calls can barely move the framerate, while buffer-upload optimizations pay off significantly.

### 2.3 Batch-Breaker Checklist (when things won't batch, check item by item)

1. **Interleaved positions** of objects with different materials: the interleave order tears N Batches into N~2N.
2. **Different Cull states** (any difference among Off/Back/Front breaks it): unify the Cull value; transparent objects are hard to force-change due to sorting needs.
3. **Different unity_LightmapST**: fix = static batching (unified after UVs go to world space) or GPU Instancing (a CBuffer entry batches).
4. **Different Lightmap index**: can't batch traditionally, SRP Batcher excepted.
5. **Material-serialized leftover keywords** (an engine bug leaving surplus keywords serialized): after cleanup, mobile measurements have shown CPU rendering cost differing by ~20%.
6. **Uniforms declared in the CBuffer but missing from Properties**: SRP silently fails on GLES devices while the Editor shows compatible (§2.4).
7. **MaterialPropertyBlock**: breaks SRP outright.
8. **Non-adjacent RenderQueues**: non-adjacent batches need adjacent queues to merge.
9. **Multi-pass shaders**: GPU Instancing requires instancing code in every pass.
10. Particle systems: under SRP only Mesh mode supports instancing, with limited payoff.

### 2.4 SRP on Device vs Editor (pitfalls that only surface on hardware)

- On GLES devices, a shader with a Uniform "declared in the CBuffer but absent from Properties" → SRP Batcher silently fails while the Editor still shows Compatible. Detection: compare CBuffer declarations against Properties lists shader by shader.
- Custom SRP Feature Blocks must be declared aligned to Unity's assigned offset sizes, otherwise cbuffer overlap scrambles data.
- Engine-version behavior, verify against the target version: SRP Batcher compatibility rules and device behavior shift noticeably across versions.

### 2.5 Instancing Can Be a Net Loss (pre-decision check)

The measured mobile pattern, after switching a batch of instanced objects to GPU Instancing:

- Small vertex counts (dozens of vertices): CPU submission roughly halves, GPU Present rises slightly, net gain positive;
- Large vertex counts (thousands of vertices): CPU submission still drops, but **GPU Present roughly doubles and the framerate drops**.

Why: Instancing shifts per-object submission cost onto GPU vertex processing, and submitting per-instance data in bulk weakens the spatial locality fine-grained culling relies on. **Lesson: confirm GPU-side headroom before adopting Instancing; don't move gains between CPU-bound and GPU-bound problems.** The CommandBuffer version saves more Update overhead and GC.

A related counter-example — "fewer DCs ≠ a faster GPU": after manually merging cross-region small meshes into one huge mesh, CPU culling works on the whole Renderer's bounding box, any intersection sends all the data into the GPU front end, and vertex processing plus transfer cost has already been paid. **Fix: keep split granularity for spatial locality so CPU culling works, and leave batching to Static Batching / GPU Instancing / SRP Batcher.**

### 2.6 RenderQueue Forced Batching vs Early-Z

Tuning RenderQueue to force opaque objects to draw contiguously improves batching, but the engine draws opaques near-to-far by default to feed Early-Z; **once forced sorting breaks Early-Z, low-end devices (without hardware culling) pass the whole Overdraw burden to the GPU**. Weigh "CPU Batch gains vs GPU fill-rate pressure". The recommended order remains Opaque → AlphaTest → Transparent; interleaved opaque/AlphaTest rendering triggers depth-writeback pipeline stalls.

### 2.7 Static Batching and the Memory Trade-off

- Check Static → large VBO + low DC; unchecked → low VBO + high DC. **Rule of thumb: when DC is already low (~50 or so), trading some DC for VBO is reasonable, cutting bandwidth and memory.**
- Merged mesh vertices > 65535 → the engine switches to 32-bit indices; proactively split meshes.
- Never **combine meshes with different vertex attributes** — attributes get padded up against each other and wasted; merging Submeshes models requires re-specifying triangles per CombineInstance.
- AssetBundle loading can drop the Static flag (an engine bug across multiple versions): use prefab-ized objects, or call the static batching API manually after loading.
- When many small objects interleave and break batches with no way to reorder: switch to a Texture2DArray material merging the multiple materials; when semi-transparent interleaving breaks SRP: split material queues / merge materials / degrade the far distance to frame sequences.

## 3. GPU 側コスト：fill rate、Overdraw、透明と後処理

### 3.1 fill rate と Overdraw

fill rate = 1 フレームでシェーディング（またはブレンド）されるピクセル総量で、「解像度 × ピクセルごとの重複シェーディング回数」で決まる。Overdraw に公认の計測公式はない（常见規約は Σ描画ピクセル / Σ画面ピクセルで、高占有率フレームに拉られやすい）；**その価値は同一ツールの同一規約内でのランキングと前後比較**。

経験参照ライン（要再検証）：

| 指標 | 参照値 |
|---|---|
| 平均 fill 倍数 | > 3 に注意（スカイボックスありなら 4 まで緩和） |
| ピークフレーム Overdraw | > 5 は重視 |
| パーティクル Overdraw（中低端機） | ≤ 5 |

排査套路：Overdraw 走勢図 + 同一フレームのスクリーンショット対照で、「面積过大・積層过多」の源头を探す。Overdraw 削減の三本柱：パーティクル数と同時画面数を減らす、オフスクリーン/遠距パーティクルの Update を止める、画面被覆面積を縮める（フルスクリーン特效の小型化、八角形で Quad 置換、多層 Billboard のオフライン合成シークエンスフレーム化）。

### 3.2 透明層数

Alpha Blend はデプスを書かない → パイプラインはスタックしないが積層 Overdraw が全部残り、距離整列と層ごとのブレンドが必須。透明層数は fill rate の第一増幅器：

- 同時可視の透明層数を制御（特效、UI グロー、水面、半透植栽）；
- 半透は不透明にできるならする（植栽は可能な限り不透明 + 形状を合わせる）；
- Alpha Test はデプスを書くが「描画するかは PS 計算完了待ち」——古い GPU は Early-Z を直接殺し、現代の GPU は提前テスト後に書き戻せる。どちらが速いのは Case by Case。
- **特效ダウンスケール（透明特效を半解像度/低解像度でレンダリング）**：特效層を単独の低解像度 RT にレンダリングして再サンプリングで合成（1/2 または 1/4 から開始）、fill コストは面積の二乗関数で低下し、ソフトな滲み質感は特效ではほぼ無損；§3.3 の Bloom ダウンスケールと同じ発想。代価：Blit と RT 往復の帯域が 1 回増える（計上必須、§3.3/§4）、縁が鋭い・詳細度の高い特效がボヤける——大面积ソフト特效は便益大、ハードエッジ特效は実機で画質比較して取捨。

### 3.3 後処理

- **OnRenderImage のモバイル代価**：Graphics.Blit が 1 文だけでも明らかなフレーム落ち。代替案：OnPreRender でカメラに RenderTexture を代入し、OnPostRender で後処理——同一効果で実測ではフレームレートの大半を回復（中低端機でより顕著）。前提 = HDR なし（Gamma 空間で HDR 効果が必要なら逆最適化もあり）；両者は同一カメラで混在不可。
- **複数効果は必ず統合**：独立 Blit がそれぞれ往復するのは性能事故——同一 Blit/同一 Shader に統合し keyword で各効果を切替。フレームごとに呼ぶマテリアルプロパティ ID はキャッシュ、文字列キーを使うな。
- **性能センシティブなパラメータ**：DOF の开销は Blur サイズで決まる（モバイルは最小値推奨、Bokeh は Gaussian よりずっと高い；縁暗転は DOF でなく Vignette を使う）；Bloom は直接オフより Quality と ScreenPercentage 下げのほうがバランス良い、ダウンスケールは 1/4 または 1/8 解像度から開始；SSR の後処理はモバイル基本不向き。
- **局所 Bloom**：特效発光のみ——高輝度領域を 1/4〜1/8 辺長 RT で直接ブラー（原解像度のダウンスケールではなく）、帯域が 75%–94% 下がることも（出典数値、実機再検証）；グローテクスチャは異方性/三線形フィルタをオフ。
- **Clear 耗時が高い = 後処理過用の症状**：同一フレームの後処理が多いほど確保 Buffer も多い。まず高頻度/偶発に分類し、次に「全オフ→1 つずつオン」で二分特定。
- **デプステクスチャの混在**：Shader で _CameraDepthTexture をサンプリングすると当該カメラのデプスレンダがトリガーされ DrawCall が倍化しうる；マルチカメラシーンは「後段カメラの RT 色 × 前段カメラのデプス」のチェーンを優先。

### 3.4 RenderScale、動的解像度とスーパー解像度

RenderScale は目標解像度と**乗算**で効く——fill rate の最も直接的な総閘。動的解像度の下支えはプラットフォームの Memory Aliasing（Vulkan/DX12；GLES は低レベルメモリ API がなくソフトスケールに退化）、前提は GPU Bound。マルチパス後処理の直列は帯域ボトルネック极易（実測で GPU 総帯域の 20%+ を占めることも）——RenderScale 下げと後処理パス削減は一緒にやるべき。

解像度低下で節約された fill rate は**スーパー解像度（アップスケーリング）**で画質を買い戻せる：出力より低い解像度でレンダリングし、空間または時系列再構成で目標解像度へ拡大（FSR/NIS 系の空間再構成、SGSR/TAAU 系の時系列再構成；Unity 側にも SGSR 等の実装）。時系列再構成はカメラジッタ + 履歴フレームに依存し画質は概ね空間再構成より良いが、TAA/MSAA や UI の鮮明さと相互牽制する；再構成パス自体の Blit 再サンプリングと履歴 RT の帯域も計上必須（§3 のリードバック注記参照）。解像度削減ルートとアップスケーリングは同一変数の両面——選定時にまとめて勘定し、効果は対象機材の実機検証为准。

## 4. モバイル GPU アーキテクチャと帯域

### 4.1 三アーキテクチャと進化の動機：帯域すなわち電力

モバイル GPU の第一のキラーは演算量ではなく**帯域——帯域は直接電力と発熱に換算される**（経験換算：10GB/s ≈ 1000mW、整机消費電力の 20%+ を占めることも）。三アーキテクチャは帯域のために生まれた：

- **IMR（デスクトップ主流）**：コストを度外視してスループットを追う；フルスクリーン FrameBuffer の多回読み書きで帯域が重い；
- **TBR（モバイル主流）**：画面を Tile に分割（主流 32×32）、Tile 内の Depth/Blend は全部オンチップで完結——だから MSAA が安い；
- **TBDR**：TBR にさらに Deferred（Binning）を 1 段追加し、ピクセルシェーディングを可視性判明後まで遅延させ、Overdraw をさらに消す。

**TBR の二つの罠**：頂点データ + プリミティブリストが一度 VRAM に落ちてから読み戻される → 頂点数が巨大なとき帯域开销が顕著（モバイルで tessellation/ジオメトリシェーディングが高い根源）；複数 Tile を跨ぐ大三角形は repeatedly ラスタライズされる。

### 4.2 各社ハードウェアカリング：HSR / FPK / LRZ

- **HSR（PowerVR 系）**：ピクセル級即時レンダリング、Tag Buffer が「ピクセル→プリミティブ」マップを維持；描画順序不問、理論上ゼロ Overdraw。
- **FPK（ARM Mali 系）**：Quad（2×2）級の先読みピクセルカリング + デプス FIFO（約 128 エントリ）で重複排除；**Early-Z 依存**——Early-Z が切れると失效、透明物には不生效。
- **LRZ（Qualcomm Adreno 系）**：Binning 段階で低解像度 Z-Buffer によるプリミティブカリング。

### 4.3 HSR/FPK の失效条件——ハードウェアカリングに依存するな

- **容量満杯で Flush**：Tag Buffer / デプス FIFO が当前の遮蔽関係を抱えきれないと自発的に Flush し、遮蔽が分割で失われる → Overdraw が逆戻り。**三角形が特に多いシーンこそ TBDR の苦手どころ。**
- 実機での HSR 有無検証：カメラ前にフルスクリーン不透明 Quad を層状に積层（遠いほど RenderQueue 小）し、フレームレートが層数で落ちるかを見る——HSR 機は many 層積んでも満帧、非 HSR 機は 2 層で明らかな落ち。低端機は保証なし → **大地形は依然 RenderQueue を後ろ寄りにして Early-Z を低端で効かせる**；厳密整列とバッチが衝突したらプロジェクト単位でトレードオフ。
- **結論：HSR/FPK は「锦上添花」で、シーン複雑度制御（面数、Overdraw、カリング）が根本。** チップベンダー公式も安易にハードウェアカリング依存を勧めない（FPK は Early-Z 依存でやや新しめのアーキテクチャが必要；Adreno 公式は依然前→後の整列を推奨）。

### 4.4 Early-Z とレンダリング順

- デプステストが PS の前に前倒しされ、通過しないピクセルは PS を実行しない。**PS 内でデプス値を書き換えると無効化**；古いハードウェアは非対応で逆に遅くなることも。
- 推奨順：**Opaque → AlphaTest → Transparent**；AlphaTest は描画可否が PS 計算完了待ち——古い GPU は Early-Z を直接殺し、現代の GPU は「提前テスト・デプス未書き→PS 後に書き戻し」が可能だが、代価は同一ピクセルの後続プリミティブのブロック。
- モバイルで帯域を節約する遅延レンダリングの正道：Vulkan は RenderPass 内の SubPass + InputAttachment で GBuffer をオンチップに留め書き戻し 1 回；Metal は memoryless ストレージ + storeAction=Don'tCare で等価実現。

## 5. GPU 指標の判読

> 入手法：Clocks、帯域、Cycles はすべて **Unity Profiler では取れない** GPU ハードウェアカウンタ——GPU ベンダーのキャプチャ/トレースツールまたはプラットフォーム側のカウンタ API が必要；入手性はデバイス/ドライバ依存なので、まず対象機材で該当 counter が読めることを確認してから判読を語る。

### 5.1 Clocks による定量的予算

- **Clocks = 1 画面をレンダリングする GPU 工作量**で、フレームレートに左右されない（画面内容が不変なら不変）。
- **判定式：単一フレーム Clocks × 目標フレームレート > デバイス GPU 最大周波数 → フレームレートは必ず満たない。**
- 高周波帯の降熱発熱を避けるため、**経験則：Clocks を最大周波数の 80% 以内に抑える**。最適化目標 = Clocks を「目標フレームレートをちょうど回せる」まで下げる。
- **120fps 予算例**：デバイス GPU 最大周波数 902MHz なら、902÷120 ≈ 750 万 cycles/フレーム、×80% ≈ **600 万 cycles/フレーム**の予算線。60fps/30fps も同法で導出。

### 5.2 プリミティブとフラグメントの二軸ドリルダウン

- **総プリミティブ数** ≈ エンジン側が提出した面片総数；**可視プリミティブ数** = GPU 側クリッピング後に実際にシェーディングされる三角面。
- **可視プリミティブ比率は経験則 ≥50%**（大半のモデルは面の約半分が朝向でカリングされる）。極めて低い = 大面积モデル（地形/建物）が適切に分割されていない——視Frustum に入る面片は少ないのにデータ一式が GPU フロントエンドへ提出されている。**プリミティブ処理の過剰は帯域と消費電力への影響が大きく、カリングはできる限りプログラム側で完結させる。**
- **Fragment Shaded = 1 フレームの Fragment Shader 総実行回数**；レンダリング解像度で「画面数」に換算：モバイル実測 3500 万–5000 万 ≈ 14–20 画面分——超えたら fill rate 高圧帯、Overdraw 走勢図と突き合わせて特定。

### 5.3 帯域指標

- **帯域はフレームレートに直接効かないが、消費電力と発熱には大きく効く**；帯域ボトルネックは GPU モデルで異なり、通用閾値なし。
- **ベンダーごとに収集パラメータが異なる → 帯域指標は同一デバイスでの縦比較（最適化前後）のみ**、デバイス横断不可。
- 帯域高の排査順：**Mipmap 便益 > テクスチャ圧縮**（まず Mipmap が効いているか確認：Non-Base Level のサンプリング占有率が低すぎる = サンプリング全部 Mip0 行き）→ RT 解像度とフォーマットが主犯 → 逐一オフで検証。
- 経験的な予備：**目標 30fps なら 40fps を描ける余裕（性能 35% 予約）**を確保し、放熱降频後も目標を満たす。
- GPU ライト帯域の七構成：MRT、HDR フォーマット、大 RT 書き込み、毎フレーム Clear、冗長 Pre-Z、ComputeShader のブロック書き込み、マルチカメラ。

### 5.4 レンダリングリソースと利用率

- レンダリングリソース分析は「メモリに常駐しているのに一度もレンダリングに使われない」リソースを暴ける（不可視のレンダー物体、不合理なパッキング/ロード戦略）。
- 温度連動：CPU と GPU チップは近接配置で、**CPU 圧が強いと GPU の発熱も牽引する**——GPU 発熱の判断は CPU 圧とセットで行う。
- RT 慣例上限：**1920×1080 解像度、約 200 万ピクセル、32 ビット**；超えたら帯域泥棒。

### 5.5 Shader Cycles の四分解

総 Cycles を **Arithmetic（演算）/ Interpolator（補間）/ LoadStore（レジスタ）/ Texture（テクスチャ）**の四項目に分解し、ボトルネックユニットを素早く特定。複雑度高の容疑者群：後処理、大地形、水体、高精度キャラクターモデリング、パーティクル特效。対処方向：Texture/LoadStore 高→精度低下・サンプリング回数減・ハーフ精度を検討；Arithmetic 高→命令と分岐の簡素化；Interpolator 高→出力 varying の削減；修正後は同一規約で再計測。

## 6. 影とライティングのコスト

### 6.1 コスト構成

- **Shadowmap は二段階**：ライト空間でデプスレンダ（カスター × Shadowmap 解像度 × カスケード数）→ 主レンダリング時にライト空間へ変換してデプス比較（サンプリングコスト × 受光面カバー × PCF タップ数）。影 ≈ 隠れた「シーン再レンダ」；カスター面数と Shadowmap 解像度が二大乗数。
- **カスケード（CSM）**：カスケード数が多いほど精度が上がり、DrawCall と Shadowmap メモリは乗数で増える。慣例：指数分割 + 手動比率ブレンド；**Stabilize CSM**（回転時、Frustum 外接球からライト空間 AABB を算出）は既定オンで、代価は有効範囲縮小と精度のわずかな低下；**CSM キャッシュ**——遠カスケードの更新頻度を下げる（先頭数段は毎フレーム、末尾数段は逐次ローテーション）でコストを大幅に摊薄。
- **ソフトシャドウ**：PCF は事前計算 Poisson 分布 + ピクセル毎回転ノイズで範囲拡張（Grid サンプリングは層状の欠陥あり）。PCSS は半影が距離とともに広がり、サンプリングが多く不安定——ゲームでの使用は少ない。
- **選定経験（モバイル実機横比較の結論）**：Close Fit（高解像度・轻微ブレ）は画質良好だが CPU が明らかな上ぶれ；**低解像度 + 1 回 Blur（512² Shadowmap + 低解像度 RT でのガウス 2 回）でアート期待に到達——スイートスポット**；Shadowmap 解像度の単独引き上げはほぼ無意味。Blur は本質上 Blit が 1 回増えること——帯域に計上。
- **フィルタ可能 Shadowmap（VSM/ESM 等）**：ソフトシャドウはブラー段階の固定开销があり、ハードシャドウシーンでは逆効果、漏光と桁溢れ境界ものあり——モバイルで PCF 代替には非推奨；静的ベイク影は前処理ブラーを試してよい。

### 6.2 Bias と精度

- 三方案：Constant Bias（斜面に残留誤差）；Slope Scaled（θ→90° で発散するので clamp 必須）；Normal Offset（法線方向へオフセット、発散なし）。Unity の実際は Constant + NormalOffset。
- Bias 過大 → Peter Panning（漏光）；前提 = モデルが閉じていること、表裏正しくあること、薄物回避。
- デプスの RGBA パックは 256 ではなく 255 を使う（精度が劣り、ハードウェア挙動も不一致）。

### 6.3 モバイルの低コスト方案

- **影技術の系譜**：フェイク影面片（blob shadow、費用対効果極大）→ 平面投射 → Shadow Atlas 投射（光源と投射物が不変ならフレーム間再利用可）→ Shadowmap。静的シーンはまず Lightmap へのベイクを優先。
- **Projector + RT リアルタイム影**（モバイルゲームで広範）：RT は **R8 フォーマット**（2048² でも 4MB のみ）、AA オフ、Clamp、DepthBuffer なし；CommandBuffer.DrawRenderer での提出は SetReplacementShader よりバッチが良好；カスターは Frustum + 可視性の二条件でカリング。
- **PerObject/Modulated Shadow**：キャラクターごとに小 Shadowmap を 1 枚作り、身上自影と地面投射を同時に処理、DstColor Zero でブレンド。短所：乗色であり真の遮光ではなく誤差あり、多份重畳で狂う、特定視点でのけじけ。
- **Contact Shadow**：スクリーン空間短距離 RayMarching（0.1–0.5m）で CSM 近距精度を補完（Shadowmap 精度は細かい葉/毛の自影には不向き）。
- 半透明の影受信：Transparent はシャドウパイプラインを通らない → 自作 Shader で Shadowmap をサンプリングして強制計算、**重畳箇所の影が濃くなる**。
- 影カスターのカリング：ComputeShader/GPU Instancing で描く内容（木/草）はエンジンがカスターカリングを担わない——ライト空間 AABB トリミングを自前で構築（「本体は Frustum 外だが投影が Frustum 内」の投射漏れに注意）。

### 6.4 ライティング側

- 逐ピクセルライティングのコスト ≈ 光源数 × 画面カバー × サンプリング数；多光源は Forward+ / Cluster または逐頂点への降格。
- ベーキング路線：Stationary/Mixed が静物の影と間接光を Lightmap/Shadowmask にベイクし、動的は差分のみ描画；多种影の重畳 → まず Shadowmask をベイクしてから動的を重ねる。
- PBR 適用性：主人公/NPC のみ PBR は通常許容（画面占有率小・滞在時間短）；**地形など大面积物体の PBR は低端機で慎重に**。低スペック档の Shader は一括 Blinn-Phong への降格も可。

## 7. よくある罠チェックリスト

**計測の罠**

1. マルチスレッドレンダリング包ではメインスレッドに RenderLoop Job しか見えず、実際の submission 所要時間が隠れる——**テスター/特定は非マルチスレッド包で**。
2. BuildBatch が高値なのは「前フレームの Present 待ち」の統計ずれの可能性があり、当前フレームの submission が遅いとは限らない。
3. WaitForPresent が目立たない ≠ GPU に圧なし；Deep Profiler は膨張偏差あり；Editor のメモリ/レンダデータ ≠ 実機。
4. Triangle 統計は当前フレームの描画面片数で、マルチパス/デュアルカメラで倍化——DCC の面数と合わないときはまずここ。

**バッチとインスタンシング**

5. SRP Batcher の実機サイレント失効：CBuffer に宣言されているが Properties にない Uniform（GLES 特有、Editor は compatible 表示）。
6. シリアライズ済みマテリアルへの余剰 keyword 残留でバッチ中断；クリーンアップ後コストが ~20% の差になることも。
7. MaterialPropertyBlock が SRP を断つ；マルチパス Shader の某パスに Instancing コード書き忘れ；AssetBundle ロードでの Static フラグ喪失。
8. Instancing 正味損：CPU 減・GPU Present 増・フレームレート減——大頂点数シーンはまず GPU 側余裕を確認。
9. RenderQueue 調整の強制バッチが Early-Z を壊れ、低端機の Overdraw が GPU へ転嫁；手動マージした超大型 Mesh が空間局部性を壊し CPU カリング無効化。

**GPU 側**

10. Shader の _CameraDepthTexture サンプリングがデプス再レンダをトリガーし DrawCall 倍化。
11. R11G11B10 にアルファチャンネルなし → 後処理チェーンがアルファ喪失；マルチパス後処理の直列が帯域を食う。
12. 帯域指標はデバイス横断で比較不可——縦比較のみ；Mipmap 未効效（サンプリング全部 Mip0）は隠れ帯域泥棒。
13. HSR/FPK ハードウェアカリング依存：容量満杯 Flush、Early-Z OFF で失效、透明に不生效——シーン複雑度制御が根本。
14. CommandBuffer が常に速いとは限らない：Blit コピーバックで Present 急騰、RT スラッシュは個案依存——逐一実機検証。

**汎用の決定ルール**

15. DC 大・Batches 小・所要時間不高 → DC を追うな。
16. 可視プリミティブ比率 < 50% → 大モデルを分割してカリング粒度を確保。
17. 最適化前に節（カリング/submission/待機/固定コスト）と側（CPU/GPU）を特定；待機節が高いならまず GPU 指標を見る。
18. すべての閾値は参照値：対象機材で「逐一オフ検証法」を 1 周して自分のベースラインを確立せよ。
