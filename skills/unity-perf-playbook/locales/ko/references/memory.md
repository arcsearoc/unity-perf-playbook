# Unity 메모리 최적화 플레이북

> 엔진 비종속 범용 방법론으로, 개별 프로젝트에 묶이지 않는다. 모든 threshold는 경험 기반 참조값이며, 프로젝트 실측으로 반드시 재검증.

## ① 메모리 메트릭스 분류학

### 1.1 4 층 구조

Unity는 시스템 위에서 도는 엔진이다: asset의 실체는 Native/그래픽스측에 얹히고, Mono heap은 경량 "shell" 오브젝트만 가진다 (Texture의 픽셀 데이터는 Mono에 없음——Class header만 있음). 메모리는 먼저 4 층으로 나눠 읽고, 이어서 최적화를 이야기한다:

1. **Mono heap (매니지드 확보)**: C#/Lua측 오브젝트. Total / Used / Reserved를 본다: Reserved가 착실하게 상승 = leak 신호. GC는 빈 영역만 넓힐 뿐, 총량까지 돌려주지 않음. heap이 줄어드는지는 백엔드 의존 (경험 기반 결론): Mono 2.x는 오르기만 함. .NET 4.x와 IL2CPP는 줄어들 수 있지만 잦지 않고, 시스템층 (PSS)이 즉시 추종하리라는 보장은 없음.
2. **Native 메모리**: 엔진과 서드파티 플러그인의 C++ 확보——Mesh, Font, 오디오, R&W 텍스처의 CPU 복사, Material, Shader 실체 등.
3. **그래픽스 리소스 (GfxDriver)**: 대부분 텍스처 + 정점/인덱스 버퍼로, RenderTarget과 드라이버급 버퍼 제외. 실기에서는 GPU 드라이버가 확보하고, 벤더마다 규약이 다름 (GL mtrack / Gfx dev는 칩과 OS 버전에 따라 변화. 일부 버전은 이중 계상해 읽값을 팽창시킴).
4. **시스템 메모리**: iOS는 Footprint (= Dirty + Compressed, Apple 권장 지표). Android는 PSS (공유 페이지 안분. VSS ≥ RSS ≥ PSS ≥ USS). 시스템층이 최종 심판.

### 1.2 크로스 규약 변환과 읽기 규칙 (경험 기반 참조값)

- PSS 증분은 엔진 기록 증분의 약 **1.5~2 배**: 엔진 +4MB의 텍스처가 PSS에서는 +6~8MB가 될 수 있음. OS와 드라이버가 결정.
- **Profiler가 보합인데 PSS만 계속 상승** → 엔진 밖 leak (서드파티 라이브러리 / Lua VM / 네이티브 플러그인)——Profiler는 그런 식의 확보가 안 보임.
- PSS가 Reserved를 초과하는 것은 정상. 2 배에 가까우면 서드파티 라이브러리가 너무 큰 신호.
- 상세 뷰 읽기: **큰 Assets = 로드/참조 많음. 큰 Scene Memory = 인스턴스화/new 많음**——최적화 방향이 다름 (하나의 asset은 instantiated되지 않고 참조만인 경우가 있고, Mesh가 양쪽에 나오는 것은 정상).
- Shader 메모리의 이전 뷰: CreateGPUProgram 시점에 Native 실체가 GPU측 데이터가 됨——리소스 목록에서 Shader가 줄면서 시스템층 GFX가 늘어드는 것은 정상적인 이전이지, leak이 아님.

### 1.3 peak·상주·단조 leak의 변별

- 3 개의 형태: **peak** (단발의 큰 확보가 밀어올리고 안 내려옴), **상주** (정당한 상주 재사용/로드 캐시), **단조 leak** (라이프사이클 커브가 계속 오르기만 함).
- 판정의 오류 둘: ① 씬 입실/퇴실로 완전히 안 돌아옴 (+40이 30MB로 돌아옴) ≠ leak. ② Profiler는 정상 복귀했는데 PSS가 안 돌아옴 ≠ leak (OS 캐시 정책과 LMK 기구).
- 권장 기법: asset **라이프사이클** 커브 + **씬 페어 비교** (동일 씬: 증분 비교. 이종 씬: 공통 asset이 전부 의도적 상주인가?) + 2 씬의 **왕복 전환**으로 PSS 변동이 수렴하는지 보기. 지속 증가는 서드파티 플러그인 leak 의심 (엔진 자체보다 확률 높음).
- **수동 컨테이너 캐시가 한 번도 Clear되지 않는 것**이 "우상향" 커브의 주인자——컨테이너에 한 번 참조되면, 모든 unload API가 no-op이 됨.
- **카운트 peak > 1**은 중복 의심 (동일 프레임에 동일 asset 복수 존재). 실무에서는 2~3 복사본은 highly 의심——메모리 영향이 작아도 로드를 늦춤.

### 1.4 예산과 OOM 리스크 티어 (경험 기반 참조값. 실기로 검증)

중위 디바이스의 사용 가능 메모리는 ~4~6GB지만, 단일 프로세스에는 여전히 하드 실이 있다:

- **iOS**: Footprint가 Limit 선에 접근 → 메모리 경고 → 경고 반복으로 해소되지 않으면 kill (불투명 정책. 유일한 레버는 Dirty 감소). 실측 크래시선은 4GB+ 디바이스 ~1.8GB (entitlement로 인 상한). 동일 RAM 티어 내 크래시율 ~50%~80%로, RAM이 많을수록 높음——red line은 최저 지원기 티어에서 설정.
- **Android**: LMK가 oom_adj 우선순위로 프로세스 kill. 채널 요건은 대부분 PSS <200MB 요구.
- **엔진측 red line**: Reserved Total <150MB (시스템 라이브러리 포함해 패키지 전체 <200MB 유지). 내역 참조: 텍스처 50 / 메시 20 / 애니메이션 클립 15 / 오디오 클립 15 / **Mono heap 40** / 기타 10 (MB). 모바일 Total Mono peak <40MB. 개발기는 엄격하게.
- 단일 heap 확보 **>2MB는 경계, >8MB는 회피**——peak를 박증시키고 안 내려옴.

## ② 텍스처 & 오디오 메모리와 압축

### 2.1 왜 압축하는가: 메모리와 대역 두 장군

텍스처 압축은 둘을 해결한다: **메모리** (RGBA32는 4 bytes/pixel. 2048²로 16MB)와 **대역** (발열의범인, 버스 bottleneck). 알고리즘 본질은 "고정 레이트 비가역 벡터 양자화": 4×4 픽셀 블록을 고정 바이트 수의 블록으로 인코드 (일반 2~8bpp). 인코드는 느려도 좋음 (pack 시 1 회)인데, 디코드는 임의 픽셀 접근을 받쳐야 한다——이것이 PNG/JPG를 그대로 텍스처 포맷으로 못 쓰는 이유.

### 2.2 포맷군과 선정 결정

- **ETC군** (Android 표준): ETC1은 4bpp로 alpha 없음. ETC2는 ES3.0/GL4.3+ 필요로, RGBA 8bpp, 1-bit 컷아웃 alpha 4bpp. ETC2 없는 구형 디바이스 (GLES2.0)는 런타임에 RGBA32로 폴백——**메모리도 로드도 4× 손실**.
- **DXT/BC군** (PC/Windows): BC1/BC3 빈출. BC7은 더 고품질이지만 디코드가 무거움.
- **PVRTC** (Apple/PowerVR 계보): 블록 기반 아님——저주파 +변조 혼합, 4bpp부터. 저주파성 때문에 **고주파 상세 맵에 부적합**. NPOT 서포트는 제한적 (Apple 규정).
- **ASTC** (현대 범용 default): 128-bit 블록, 가변 4×4~12×12 픽셀 블록 (3:1~27:1). alpha/HDR/NPOT 대응, 특허 속박 없음. Android 5.0+와 iOS A8+ 커버리지 높음. 디코드 시간이 다소 김.

**선정 규칙 (모바일 실측 참조)**:

| 용도 | 권장 |
|---|---|
| alpha 없는 컬러 | ASTC 8x8 (6x6보다 ~45% 작고, 품질은 ETC2 4bpp보다 위) |
| 노말맵 | ASTC 5x5 (요구 엄격하면 4x4. 일부 실측은 ETC2 4bpp 추천——자체 측정) |
| 얼굴/바닥, 고요구 | ASTC 6x6 |
| alpha 있음 (이펙트/UI) | ASTC 5x5 (요구 엄격하면 4x4. 성긴 alpha 채널은 ETC2 8bpp로 되돌려도 됨) |

- **Alpha 규율**: alpha가 필요 없는 이미지는 Import의 Alpha Source를 None으로——품질은 24-bit 상당. default 채움에 주의——"검정" default면 ETC는 A=0 읽이고 **ASTC는 A=1 읽**. Shader측 default도 맞춤.
- **플랫폼별 패키징**: iOS와 Android 포맷을 나눠 출하. 섞으면 양끝이 타협. 품질이 비슷할 때는 RGBA16보다 하드웨어 압축 우선.
- **POT 우선**: 2의 거듭제곱은 블록 기억에 유리. NPOT는 하드웨어 서포트 있는 포맷에서는 돌지만, 내부에서 stretch/padding됨.

### 2.3 ASTC 대역 계산 패턴

16 바이트 ASTC 1 읽기가 더 많은 texel을 커버하고 (같은 폭 RGBA32는 4개뿐), 캐시 hit율도 뜀——**디코드 시간과 대역의 교환은 이득**으로, 특히 대역 민감한 모바일 SoC에서. 반례 경고: 일부 저사양기가 특정 ASTC를 소프트 디코드로 크래시 또는 열화——디바이스 커버리지 실측 필요.

### 2.4 Mipmap 편익 > 압축: 고르기 전 계산

- Mipmap은 메모리 **×1.33** (가산분)를 내지만, level skip 샘플링으로 대역을 크게 줄이고 캐시 hit를 올림——**3D 씬 텍스처에서는, Mipmap 복합 편익이 보통 더 공격적인 압축 포맷을 넘어섬**.
- **UI 텍스처는 Mipmap 불필요**: 활성화는 1/3 메모리 낭비와 로드 감속. 감사 시 Mipmap 순으로 정렬해 UI 이미지를 찾음.
- **Texture Streaming 요점** (상급. 함정 많음): **코드**로 활성화해야 함 (Editor 체크는 실기에서 무효). Budget default 512MB지만 중저사양은 ~200MB 내로 설정——Budget은 cap이 아님. **Max Level Reduction이 Budget에 우선** (2로 설정하면 Mip0/1을 최대 drop). 영향은 AB/Resources에서 즉시 로드되는 Gfx측 asset만 (R&W의 CPU 복사는 무영향). UI에서는 무효화하고, 컨트롤러는 씬 카메라에만 부여. unload는 수동 trigger (카메라를 돌려도 즉시 다운그레이드하지 않음——버그로 오독되기 쉬움). 프로젝트 말기 도입은 리스크 있음——조심 Evaluation.

### 2.5 픽셀 밀도 정의와 초과 사양 텍스처 거버넌스

- **픽셀 밀도 정의**: 변 1 미터 Cube가 써야 할 텍스처 사이즈——**씬 제작 초기에 정의**해 아트 사양에 쓰고, 나중에 텍스처마다 구급 대응하는 것을 피함.
- 거버넌스 순서: **먼저 중복, 다음 포맷**. 먼저 2~3의 카운트 peak (중복 pack) 확인, 이어서 포맷: 고해상 RGBA16 → 품질이 허용하면 하드웨어 압축. 단일 2048² 텍스처가 16MB인데, 6만 삼각형의 씬 메시는 10MB 미만에도 들어가는 일이 often——텍스처는 메모리의 무게급 (asset 메모리가 총량의 70%+, 라는 규약).
- 경험 목표: 모바일 텍스처 내역 ≤50MB (실측 사례 1건이 87MB에서 50MB 이하로 거버넌스).
- **Read/Write는 텍스처 2 배** (CPU 복사). 불필요하면 글로벌 off. Crunch는 디스크를 줄이지만, R&W면 마찬가지로 전개 복사가 더해짐.

### 2.6 NPOT와 다운그레이드 함정 (디바이스 규약)

- **ASTC + Mipmap + NPOT**는 일부 디바이스에서 RGBA32로 다운그레이드——메모리 **×4** (확정 결론). PVRTC NPOT 제한은 플랫폼 규정.
- Alpha8/R8 이중 함정: 구버전에서 비대응 → RGBA32 폴백 ×4. 일부 Mali 기종의 Swizzle 오식별 문제도 ×4.
- 극단한 산수: 300²를 512² ETC2-RGBA로 올리면 300² RGBA16을 넘을 수 있음——올리기 전 계산.
- Cubemap = Texture2D 6 장으로 계상. 메모리는 소스 파일 사이즈와 독립이고, **픽셀 수 × 포맷**으로만 결정.
- Editor Profiler의 텍스처 메모리는 실기의 ~2 배——모든 포맷 산수는 실기로 읽음.

### 2.7 오디오 메모리와 포맷 트레이드오프

오디오는 Reserved Total 내 고정 내역 (~15MB 경험 참조)으로, 대부분은 디코드된 샘플과 미들웨어 뱅크에 있다:

- **Built-in audio의 Load Type 티어**: **Streaming** = 극소 메모리지만 CPU 높음. **Decompressed On Load** = 전투에서 고빈도 재생되는 단 이펙트 (메모리가 bottleneck이 아니면 먼저 CPU를 지킴). 범용 default = Preload Audio Data 체크를 끄고, Android는 per-platform Override + Streaming. 즉시 재생되지 않는 곡 (BGM): Load In Background 체크.
- **포맷 2 분**: WAV는 단 이펙트용 (Compressed in Memory와 Vorbis 설정으로 메모리 소). MP3는 긴 BGM용 (패키지 소)——**패키지 사이즈와 메모리는 양립 불가**. 패키지 / 메모리 / 로드 속도 / 런타임 압축으로 트레이드오프.
- **FMOD**: Android에서 LoadBank의 뱅크 패스가 `file:///android_asset`로 시작하면 블로킹 로드에서 heap 확보가 heavy해짐——스트리밍 패스로 로드. loadSampleData가 없으면 뱅크 메타데이터 자체는 작음 (프로젝트 전체 오디오 heap 확보가 1~2MB 규모까지 압축), 샘플은 스트림. RuntimeManager 참조 카운트 unload가 전 뱅크를 반드시 unload하지 않음——핫 업데이트 전 전량 clearbank 후 load.
- **Wwise**: 메모리 증대의 3 결정 요인——버전 (동적 메모리 관리 유무), asset 로드 모드 (메모리 로드는 계상. 스트림 로드는 IO 경유로 계상되지 않음), 코덱 선택. 셋 모두 동봉 Profiler에 보임. 높은 trigger 빈도/빠른 응답에는 PCM/ADPCM. Vorbis는 CPU 처리 시간에 의한 레이터시를 더할 수 있음. 긴 파일 스트리밍은 Zero Latency + 큰 prefetch로 레이터시 감소 가능 (단일 파일에 대한 과도한 prefetch는 오히려 에러).
- **읽기**: 오디오 메모리는 Profiler Simple 뷰의 FMOD 엔트리에 단독으로 열거되고, Reserved Total 내역 계산식 (§1.4)에 계상됨. Lua/매니지드측에서는 안 들림——오디오 증대는 먼저 시스템 규약과 미들웨어 Profiler 확인.

## ③ asset 라이프사이클과 참조 카운트

### 3.1 3 층 아이덴티티와 링크 절단 모델

- 3 층 아이덴티티: **GUID** (디스크 위 파일) → **LocalID** (패키지 내 위치) → **InstanceID** (런타임 오브젝트).
- `AssetBundle.Unload(false)`는 LocalID→InstanceID 링크를 끊음: 오브젝트는 남지만 고향을 잃음——**동일 asset 재로드가 제2 InstanceID를 재구축**——오래된 오브젝트가 쓸려나가지 않으면 "고스트 텍스처 / 중복 asset"이 남음.
- 의존 AB와 그 사용자는 함께 메모리에 있어야 함 (의존 asset은 의존 패키지의 SerializedFile로 address됨)——"로드 후 즉시 Unload(false)로 의존 패키지를 빼는 것"은 오류. 전형 증상: 입장을 몇 번 한 후 이펙트가 텍스처를 잃음.

### 3.2 Unload 선정: false / true / RUUA

- **Unload(false)**: 링크를 끊고 오브젝트 유지. 메모리 절약은 제한적이고, 재로드 중복이 생기기 쉽고, C# 참조 1개로 "leak" 취급 (RUUA는 참조된 오브젝트를 못 살림).
- **Unload(true)**: 오브젝트째 Destroy——높음 (생존 오브젝트 전량이 Destroyed됨). 씬 패키지는 즉시 unload 불가.
- **LZ4 시대의 합의 반전**: LZ4에서 Unload(false)가 유지하는 메모리는 미량 (header만 읽고, full 전개 없음). false의 절약이 작아지고, 중복과 hitch의 코스트가 올라감——**권장: 자체 참조 카운트 + Unload(true)**.
- 해제 순서: `Destroy objects → AB.Unload → UnloadUnusedAssets`.
- **의존 패키지는 즉시 unload하지 않음**: 전 씬 로드 → LoadLevelAsync → 통일 Unload. 단, 이후 다른 데서 의존되지 않아야 함.

### 3.3 참조 카운트 프레임워크 요점

- 통일 load/unload 엔트리 + 참조 카운트 (흩어진 load 지점까지 통달). **동일 asset은 항상 정확히 1 회 로드**.
- **카운트 0에서 수 초 지연 해제**로 경계 thrash 방지 (씬 전환을 가로지르는 load/unload 반복).
- Addressables계의 address 방식은 Release/Handle을 반드시 페어로: Load 플로우를 거치지 않은 참조 (예: Prefab 내에서 직접 참조되는 Sprite)는 Release가 "not previously aware"를 보고. 인스턴스에 대한 ReleaseInstance는 마지막에 Destroy만.
- unload 타이밍 2 패턴: 프레임 분산 큐 폴링. 또는 카운트 0에서 X 초 후 능동 sweeping.

### 3.4 RUUA (Resources.UnloadUnusedAssets)의 진짜 코스트

- 5 단 플로우 중 "정적 참조 스캔 + 의존 마킹"에서 시간 ~90%. 단일 호출로 **300~2000ms**.
- **"위장 비동기"**: 프레임 분산은 Cleanup 단계만 분할. 마킹 단계는 여전히 단일 프레임의 무게급.
- 타이밍: LoadScene은 내부에서 1 회 수행——직후 수동 호출하면 중복. 구 additive 씬 unload 후 1 회가 적정. MMO식으로 **5~10 분**마다면 충분. 규칙적 고빈도 호출 (프레임의 반까지)은 흔한 로드 시간의 대원.
- **lowMemory 콜백 안에서 RUUA를 호출하는 것이 빈번한 실수** (일시 오브젝트를더 확보해 역효과)——저메모리 긴급시는 겨냥한 UnloadAsset / Unload(true) 사용.

### 3.5 unload semantics군과 "unload 불가" 리스트

- GameObject 삭제는 Material과 Texture를 **삭제하지 않음**. DestroyImmediate도 동일——수동 Destroy 또는 RUUA 대기.
- `UnloadAsset`은 **디스크 raw asset**에만 작용: Sprite를 unload해도 Texture에는 못 건드림. SpriteAtlas 내부에서 생성되는 sactx 텍스처는 unload 불가 (수단: 참조 클리어 후 RUUA, 또는 아틀라스 단독 pack 후 Unload(true)).
- 코드 `new`의 Texture/Mesh/Material은 GO와 함께 안 죽음——명시적 Destroy 필요.
- 메시를 방출하는 파티클의 임시 메시는 참조 없음——RUUA뿐.
- **default 수정이 아님**: 메모리 상승 → `GC.Collect + UnloadUnusedAssets`에 손을 뻗음——GC는 Mono 총량을 내리지 않고 빈 영역만 넓힘. RUUA는 1 호출 수 초를 먹을 수 있고 참조 오브젝트를 못 살림. 양자 모두 대응치료——먼저 참조와 라이프사이클 분석.

### 3.6 상주 관리와 leak 특정

- 상주 정당화: 로비 씬 asset/폰트/Shader 등의 상주는 **의식적** 관리 필요——내버려 두면 썩음. 로비 씬 asset은 AB와 부팅 플로우 직접 참조 양쪽에 살아남아, 자연히 중복됨.
- 3 개의 leak 탐침: 라이프사이클 트렌드 / 동일종 증분·이종 동일성 / 프레임을 가로지르는 샘플 비교. 긴 테스트는 실제 플레이어션 이상의 길이로.
- leak을 "작다"고 잘라내지 않음. Mono측 특정은 스냅샷 diff + 역방향 콜스택 (상위 1~3 프레임이 직접 코드에 대응).

## ④ object pool과 인스턴스 관리

### 4.1 풀의 2 대 철칙

- **풀 cap**: 풀에는 용량 상한이 필요함 (예: 씬 Mesh를 200MB에서 거버넌스——규칙 1).
- **타임아웃 쓸어내기**: 아이들 timeout 인스턴스는 메모리로 회수되어, 영원히 방치되지 않음 (규칙 2).
- 넣는 것만 가득한 풀은, object pool 차림의 메모리 pool.

### 4.2 완전 리셋

- 풀 반납 ≠ GameObject 무효화만: 이벤트/delegate 구독, coroutine, 오브젝트 간 참조, 임시 캐시 필드는 전부 반납 경로에서 쓸어냄——그렇지 않으면 풀 자신이 leak원.
- 취득 경로도 완전 초기화 필요——"남은 상태" 의존 금지.

### 4.3 씬 간 참조

- 풀 오브젝트가 씬을 넘어 살아남으면, 그것이 참조하는 **씬 내 asset** (텍스처/Mesh/머티리얼)이 씬 unload 후 버티고 있음——반납 시 해제하거나, asset측 상주 whitelist.
- static / 싱글턴 / DontDestroyOnLoad 참조가 heap을 록하는 현상은 "Mono만 오른다"의 빈번한 원인. 풀이 static 컨테이너에 얹힌다면, 컨테이너에 Clear 타이밍 부여.
- 숨기기만 하는 풀 UI (SetActive 안 함)는 정점을 공유 UI Mesh에 계속 계상——SetActive (또는 Canvas 무효화)로 제어.

### 4.4 인스턴스화 vs 공유 참조 vs Material 인스턴스

- 참조 가능한 asset (Mesh/Texture/Material)을 다수 회 그리는 것은, 1부를 공유하는 Renderer를 늘리면 됨. **Scene Memory 증분을 낳는 것은 Instantiate와 new**.
- 런타임 Material 프로퍼티 변경은 자동으로 머티리얼을 instance화함——필요할 때는, 프로퍼티 변경이 아니라 **완성 Material을 복수 사전 구축 후 런타임 교체**. instance화된 머티리얼은 <10 유지——수백은 마킹/unload 효율을 낮춤.
- 큰 버퍼 (byte[]/MemoryStream류)는 pool해야 함: GC Alloc 무게급이고 파편화되기 쉬움.

## ⑤ asset 감사와 빌드 전 체크

### 5.1 리포트만, 자동 수정 안 함

감사 도구의 존재 의의는 **리포트 + 특정 단서 산출**. 수정 결정은 인간 그대로:

- 자동 재작성 (BundleName 리셋, 참조 변경, meta 클리어)에는 리스크 있음——아틀라스 그룹화, 중첩 Prefab, SVC 수집 등에서 auto-Fix가 해를 끼칠 수 있음. 도구 변경은 열거 가능하고 되돌릴 수 있을 것.
- 리포트는 "의심도" 순으로: 카운트 peak, 안 돌아오는 라이프사이클, 예산 초과 리스트, 의존 오염——각각 참조 체인 특정 첨부.

### 5.2 체크리스트 (전 빌드 실행)

- asset측: 카운트 peak >1의 중복. 씬 전환을 가로질러 안 돌아오는 leak. 초과 사양 텍스처 (사이즈 × 밀도 사양, 포맷, Mipmap 오활성, R&W). NPOT/단일 채널 다운그레이드 리스크. 폰트 사이즈와 트리밍. 설정 테이블 상주 (≤20MB). ShaderLab/빌트인 Shader 중복 (Import Materials default 머티리얼, Default-Material 앵커).
- 패키징측: 의존 트리 분석 (공통 asset의 독립성, 고 fan-in asset의 말려 들어감, 암묵 pack의 재고). AB 수와 패키지별 사이즈 분포. header 메모리 견적.
- 씬측: Lightmap 총량과 분할 로드 계획. 카메라의 RT/Depth 텍스처가 전부 활성 상태가 아닌지. 파티클의 Max Particle과 임베디드 Mesh 삼각형 수.

### 5.3 CI 게이트 아이디어

- **빌드마다 검출 비교 실행** (업계 수치로는 중복 포함 AB가 ~1/5에 이를 수 있음——인간은 반드시 놓침). 게이트는 단단한 지표를 few 개만: 신규 중복 > threshold로 경고, 중복 용량 점유율 >2%로 차단, Reserved Total / Mono peak이 red line 초와로 차단.
- 아트 사양에 **검출가능성 원칙**이 필요: 프로그램 검사가 안 되는 사양은 사양 없음——픽셀 밀도, 텍스처 사이즈 티어, 아틀라스 사양 (square + 2의 거듭제곱)은 전부 스크립트 검증.
- baseline에 여유 부여: 벤치마크 기기 스코어로 타깃 티어를 고르고, red line은 그 +10%~20%로 설정.
## ⑥ 흔한 함정 리스트

**Lightmap과 라이팅**

- 오픈월드에서 **수백 장의 Lightmap을 Bake하면 전부 로드 불가** (메모리가 직접 폭발)——좌표 단위의 **분할 로드**와, 경계 출입에 LRU 캐시 (용량은 최악 케이스의 동시 출입 블록 수로 설정).
- 1 씬에 복수 chunk가 있을 때 chunk별 인덱스는 0 시작: 글로벌 인덱스 테이블 필요 (패스 배열을 보유하는 ScriptableObject, 첨자 = 글로벌 인덱스). chunk의 load/unload로 Lightmap 배열 리셋.
- 함정 1: `LightmapSettings.lightmaps` 직접 대입은 안 먹음——**배열을 new 할 것**. 함정 2: **빈 인덱스 slot 0이 씬 전체를 어둡게 함**——slot 0에 임의의 실존 텍스처를 넣고, load/unload마다 체크.
- Lightmap 수동 관리 시, 정적 배칭의 통합 메시 데이터가 LightingDataAsset에 있음에 주의——Renderer 파라미터만으로는 UV가 어긋남. 수동 Combine 권장.
- Android Lightmap 색 계조대 (밴딩): EXR이 무경고로 저정밀도로 자동 변환. root cause = 저휘도 텍스처 + 고휘도 베이크. 수정 = 표준 휘도 (~187)로 베이크.
- Lightmap은 Streaming 대응이지만 lighting 재생성으로 설정 리셋. Static Batch 마킹은 여분의 통합 데이터 생성으로 AB를 팽창——로드 후 수동 배칭으로 시간과 공간을 교환.

**계측과 읽기**

- Editor 메모리 팽창 (큰 "Unity" 엔트리는 정상), editor 텍스처 메모리 ~×2, Streaming 규약 Editor 300MB vs 실기 30MB——**전부 출하 빌드 실기로 읽음**.
- leak은 **카운트 항목**도 읽고, 메모리 사이즈만은 아님: Sprite 총량 20MB뿐인데 카운트가 급등해, GfxDriver 300MB의 진범을 숨기고 있던 사례 있음.
- 한 줄: **GfxDriver 상승에 Textures/Meshes 보합 → 코드층이 creation을 계속하고 있음** (Auto Graphics API → GPU Instancing → 런타임 Sprite.Create류 조건 분기 조사).
- 동일 버그가 GPU마다 다르게 보임 (한쪽 급등·한쪽 보합)——디바이스 위 외견은 신뢰 불가.
- 공유 UI Mesh 사이즈 = **전체 active UI 요소 정점 총수**. 증폭기: Tiled 이미지, Outline 텍스트 (×5), RichText 스타일. 무효화한 Canvas 컴포넌트는 Profiler에서 사라지지만 계상은 계속됨.
- 메시 방출 파티클을 제한하는 것은 딱 셋: 파티클 컴포넌트 수, Max Particle, Mesh 삼각형 수. 증대는 "카운트 × 메시당 메모리"를 넘을 수 있고, 전용 unload API가 없음.
- RT 계상: depth24는 실체 8-bit Stencil 포함——(4+4) bytes/pixel로 셈. RT 3점 세트 = 미사용 카메라의 Color/Depth Texture 무효화, ARGB32→R11G11B10, Bloom 다운샘플.

**런타임 잡다**

- `Debug.LogWarning`은 흔한 "최대 메모리 leak": 로그 문자열이 글로벌 색인에 축적.
- lowMemory 콜백 내의 RUUA는 역효과. 겨냥한 unload 사용.
- **TMP Fallback 체인의 미사용 폰트가 전부 메모리에 들어감**——주 폰트로 충분함을 확인한 후, 3 개의 Fallback 설정을 클리어.
- 다이내믹 폰트의 문자별 Font Texture 구축 hitch: 프로젝트의 실 문자로 부팅 시 폰트 텍스처를 성장시킴 (프로젝트 문자 리스트 사용, 수천 개의 상용 문자가 아님).
- 로비 씬 asset과 AB 내 의존은 자연히 중복됨 (폰트가 전형): 씬별 문자 세트 조정.

