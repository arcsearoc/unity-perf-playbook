# Unity 로드와 asset 패키징 플레이북

> 엔진 비종속 범용 방법론으로, 개별 프로젝트에 묶이지 않는다. 모든 threshold는 경험 기반 참조값이며, 프로젝트 실측으로 반드시 재검증.

## ① AssetBundle 분할과 의존 관계

### 1.1 granularity 트레이드오프

- **"1 asset = 1 AB"는 안티패턴**: IO 횟수가 폭발하고, 구버전 Android에서는 AB당 SerializedFile 고정 overhead (약 512KB/파일——160 AB에 80MB). 파일 수 1.6 만+ 이면 설치도 느려짐.
- **일률 size 분할도 오류**: 패키지 내 asset이 많을수록 header 메모리가 증대 (실측: 7000+ material 팩에서 header만으로 ~2.5MB). 복수 패키지의 IO 효율은 단일 패키지보다 낮다. **기능 모듈 단위 분할 > 일률 size 분할**.
- 옛 경험치 "단일 AB ≤1MB"는 구식 WebStream의 전개 팽창 계산에서 유래 (전개 시 디스크상의 4~5 배에 도달할 수 있음). **LZ4 시대에는 완화 가능** (필요한 블록만 읽음). 완화 후 양끝의 제약: 핫 업데이트 시 팩 사이즈가 관리 가능할 것. 작고 세편한 asset은 묶어 pack해 한 번에 LoadAll 하는 쪽이 일일이 로드보다 좋음.
- Merge 참조치: GB급·2 만 파일 (평균 50KB)을 약 1 만 개의 소형 AB까지 묶으면 허용 목표. 더 적극적인 안은 대용량 파일 + offset의 준가상 파일시스템 (자체 header 관리, offset 읽기, 여분 파일 핸들을 점유하지 않음).
- 플랫폼 특례: 미니게임계 플랫폼은 다운로드 병행수가 ~10으로 상한이 되는 경우가 많다——단일 파일 2~5MB 권장.

### 1.2 의존 트리의 구성

pack 전 의존 트리 분석을 필수로 수행 (Root = 주 asset):

- 복수 Root에서 공유되는 asset은 **전용 공통 AB로**. Shader는 1 패키지로 통합. fan-in이 높은 asset (넓게 의존됨)은 반드시 독립시키지 않으면, 핫 업데이트 시 "말려 들어간다".
- **수동 의존 선언이 엔진의 암묵 pack보다 우월**: Prefab에 BundleName만 설정하면, 의존이 참조측 패키지 전체로 암묵 복사된다——중복성의 제1원. 게다가 Shader가 패키지마다 중복되고 WarmUp도 중복된다.
- **수명으로 분할**: 장명 패키지가 단명 패키지의 텍스처를 보유하는 게 전형적 반례. 그룹화 규칙: 공통 그룹 + 그룹 간 상호 의존 없음.
- 위생 세부: Shader 교체 후 material에 오래된 텍스처 참조가 남으면 의존 트리를 오염. Prefab 간 의존을 만들지 않는다. 명시적으로 명명된 asset만 패키지 색인에 넣는다.

### 1.3 중복 의존의 거버넌스

- 제1 메커니즘: **AB에 들어있지 않은 피참조 asset이 참조측 AB 전체로 복사된다**. 대책: 독립 패키지로 끌어냄 (또는 빌트인 리소스 추출)해 가장 빨리 로드. 잔존 중복은 대부분 엔진 빌트인 default asset.
- 검출 기준: **asset 수 peak >1 = 중복 의심**. leak 징후 = 씬 전환으로 안 줄어듦. 업계 통계에서는 중복 포함 AB 비율이 1/5 정도에 도달——pack할 때마다 검출 비교 실행 권장.
- 빈발 중복 현장: RawImage가 Sprite를 직접 참조 (Sprite층을 우회해 텍스처 참조, 공통 아틀라스 무효화). Resources 폴더 내 Sprite를 AB화해도 아틀라스가 생성되지 않음. 공통 아틀라스를 복수 UI가 순서대로 load/unload해 유이 asset이 sinh고, 게다가 2 번째 복사본을 로드. 파이프라인 렌더링 asset이 settings + AB 이중 소스로 2 부 들어감.
- 공학 기준: **중복이 실용량의 2% 미만이면 허용하고 고치지 않는다**. 수동 수정 편익 규모: UI 텍스처 50~60MB → 20~30MB.
- 근본 해결: 빌드 파이프라인의 공통 의존 자동 추출 (CollectDependencies계 능력) + 빌트인 리소스의 이중 약정.

### 1.4 설정 테이블 전략

- **AB에 넣지 않는다**: 직렬화 변환 과정이 대량 GC를 발생시켜 Mono 메모리를 밀어올림. SO+AB 방식이 최속 로드지만 **핫 업데이트되는 테이블 구조에 비대칭** (구조가 바뀌면 구 팩이 손상 보고).
- **바이너리화**: 3 단 구조 (파일 header + VALUE 절 + KEY 절)로 "KEY만 읽고, 쓸 때 VALUE를 획득" 가능. coroutine으로 분할 로드 (한 번에 수백 건)를 결합하면, peak 메모리는 KB급, 소요 시간은 십여 ms급까지 압축 (총량 불변·복수 프레임으로 분산). 선정은 4 전략: 소 테이블 전량 읽기 / 중 테이블 KEY 온디맨드 / 대 테이블 비동기 프리로드 / **IO와 파스의 분리**.
- **C++층 Mmap**: 설정 바이너리화 후, 네이티브층에서 mmap 읽기로 Mono heap 상주를 회피.
- **행 단위 offset-length 지연 로드**: export 시 행 단위로 offset/length 계산. 런타임에는 ID+offset 테이블만 읽고, 호출 시 deserialization——실측에서는 접근 속도에의 영향은 작음 (1 경기에서 실제로 쓰는 설정량은 한정적).
- **복수 값을 1 개의 int에 pack**: 공격/방어/HP가 각각 int를 차지하는 건 낭비——int32/int64로 집계해 저장. export 시 중복 데이터 (특히 문자열)를 제거하고, 데이터 타입은 가장 좁은 것으로 선택.
- **Json 라이브러리 횡비교 규모** (파스만 측정, 100 만 건급 entry): Newtonsoft가 종합 최적 (7.7MB / 267ms급). LitJson은 메모리와 시간 양쪽이 높음. FastJson은 최속이지만 GC가 높음. System.Net.Json이 최악 (151MB / 1.6s급, GC 폭발점 UTF8.GetString)——**선정은 "파스 + GC + 메모리" 3 축으로 실측, 속도만 보지 말 것**.
- **Lua측 테이블 구조 규모**: 행 형식 + key 95KB → key 제거 65KB → 열 형식 24KB (100 만 점 꺾은선 데이터 규모)——구조가 열 형식일수록 용량 절약. 가독성과 맞바꾸는 메모리 절약. unique화 5 기 (default 값 제외 + `__index` 폴백, 문자열의 @id화, 부분 테이블 unique화, createtable 사전 확보, 읽기 전용 보호)를 결합하면 보통 반도 미만까지 압축 가능——단, 테이블 전체가 읽기 전용이어야 전제.
- 상주 red line: 설정 테이블 heap 상주 **≤20MB** (경험 참조값).

## ② 로드 파이프라인 분해와 비동기 로드

### 2.1 로드 파이프라인 7 분할

한 번의 asset 로드 = **캐시 히트 → 디스크 IO → 전개 → deserialization → 오브젝트 생성 → Awake/OnEnable → 첫 프레임 업로드/렌더링**. 툼/Terrace를 특정하려면 먼저 절로 분할:

- 로드 후반의 무게급 비용은 대부분 **AwakeFromLoad + Shader 파스**. 첫 인스턴스화 hitch (수십 ms급)의 3 원인 = AwakeFromLoad / Shader.Parse / 컴포넌트 초기화.
- Shader 로드의 bottleneck은 **size가 아니라 Keywords 파스** (수십 variant로 수백 ms에 도달할 수 있음). Keywords를 줄이는 가장 cost-performance 좋은 한 수는 Fallback 제거.
- 로드 기간이 계속 록 = 어느 LoadAsync의 단일 asset이 너무 큼. 분할하라.

### 2.2 로드 API와 압축 전략

- **LoadFromFileAsync**: 최고 효율. 디스크 상주 1 순위——LZ4 하에서는 필요한 블록과 header만 읽음.
- **LoadFromMemory / Web 스트리밍**: 3 부의 중복 (생 bytes + 전개 시 + 오브젝트 시). 대규모 사용 비권장. 정당 용도는 소설정/소 DLL류만. 구식 스트리밍 로드는 전개 시 디스크의 4~5 배에 도달할 수 있음.
- **UnityWebRequest**: 워커 스레드에서 전개. "다운로드 + 메모리 로드" 일체용. 다 쓰면 완전히 Dispose.
- 캐시 히트 경로는 전개를 스킵. 자체 큐는 요청 5 건 초과해야 편익이 명확.
- 압축 트레이드오프 5 축: **패키지 사이즈, 로드 시간, 메모리, 로드 스레드 점유율, 플랫폼 대응** (WebGL은 LZ4만. 구 Android ETC1은 Alpha 변종 없음). Crunch는 패키지 사이즈를 깎지만 전개에 시간이 들고, AB 압축에 겹치면 편익이 0에 가까움.
- 로드 time slice는 스레드 우선순위에 따라 50/10/4/2ms 티어. **AUP (비동기 업로드)는 GPU Upload만 관장**이고, 동기/비동기 로드와 무관——무거운 UI 씬에서는 비동기 default가 오히려 세편화되기 쉽다. TimeSlice/BufferSize를 조정해 실측.

### 2.3 동기/비동기와 분할 로드

- 비동기가 결코 절대적으로 매끄럽지 않음: LoadSceneAsync가 동기보다 ~40% 느린 게 정상. 복잡한 Prefab 은 1 인스턴스라도 200ms+ hitch 가 남을 수 있다.
- 2 단 특정법 (UI 전환에 수 초급 툼 등): 먼저 "asset 로드기 / UI 구축기"로 분할. 비동기 분산의 **프레임 누적**이 빈발 원인——동기화하거나 프레임당 분량을 늘릴 것.
- 분할 로드 + Loading 중 GC + 의존 순 정렬은 PSS peak를 압축하는 3 대책.
- **워밍업 타이밍**: 첫 부팅의 느림 ≈ Shader 컴파일 (캐시 후 빠름)——Shader Variant Collection (SVC)을 쓰거나, 첫 프레임을 1 장 그려 CreateGPUProgram을 앞당김. Shader는 작은 단독 팩으로 묶어 부팅 시 LoadAll로 상주 (수십 종으로 보통 <2MB) + WarmUp.
- Resources 폴더는 부팅세: 색인 테이블이 부팅 시 구축되고, 파일이 많을수록 느리다 (만급 asset 으로 저사양 init 이 5~10 초까지도). StreamingAssets 내 AB 가 1 만 개를 넘어도 마찬가지로 부팅을 끈다. Web 요청은 **반드시 timeout 설정** (미설정 시 시스템 default 로——저사양 기기의 블랙 화면이 1 분에 가까울 수도 있다).

### 2.4 비동기 요청의 cancel과 핸들 페어

- 많은 비동기 로드 API에 **cancel 인터페이스가 없음**——로드 매니저에서 인터럽트 가능 semantics를 래핑하고 (요청의 큐잉/merge/폐기), 호출측이 각자 구현하는 것을 방지.
- **핸들 계정**: 열린 파일 스트림이 핸들 1 개씩 소비. Android default ulimit 1024에서는 상주 AB 약 500개로 상한 도달 (Too many open files). iOS는 역사적으로 상한이 더 낮음. 대책: 상주 AB 수렴 + 대용량 파일 offset 읽기로 핸들 재사용.
- 로드/unload의 **핸들 페어 감사** (Load↔Release, Request↔Dispose): leak 핸들과 Release 누락 asset은 동근원.

### 2.5 오픈월드의 mesh 스트리밍 (MeshStreaming)

LODGroup은 오픈월드 대량 오브젝트 하에서 3 개의 결함을 가짐: ①단일 Prefab 단위 LOD만——원경 정점수는 줄지만 **오브젝트 수는 안 줄어** DC/state switch도 안 줄어듦. ②원경에서 최저 LOD만 그려지는 (혹은 Culled된) Prefab의 전 LOD 레벨이 한 번에 메모리로 로드됨. ③LOD 레벨을 매 프레임 계산——과도한 빈도 (100m+ 원경에서는 1 초 1 회 갱신으로 충분).

- **MeshStreaming으로 해결** (결함 ②③용): LOD0 Mesh 참조 카운트 + 동적 load/unload + 거리별 프레임 분산——원경 오브젝트는 저 poly만 상주, 고 poly는 온디맨드로 교체.
- 9-분할/Chunk 동적 로드와 세트: 셀 경계 출입에 LRU 캐시로 thrash 방지. NavMesh 등 블록-걸침 데이터는 unload되지 않는 Base층으로.
- 판독 훅: 청크 전환 직후 DC/메모리 spike는 먼저 "로드기 vs 인스턴스화기"로 분할 (§2.3의 2 단 특정법). 상주 mesh 총량이 우상향이면 참조 카운트의 0 복귀를 확인할 것.

## ③ 흔한 함정 리스트

1. 큰 설정 테이블을 한 번에 전부 읽어 Mono peak가 붙어 안 내려감——분할 로드 + 행 레벨 지연 (전략은 §1.4).
2. 패키지 내 경로에 version 접미사가 붙는 asset (Packages 폴더)은 BundleName 설정 전 접미사 제거.
3. Shader variant stripping은 빌드 시 열려 있는 씬에서 수집: 빈 씬으로 pack하면 Lightmap/Fog/Instancing variant이 손실됨——Lightmap Stripping을 Manual로, Instancing은 빈 material + Shader를 같은 팩에 넣어 받음.
4. 로드/unload 핸들 페어 감사——leak 핸들과 Release 누락 asset은 동근원 (§2.4 참조).
5. Web 요청에 timeout 없음——미설정시 시스템 default로. 저사양 블랙 화면이 1 분에 가깝게 (§2.3 참조)...