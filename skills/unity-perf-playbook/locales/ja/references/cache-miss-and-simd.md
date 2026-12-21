# SIMD とキャッシュメカニズム層プレイブック

> エンジン非依存の汎用プレイブック。すべての数値は経験ベースの参照値で、依存前に実機で再検証すること。
> 本編は**具体的な一手に落ちる**メカニズム・決定ルール・最適化パターンだけ扱う——命令セットの背景知識・ツール操作の詳細・コーパス索引は削り、結論と選定表のみ残す。

## 1. SIMD 最適化パターン

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **走査順 > データ構造**：連続配列の線形走査はツリー構造より CPU キャッシュにフレンドリー——小データ規模では線形スキャンが空間構造に勝つ。データをアクセス順に並べればヒット率が上がる（メカニズム層：jobs-dots.md §7.3）。
- **warp / SIMT の分岐発散**：warp 内の 32 スレッドは 1 命令を lockstep で実行する。if/else 両分岐を実行（非該当 lane はマスク）され、warp 内の `break` は効かない——分岐発散 = コスト倍増。GPU カーネル内では：**分岐を減らし算術を増やす**。GPU キャッシュは小さく大量並列でレイテンシを隠し、分岐予測は CPU より弱い。
- **numThreads の丸め**：ComputeShader のスレッドグループ数は 32/64 の整数倍が最良。尾部 warp の半載りを避ける（Mali アーキテクチャは例外——ディスパッチ粒度が違う）。
- **float4 タイリングと整列**：オブジェクト毎パラメータを float4 チャンネルへタイリング（URP モード）、頂点属性を float4 整列で配置（ES3.0）。読み込みが幅命令でかかり、ベクトル化可能になる。
- **DOTS 一言公式**：DOTS の便益 = キャッシュフレンドリー性 + SIMD + マルチスレッド + struct の GC 除去 + LLVM Burst、五つの積算。いずれか一本が欠ける（特にデータ配置の先行）と便益が割り引かれる——jobs-dots.md §Common Misconceptions 2「DOTS を入れれば速い」と相互検証。
- **分岐なしの書き方が SIMD/GPU フレンドリーな共通前提**：同一入力の純粋な算術組み合わせはコンパイラが自動ベクトル化でき（CPU 側の Burst/ISPC も同様にベクトル幅を埋め切る）、分岐付きの逐項判定版はベクトル化を直接殺す。教科書的案例：4.3 EvaluateSH9。

## 2. キャッシュメカニズム層の結論と TextureArray

> AoS/SoA メカニズム層：jobs-dots.md §7。GC 走査の prefetch/バッチング：scripts-gc.md §8。Texture L1 Miss <15% 閾値：thresholds.md §10。

- **Texture L1 Cache Miss < 15%（推奨上限）**。超過時の調査順序：フィルタリングモード（anisotropic/trilinear 無効化）→ Mipmap → 圧縮フォーマット（ASTC）。
- **小ファイルを大ファイルへマージ**すると IO prefetch の効果が得られる。エンジンのファイルハンドルはキャッシュされる。
- **経路探索系ワークロードの非クラスタアクセスが主要な cache-miss ボトルネック**：NodeStruct 84B → SoA 型分割への作り込みが有効。
- **TextureArray の失效メカニズムと留意点**（2.1）：

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 版 L17/L29 相互検証）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **価値の位置づけ**：TextureArray は**複数の異なるテクスチャを 1 draw call でブリンドし、状態切替を節約する**ためのもの——同質マテリアルのバッチ描画には正しい道具であり、それ自体で cache キラーではない。
- **失效メカニズム**：隣接ピクセルが Array レイヤを跨いでサンプリングすると、レイヤ切替ごとに texel ブロックを再取得——実測：地形 ID マップ方式（地面テクスチャ全部を TextureArray へ）で **Texture L1 Cache Miss が 77% まで上昇**（iPad Air 5。不使用時は下がる）。
- **留意点 1**：隣接ピクセルの Array ID が**高度に一致**する場合、array の状態切替節約を取り込めず、フルの cache コストだけ支払う——単一テクスチャまたはアトラス配置が適う。
- **留意点 2**：マテリアル別に draw を分割して ID 跨ぎの隣接ピクセルを減らす——同一画面領域のサンプリングを同一レイに収める。
- **留意点 3**：ID マップ方式は**単一テクスチャ配置**を優先し（複数の地面テクスチャを 1 枚の大きな画像/アトラスへ pack）、レイヤ切替サンプリングではなく UV offset を使う。本当に Array が必要な場合は Mipmap と圧縮フォーマットを組み合わせてレイヤ毎の texel 量を削減（閾値と調査チェーン：thresholds.md §10）。

## 3. Cache Miss ツールの選定

> 汎用方法論：**まず Memory Bound 占有率の高いことを確認 → 関数/DrawCall へ特定 → それからデータ配置とアクセスパターンを直す**。ツールが答えるのは「どこで miss するか」だけ。対策は §1・§2 のメカニズム層にある。

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 選定クイックリファレンス

| シナリオ | 第一候補 | 代替 |
|------|------|------|
| x86 デスクトップ/Editor の CPU miss 帰属 | VTune Memory Access | perf record |
| AMD Zen コンソール側 | uProf IBS（Zen 2+ のサンプリングは命令ストリームまで正確。`_LAT` で単一 miss の実レイテンシを直接得られる） | VTune（イベント劣化モードで使用可） |
| Linux での素早いトリアージ | まず perf stat で miss 率（**misses/references が ~5–10% を超えれば深掘りする価値あり**）、その後 record で関数とアセンブリ行まで | likwid |
| PMU なしの A/B 比較（CI/VM） | Cachegrind/Callgrind のソース行帰属。**レイアウト変更の前後の相対差分専用**とし、実機の絶対値と混ぜない | — |
| Unity の関数レベルのホットスポット入口 | Unity Profiler CPU モジュール（cache-miss カウンタ自体は無い。「どこか」に答える。**「なぜ」は VTune/uProf を併用**） | Deep Profiler |
| モバイルのテクスチャキャッシュ集約指標 | UWA GPU Counter（Texture L1 Cache Miss %。閾値：thresholds.md §10） | AGI System Profile |
| クロスプラットフォームの版間回帰アラーム | PerfDog（タイムライントレンドで劣化窓を特定し、UWA/Streamline で詳細キャプチャ。**アラームであり顕微鏡ではない**） | — |
| Mali/Adreno の DrawCall 級深層分析 | Streamline（non-root の Android でもキャプチャ可。タイムラインで counter と CPU/GPU pass を整列）/ AGI（キャッシュ挙動 counter） | Graphics Analyzer |

### 3.2 C# / .NET エコシステム

> C# ツールが答えるのは「どのマネージド関数が高いか」。ハードウェア counter の帰属には依然 VTune/uProf/perf が必要。Unity シナリオでは C# 層は Profiler+EventPipe、ハードウェアツールはネイティブ/エンジン層で入る。

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**：公式 .NET の CPU+メモリ分析で、ホット関数を GC/確保パターンと整列——「関数を絞り込んでハードウェアツールへ渡す」チェーンの第一環。L1/L2 miss カウンタは無い。
- **EventPipe 系（dotnet-trace / dotnet-counters / dotnet-gcdump）**：クロスプラットフォームの低オーバーヘッド計測で、ハードウェア PMC なし——「異常な GC 圧/確保レート」のような間接的な cache 信号向け。
- **BenchmarkDotNet HardwareCountersDiagnoser**：ベンチマークに埋め込んだ ETW ハードウェア counter で、ベンチマーク毎の L1/L2/L3 miss を報告——**C# 側で「cache miss を関数に帰属」に最も近いオープンソース経路**（Windows + ETW PMC）。
- **TraceEvent ライブラリ**：ETW/EventPipe の計測と処理を行う C# ライブラリ（PerfView の基盤）。独自ツールへの埋め込みに適す。BenchmarkDotNet なしで PMC counter を直接収集できる。
- **dotMemory**：マネージドヒープ分析——オブジェクトグラフサイズ、断片化、確保のホットスポット。いわゆる「キャッシュフレンドリー性の上流」。
- **結論**：C# 側の cache-miss 分析 = ETW PMC（Windows）または併用 perf/VTune（Linux）——単独のオープンソース完備車は無い。モバイルの Unity C# 層には ETW が無い——Unity Profiler + Deep Profiler で関数を絞り、ハードウェア miss 計数は実機側（UWA/Streamline）から取る。

## 4. 球面調和と EvaluateSH9 のベクトル化

> SH 完全リファレンス：メカニズム層の結論 + 基礎関数表 + コード + 隣接方式の選定表。SIMD ベクトル化の背景：§1。

### 4.1 直感と数学的定義

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **正体**：球上の関数 L(θ,φ)（ある方向からどれだけ光が来るか）を直交基礎関数の重み付き和として表現したもの——重みが係数。低周波の滑らかなライティングは最初の数バンドだけで足り、cubemap の数千 texel が 9〜27 個の数値に圧縮される。フーリエ級数の球面版。l = 周波分解能。
- **直交正規性が最も価値ある性質**：基礎関数のペア毎内積が δ になる——2 つの関数の内積は係数の要素毎内積に等しく、**射影 = 積の積分、畳み込み = 係数の乗算**（回転対称カーネルの下で）。ライティング数学が球サンプリングへ戻らない。
- **基礎関数表**：L0 定数 1 項。L1 線形 y/z/x 3 項（**Unity の軸順 [y,z,x]**、Geomerics 慣例——Wikipedia と違う。係数の移植に注意）。L2 二次 xy/yz/3z²−1/xz/x²−y² 5 項。次数 L までで **(L+1)²** 個の係数。次数を 1 つ上げるごとに 2L+1 個追加。グラフィックスでは実 SH を使う（係数を直接 float で保存）。
- **命名の罠**：文献では L1 を一階と称する場合と二階と称する場合がある（バンド数 vs l 値の数え方）——論文を読む前に表を確認。

### 4.2 適用場面

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH アンビエント / IBL**：cubemap を係数へ射影し、実行時に EvaluateSH(normal) で拡散照度を直接得る——環境マップのフルサンプリングを省略。
- **Light Probe**：Unity Light Probe は 1 プローブあたり 27 float 保存（係数 9 × RGB）。APV は同系のアップグレード（SH + SkyVisibility で動的スカイライトのオクルージョンに対応するが、動的光には非対応）。
- **PRT 事前計算ラジオシティの転送**：「入射光 → 出射」の転送演算子（影・相互反射）も SH へ射影。実行時 = 転送係数とライティング係数ベクトルの**内積**——動的光 + ソフト影 + 低周波相互反射をリアルタイムで。
- **高周波への拡張**：roughness 別バケットの reflection probe。3DGS の視点依存カラーを splat 毎の SH 係数として保存。
- **Triple-product のボトルネック**：2 つの SH 関数の乗算（visibility × radiance）に安い公式が無い。中至高周波では triple product が主要コストになる。
- **PI 事前除算の小手**：SH 領域でのコサイン畳み込みはバンド毎の定数乗算。APV は係数を PI で事前除算し、実行時 ALU を節約。

### 4.3 EvaluateSH9：分岐付き版からベクトル化版へ

<!-- source: …/articles/PRTGI1.md L80–130（参考 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

旧版は基礎関数毎に if チェンを歩き、ループ内で毎回フルの条件分岐ロジックを実行する：

```hlsl
// Old version - heavy branch logic
float SH(in int l, in int m, in float3 s) {
    if (l == 0) return kSHBasis0;
    if (l == 1 && m == -1) return kSHBasis1 * y;
    // ... 9 items, one if each
}
for (int shIndex = 0; shIndex < 9; shIndex++)
    contribution = SHProject(shIndex, dir) * totalRadiance * ...;
```

ベクトル化版——9 個の基礎関数値を一度に計算し、正規化定数との乗算を unroll、使用側は連続配列アクセス：

```hlsl
void EvaluateSH9(in float3 dir, out float sh[9]) {
    float x = dir.x, y = dir.y, z = dir.z;
    sh[0] = 1.0;                    // L0 constant
    sh[1] = y;  sh[2] = z;  sh[3] = x;          // L1 (Unity axis order)
    sh[4] = x * y;                              // L2
    sh[5] = y * z;
    sh[6] = 3.0 * z * z - 1.0;                  // Y_2^0, = 2z²-x²-y² (½ folded into constants)
    sh[7] = x * z;
    sh[8] = x * x - y * y;
    [unroll] for (int i = 0; i < 9; ++i)        // multiply normalization constants
        sh[i] *= kSHBasisCoef[i];
}
// Use site: one evaluation, contiguous array access
float shCoeffs[9];
EvaluateSH9(dir, shCoeffs);
[unroll] for (int i = 0; i < 9; ++i)
    contribution += shCoeffs[i] * totalRadiance * ...;
```

- **計算フロー**：基礎関数値（dir の多項式）→ kSHBasisCoef による正規化の unroll 乗算 → radiance/転送係数との要素毎乗算加算。全経路が乗算・減算・配列アクセス——**分岐なし**。
- **`3z²−1` の同値書き換え**：Y₂⁰ = (3z²−1)/2 の ½ を省略（定数へ畳み込み）、x²+y²=1−z²−x² を使って z² を採用し二乗を 1 つ節約。
- **なぜベクトル化するか（SIMD/GPU 両フレンドリー）**：9 個の基礎関数は同一 dir の純粋な算術組み合わせ——コンパイラが自動ベクトル化でき（float4 で xyz+定数を pack）、CPU 側の Burst/ISPC も同様。分岐付き版は 1 件ずつ l/m を判定してベクトル化を殺す。GPU では warp 均一でも if チェンが命令スロットを占有しレジスタ圧を上げる（warp/SIMT のメカニズム：§1）。基礎関数値は dir にのみ依存——一度計算して保存し再利用。内積段階は純粋な FMA パイプラインに退化する。

### 4.4 長所・短所と適用境界

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **長所**：極小の記憶域（27 float/probe vs cubemap の数千 texel）。安い評価（EvaluateSH9 一回 + 内積 ≈ 数十 FMA）。周波数領域数学（回転・畳み込み・加算・補間）がすべて係数空間で成立——プローブ間の係数線形補間で滑らかな遷移。
- **低周波の滑らかな信号にのみ適合**：アンビエント・拡散 GI・ソフト影・大規模相互反射は問題なし。**高周波の詳細（鋭い影境界・スペキュラハイライト・くっきりした投影パターン）は滲むかリンギングする**（Gibbs 現象）。
- **次数 vs 周波数の天井**：係数は (L+1)² で増殖し triple product コストも伴って上昇——実用のスウィートスポットは L2（9 係数）。L36 はオフライン/特殊ケース向け。
- **PRT の密度トレードオフ**：PRT データの増加 → probe 密度が APV より低い → 高周波 Diffuse を無視し半屋外向き。屋内の高周波には Surfel/Brick 系の補足構造が必要。
- **決定の一言**：**信号変化スケール ≥ probe 間隔 → SH で十分。probe 間隔より細かい周波数 → テクスチャ/キャッシュ路線**。

| ニーズ | 選択 | 理由 |
|------|------|------|
| 静的拡散 GI | Lightmap / APV | 最安のプローブ。APV は UV2 を回避 |
| 動的光 + 低周波相互反射 | PRT（SH 転送） | 内積でリアルタイム、L2 で十分 |
| 動的光の方向変化 | SH アンビエントの再射影 | 係数空間での回転/加算が安い |
| 鋭い影/スペキュラ | Shadowmap / reflection probe の cubemap | SH の高周波天井では不足 |
| 視点依存の外観 | splat 毎 SH（3DGS）/ BRDF 射影 | 標準的な方向関数表現 |

> SH 係数を 3D テクスチャ（RGB111110Float）として保存する際の CacheMiss トレードオフ：PRTGI1.txt L43。
