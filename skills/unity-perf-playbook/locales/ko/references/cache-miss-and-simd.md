# SIMD와 캐시 메커니즘층 플레이북

> 엔진 비종속 범용 플레이북. 모든 수치는 경험 기반 참조값으로, 도입 전에 실기 재검증.
> 본문은 **구체적 한 수로 착지하는** 메커니즘·결정 규칙·최적화 패턴만 다룬다——명령어셋 배경 지식·툴 조작 상세·코퍼스 색인은 덜어내고, 결론과 선정표만 남김.

## 1. SIMD 최적화 패턴

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **순회 순서 > 자료구조**: 연속 배열의 선형 순회는 트리 구조보다 CPU 캐시에 friendly——소규모 데이터에서는 선형 스캔이 공간 구조를 이김. 데이터를 접근 순으로 나열하면 hit rate 상승 (메커니즘층: jobs-dots.md §7.3).
- **warp / SIMT 분기 발산**: warp 내 32 스레드는 1 명령을 lockstep으로 실행. if/else 양 분기를 실행하고 (해당 없는 lane은 마스크), warp 내 `break`는 통하지 않음——분기 발산 = 비용 2 배 이상. GPU 커널 내부에서는: **분기를 줄이고 산술을 늘린다**. GPU 캐시는 작고 대규모 병렬로 레이턴시를 숨기며, 분기 예측은 CPU보다 약함.
- **numThreads 반올림**: ComputeShader 스레드 그룹 수는 32/64의 정수배가 최적. 꼬리 warp의 반채움을 피할 것 (Mali 아키텍처는 예외——dispatch granularity이 다름).
- **float4 타이일링과 정렬**: 오브젝트별 파라미터를 float4 채널에 타이일링 (URP 모드), 정점 속성을 float4 정렬로 배치 (ES3.0). 읽기가 wide 명령으로 걸리고 벡터화 가능해짐.
- **DOTS 한 마디 공식**: DOTS 편익 = cache-friendly + SIMD + 멀티스레드 + struct의 GC 제거 + LLVM Burst, 5 개의 누적. 하나라도 빠지면 (특히 데이터 배치 선행) 편익이 할인된다——jobs-dots.md §Common Misconceptions 2 "DOTS를 넣으면 빠르다"와 상호 검증.
- **분기 없는 작법 = SIMD/GPU friendly의 공통 전제**: 동일 입력의 순수 산술 조합은 컴파일러가 자동 벡터화할 수 있고 (CPU측 Burst/ISPC도  벡터 폭을 채움), 분기 있는 항별 판정 버전은 벡터화를 직접 죽임. 교본 사례: §4.3 EvaluateSH9.

## 2. 캐시 메커니즘층 결론과 TextureArray

> AoS/SoA 메커니즘층: jobs-dots.md §7. GC 스캔 prefetch/배칭: scripts-gc.md §8. Texture L1 Miss <15% threshold: thresholds.md §10.

- **Texture L1 Cache Miss < 15% (권장 상한)**. 초과 시 조사 순서: filtering 모드 (anisotropic/trilinear 무효화) → Mipmap → 압축 포맷 (ASTC).
- **소형 파일을 대형 파일로 merge**하면 IO prefetch 효과를 얻음. 엔진의 파일 핸들은 캐시된다.
- **경로 탐색계 워크로드의 non-clustered 접근이 주요 cache-miss bottleneck**: NodeStruct 84B → SoA형 분할 재작업이 유효.
- **TextureArray 실패 메커니즘과 유의점** (§2.1):

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 판 L17/L29 상호 검증）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **가치의 위치**: TextureArray는 **서로 다른 복수 텍스처를 1 draw call로 blend하고 state switch를 절약**하는 것——동질 material의 batch draw에는올바른 도구이고, 자체로 cache 킬러는 아니다.
- **실패 메커니즘**: 인접 픽셀이 Array 레이어를 cross해 샘플링하면, 레이어 switch마다 texel 블록을 재취득——실측: 지형 ID 맵 방식 (바닥 텍스처 전체를 TextureArray로)으로 **Texture L1 Cache Miss가 77%까지 상승** (iPad Air 5. 미사용 시 하락).
- **유의점 1**: 인접 픽셀의 Array ID가 **고도 일치**하면 array의 state switch 절약을 취하지 못하고 full cache 비용만 지불——단일 텍스처 또는 아틀라스 배치가 적합.
- **유의점 2**: material별로 draw를 분할해 ID-cross 인접 픽셀을 감소——동일 화면 영역의 샘플링을 동일 레이어에담아둔다.
- **유의점 3**: ID 맵 방식은 **단일 텍스처 배치** 우선 (복수 바닥 텍스처를 1 장의 큰 이미지/아틀라스로 pack), 레이어 switch 샘플링이 아니라 UV offset 사용. 정말 Array가 필요하면 Mipmap과 압축 포맷을 조합해 레이어별 texel량을 절감 (threshold와 조사 체인: thresholds.md §10).

## 3. Cache Miss 툴 선정

> 범용 방법론: **먼저 Memory Bound 점유율이 높음을 확인 → 함수/DrawCall로 특정 → 그 다음 데이터 배치와 접근 패턴을 고침**. 툴이 답하는 건 "어디서 miss하는가"뿐. 대응은 §1·§2의 메커니즘층에 있다.

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 선정 쿼릭 레퍼런스

| 시나리오 | 1 후보 | 대안 |
|------|------|------|
| x86 데스크톱/Editor의 CPU miss 귀속 | VTune Memory Access | perf record |
| AMD Zen 콘솔측 | uProf IBS (Zen 2+ 샘플링은 명령 스트림까지 정확. `_LAT`로 단일 miss의 실제 레이턴시를 직접 획득) | VTune (이벤트 degraded 모드에서도 사용 가능) |
| Linux에서의 빠른 트리아지 | 먼저 perf stat으로 miss율 (**misses/references가 ~5–10% 초과면 파고들 가치 있음**), 그 다음 record로 함수와 어셈블리 라인까지 | likwid |
| PMU 없는 A/B 비교 (CI/VM) | Cachegrind/Callgrind의 소스 라인 귀속. **레이아웃 변경 전후 상대 차이 전용**으로 하고, 실기 절대값과 섞지 말 것 | — |
| Unity 함수 레벨 hotspot 진입구 | Unity Profiler CPU 모듈 (cache-miss 카운터 자체는 없음. "어디"에 답함. **"왜"는 VTune/uProf 병용**) | Deep Profiler |
| 모바일 텍스처 캐시 집약 지표 | UWA GPU Counter (Texture L1 Cache Miss %. threshold: thresholds.md §10) | AGI System Profile |
| 크로스플랫폼 버전 간 회귀 알람 | PerfDog (타임라인 추세로 열화 구간 특정, UWA/Streamline으로 상세 캡처. **알람이지 현미경이 아님**) | — |
| Mali/Adreno의 DrawCall급 심층 분석 | Streamline (non-root Android에서도 캡처 가능. 타임라인으로 counter와 CPU/GPU pass 정렬) / AGI (캐시 거동 counter) | Graphics Analyzer |

### 3.2 C# / .NET 에코시스템

> C# 툴이 답하는 건 "어떤 managed 함수가 높은가". 하드웨어 counter 귀속에는 여전히 VTune/uProf/perf 필요. Unity 시나리오에서 C#층은 Profiler+EventPipe, 하드웨어 툴은 네이티브/엔진층에서 진입.

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**: 공식 .NET CPU+메모리 분석으로, hotspot 함수를 GC/할당 패턴과 정렬——"함수를 좁혀 하드웨어 툴로 넘기는" 체인의 첫 고리. L1/L2 miss 카운터는 없음.
- **EventPipe계 (dotnet-trace / dotnet-counters / dotnet-gcdump)**: 크로스플랫폼 저-overhead 측정으로, 하드웨어 PMC 없음——"비정상적 GC 압력/할당레이트" 같은 간접적 cache 신호용.
- **BenchmarkDotNet HardwareCountersDiagnoser**: 벤치마크에 내장한 ETW 하드웨어 counter로, 벤치마크별 L1/L2/L3 miss 보고——**C#측에서 "cache miss를 함수에 귀속"에 가장 가까운 오픈소스 경로** (Windows + ETW PMC).
- **TraceEvent 라이브러리**: ETW/EventPipe 측정과 처리를 담당하는 C# 라이브러리 (PerfView의 기반). 독자 툴 내장에suit. BenchmarkDotNet 없이 PMC counter 직접 수집 가능.
- **dotMemory**: managed heap 분석——오브젝트 그래프 크기, 파편화, 할당 hotspot. 이른바 "cache-friendly의 상류".
- **결론**: C#측 cache-miss 분석 = ETW PMC (Windows) 또는 병용 perf/VTune (Linux)——단독 완비 오픈소스 차량은 없음. 모바일 Unity C#층에는 ETW가 없음——Unity Profiler + Deep Profiler로 함수를 좁히고, 하드웨어 miss 카운트는 실기측 (UWA/Streamline)에서 acquisition.

## 4. 구면 조화와 EvaluateSH9의 벡터화

> SH 완전 레퍼런스: 메커니즘층 결론 + 기초함수표 + 코드 + 인접 방식 선정표. SIMD 벡터화 배경: §1.

### 4.1 직감과 수학적 정의

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **정체**: 구 위의 함수 L(θ,φ) (어떤 방향에서 얼마나 빛이 오는가)를 직교 기초함수의 가중합으로 표현한 것——가중치가 계수. 저주파의 매끄러운 라이팅은 첫 몇 band면 충분하고, cubemap의 수천 texel이 9~27개 수치로 압축된다. 푸리에 급수의 구면판. l = 주파수 분해능.
- **직교 정규성이 가장 값진 성질**: 기초함수 쌍별 내적이 δ가 됨——2 개 함수의 내적이 계수의 요소별 내적과 같아지고, **투영 = 적분, 콘볼루션 = 계수의 곱셈** (회전 대칭 커널 아래에서). 라이팅 수학이 구 샘플링으로 돌아가지 않는다.
- **기초함수표**: L0 상수 1 항. L1 선형 y/z/x 3 항 (**Unity 축 순서 [y,z,x]**, Geomerics 관례——Wikipedia와 다름. 계수 이식 시 주의). L2 이차 xy/yz/3z²−1/xz/x²−y² 5 항. 차수 L까지 **(L+1)²**개 계수. 차수를 1 올리 때마다 2L+1개 추가. 그래픽스에서는 실 SH를 사용 (계수를 직접 float으로 보존).
- **명명 함정**: 문헌에서 L1을 1 계라고 하는 경우와 2 계라고 하는 경우가 있다 (band 수 vs l 값 세는 방식)——논문을 읽기 전에 표를 확인할 것.

### 4.2 적용 장면

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH 앰비언트 / IBL**: cubemap을 계수로 투영하고, 런타임에 EvaluateSH(normal)으로 확산 조도를 직접 획득——환경맵 full 샘플링 생략.
- **Light Probe**: Unity Light Probe는 프로브당 27 float 보존 (계수 9 × RGB). APV는 같은 계열의 업그레이드 (SH + SkyVisibility로 동적 스카이라이트 occlusion에 대응하지만, 동적 조명에는 미대응).
- **PRT 사전 계산 radiosity 전송**: "입사광 → 출사" 전송 연산자 (그림자·상호 반사)도 SH로 투영. 런타임 = 전송 계수와 라이팅 계수 벡터의 **내적**——동적 조명 + 소프트 그림자 + 저주파 상호 반사를 실시간에.
- **고주파로의 확장**: roughness별 bucket의 reflection probe. 3DGS의 시점 의존 컬러를 splat별 SH 계수로 보존.
- **Triple-product bottleneck**: 2 개 SH 함수의 곱셈 (visibility × radiance)에싼 공식이 없다. 중~고주파에서는 triple product이 주요 비용.
- **PI 사전 나눗셈 아주 자잘한 기교**: SH 영역에서의 코사인 콘볼루션은 band별 상수 곱셈. APV는 계수를 PI로 사전 나누어 런타임 ALU를 절약.

### 4.3 EvaluateSH9: 분기 있는 버전에서 벡터화 버전으로

<!-- source: …/articles/PRTGI1.md L80–130（참고 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

구 버전은 기초함수별로 if 체인을 걷고, 루프 내부마다 매번 full 조건 분기 로직을 실행한다:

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

벡터화 버전——9 개의 기초함수값을 한 번에 계산하고, 정규화 상수 곱셈을 unroll하며, 사용측은 연속 배열 접근:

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

- **계산 플로우**: 기초함수값 (dir의 다항식) → kSHBasisCoef에 의한 정규화 unroll 곱셈 → radiance/전송 계수와의 요소별 곱셈 덧셈. 전 경로가 곱셈·뺄셈·배열 접근——**분기 없음**.
- **`3z²−1`의 등식 재작성**: Y₂⁰ = (3z²−1)/2의 ½을 생략 (상수에 fold), x²+y²=1−z²−x²를 사용해 z²를 채택하고 제곱을 1 개 절약.
- **왜 벡터화하는가 (SIMD/GPU 양쪽 friendly)**: 9 개 기초함수는 동일 dir의 순수 산술 조합——컴파일러가 자동 벡터화 가능 (float4로 xyz+상수를 pack), CPU측 Burst/ISPC도. 분기 있는 버전은 건별 l/m을 판정해 벡터화를 죽임. GPU에서는 warp 균일이어도 if 체인이 명령 슬롯을 점유해 레지스터 압력을 올림 (warp/SIMT 메커니즘: §1). 기초함수값은 dir에만 의존——한 번 계산해 보존하고 재사용. 내적 단계는 순수 FMA 파이프라인으로퇴화한다.

### 4.4 장단점과 적용 경계

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **장점**: 극소 기억역 (27 float/probe vs cubemap 수천 texel).싼 평가 (EvaluateSH9 1 회 + 내적 ≈ 수십 FMA). 주파수 영역 수학 (회전·콘볼루션·덧셈·보간)이 모두 계수 공간에서 성립——프로브 간 계수 선형 보간으로 매끄러운 전환.
- **저주파 매끄러운 신호에만 적합**: 앰비언트·확산 GI·소프트 그림자·대규모 상호 반사는 문제 없음. **고주파 상세 (날카로운 그림자 경계·스펙큘러 하이라이트·선명한 투영 패턴)은 번지거나 링잉한다** (Gibbs 현상).
- **차수 vs 주파수 천장**: 계수는 (L+1)²로 증식하고 triple product 비용도 동반 상승——실용 스위트스팟은 L2 (9 계수). L36은 오프라인/특수 케이스용.
- **PRT 밀도 트레이드오프**: PRT 데이터 증가 → probe 밀도가 APV보다 낮음 → 고주파 Diffuse를 무시하고 반옥외향. 옥내 고주파에는 Surfel/Brick계 보충 구조 필요.
- **결정의 한 마디**: **신호 변화 스케일 ≥ probe 간격 → SH로 충분. probe 간격보다세밀한 주파수 → 텍스처/캐시 노선**.

| 니즈 | 선택 | 이유 |
|------|------|------|
| 정적 확산 GI | Lightmap / APV | 최저가 프로브. APV는 UV2 회피 |
| 동적 조명 + 저주파 상호 반사 | PRT (SH 전송) | 내적으로 실시간, L2로 충분 |
| 동적 조명의 방향 변화 | SH 앰비언트 재투영 | 계수 공간에서의 회전/덧셈이 저렴 |
| 날카로운 그림자/스펙큘러 | Shadowmap / reflection probe cubemap | SH 고주파 천장으로 부족 |
| 시점 의존 외양 | splat별 SH (3DGS) / BRDF 투영 | 표준적 방향함수 표현 |

> SH 계수를 3D 텍스처 (RGB111110Float)로 보존할 때의 CacheMiss 트레이드오프: PRTGI1.txt L43.
