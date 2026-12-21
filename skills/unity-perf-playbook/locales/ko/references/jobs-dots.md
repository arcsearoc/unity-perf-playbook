# Job / Burst / DOTS와 스크립트 백엔드 플레이북

> Unity 실행 모델층용: 언제 계산을 Worker thread로 옮길 가치가 있는지 (Job/Burst), 대규모 동질 계산의 ECS/DOTS 노선 결정, 그리고 IL2CPP/AOT 스크립트 백엔드의 엔지니어링 면.

## 1. Job/Burst를 쓸 타이밍: 결정의 전제 조건

- **먼저 데이터 배치를 바꾸고, 그 다음 Burst.** 실측 래더 (200 블록 × 400 회 조회): 생 `World.Active.GetLookup` 2.89ms → 조회 절반으로 1.31ms → 조회를 루프 밖으로 빼고 자료구조를 사전 구성 0.718ms → Burst 추가 **0.045ms**. Burst는 알고리즘 최적화된 코드에도 자릿수 차이의 편익을 남기지만, 데이터 배치의 가다듬기가 전제 조건——순서를 뒤집으면 편익이 먹힌다.
- **DOTS는 은탄환이 아니다.** 비즈니스 로직은 평범한 Mono/IL2CPP C#에 둬도 좋다. DOTS가 쓰는 건 **대규모 동질 계산** 장면뿐 (대량 엔티티, 군중 시뮬레이션, 대규모 행렬 연산). 판단 기준: 동일 화면 동종 유닛 1000 초과, 또는 프레임당 오브젝트 루프가 hotspot이 되어야 비로소 평가할 가치가 있다.
- **Job화의 기존 실례**: skinning의 본 행렬 계산을 Worker thread로 옮겨 사전 스케줄 dispatch하면 메인스레드 소요가 원래의 한 자리 %까지 압축 가능 (anim.md §2.1). 크로스 솔버를 Job화하면 플러그인 노선과의 차는 수 배 (physics.md §2.1). 이들은 "DOTS에 들어가지 않고 Job만 쓰는" 중간 단계.

## 2. Jobs 실행 모델: 메커니즘과 판독 함정

- **Jobs는 스케줄링 프레임워크이지, 프로그래밍 프레임워크가 아니다.** 로직을 Job에 캡슐화하면 엔진이 Worker thread로 스케줄한다. 스레드 간 데이터는 NativeContainer (`IJobParallelFor` 등)를 경유. 컨테이너 밖 평범한 managed 타입 접근은 모두 copy (마샐링 overhead)이지 공유 메모리가 아니다.
- **Profiler는 Timeline 스레드 뷰를 본다.** DOTS/Job 부하는 Worker thread에 있고, **메인스레드 프레임레이트가 높다고 ≠ bottleneck 없음**. Timeline 뷰로 각 Job의 배치와 코어 간 부하를 볼 것. 브레이크포인트 디버깅과 `BeginSample`은 `[WithoutBurst]`를 부여해야 유효.
- **RenderThread 높음 ≠ 렌더링 부하**: MeshSkinning/Cloth 등 Job을 기다리는 뿐일 수 있다 (rendering.md §1.2). 멀티스레드 렌더링 빌드에서는 메인스레드에 RenderLoopJob만 보이고 실제 submission 비용이 숨는다——측정 제출은 멀티스레드 미지원 빌드로.
- **EntityCommandBuffer에는 1 프레임 지연이 있다.** ECB 명령은 즉시 실행되지 않고 ECBSystem이 다음 프레임에 재생한다. 전형적 함정: Job 내 `ECB.CreateEntity`로 생성된 엔티티는 다음 프레임에 존재하고,그것에 의존하는 후속 로직이 1 프레임 늦다. "이번 프레임 생성된 엔티티를 이번 프레임에 읽기" 요구는 모두 ECB 타이밍을 명시적으로 점검. 권장: 먼저 Tag 엔티티를 플레이스홀더로 세우고, ECB는 마이그레이션만 행한다.
- **규모 참조**: 중위 PC에서 엔티티 12.8 만 개 일반 작동이 약 85fps, 1 만 자의 비검이 출격해도 ~60fps——ECB+Jobs에 의한 대규모 엔티티는 성립 가능. 다만 사례의 함정은 대부분 "GameObject의 관성을 들고 들어가 ECS화한" 것.

## 3. DOTS/ECS 노선: 데이터 배치와 아키텍처 요점

- **캐시 히트가 순회 효율을 결정**: 2차 배열을 행 순회 (연속 메모리)와 열 순회 (점프 접근)의 효율 차는 수십 배에 이를 수 있다. ECS 편익의 본질은 랜덤 접근을 선형 접근으로 재구성하는 것. 컴포넌트는 동질 연속 배열 (Chunk)에 구성하고, System 내에서는 오브젝트 단위가 아니라 배열 단위로 순회.
- **struct로 다형 모사**: ECS 컴포넌트에 상속은 없음. 각 서브클래스의 필드 배치를 동일 구조로 정렬 (공통 헤더 + 각 상태 필드), state 필드로 메모리를 해석해 "다형 상태 machine"을 실현하면서 값 타입 zero GC를 유지.
- **System 간 데이터 전달은 메시지 엔티티 / DynamicBuffer**: 한 System에서 다른 System의 중간 결과에 직접 의존하지 않는다. 입출력을 DynamicBuffer로 메시지 엔티티에실었다, System 의존 순서로 타이밍을 보장해 자연스럽게 Job화한다.
- **로직과 표현 분리의 편익**: 동일 로직을 클라이언트/서버에서 순회 가능 (렌더링 없음, GameObject 없음). 결정론적 리플레이로 리플레이 시청과 재접속 대응. 멀티엔드 정합성 검증 가능. 로직 단위 테스트 가능. 로직 프레임은 고정 step으로 진행, 표현이 프레임을 drop하면 추종 보간——추종 루프에는 반드시 상한 보호를.
- **System 내 Entity 참조 사전 캐시**: 매번 풀량으로 엔티티 리스트를 가져오는 건 안티패턴 (사례에서 엔티티 500 개 풀 조회로 ~10ms 초기화 비용). 참조를 캐시하고 증분 갱신.
- **서버 비용 red line은 "경기" 단위로 측정**: 동일 로직을 8 코어 서버에서 순회, 1 경기 50ms → 대당 13 경기. 20ms/경기로 압축 → 대수 절반으로 비용 모델. 고압선은 경기당 로직 소요로 계산, 프로세스 프레임레이트가 아님.
- **정합성 검증**: 멀티엔드 프레임 동기계 시스템은 동일 입력으로 1 만 회 실행해, 불일치 경기가 1 만 분의5 넘으면 반드시 해결 (업계 기준).

### 3.1 범용 최적화 테크닉: 데이터 접근의 cache-friendliness

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> §3 도입부 "캐시 히트가 순회 효율을 결정"의 메커니즘층 전개——원칙은 ECS에 국한되지 않고, 데이터 밀집 순회 전체에 적용.

- **관심 있는 데이터만 모으고, 뭉치마다 고속 캐시로**: System 실행 시 관심 있는 Component만 모아, CPU는 이 연속 메모리 뭉치를 통째로 고속 캐시에 읽어들인다——Cache Miss 횟수를 줄이고 hit rate를 올림. 반편이 "오브젝트의 관성": 필드 1개를 조작하려면 오브젝트 그래프 전체를 캐시로 끌어들이는 것. ECS는 SIMD·데이터 밀집 아키텍처와 궁합이 좋아 편익을 겹칠 수 있다.
- **고레벨 API의 간접 pull에 경계**: `transform.position` 같은 프로퍼티 접근은 GameObject의 관련 데이터 전체를 캐시에 더해소중한 캐시 공간을 낭비한다. ECS에서는 Position 필드만 메모리에 들어감. 범용 규칙: **접근 경로가 "고레벨"일수록 끌려나오는 무관 데이터도 많다**——hotspot 루프는 생데이터 (컴포넌트 필드/배열 요소)를 우선하고, 오브젝트 프로퍼티 체인을 통하지 않는다.
- **기억 계층이 hit 가치를 결정**: 메모리→L3→L2→L1으로 각 층 접근 주기가 자릿수로 하락 (캐시는 작고 CPU에 가깝고 빠르지만 용량도 작음). CPU는 계층적으로 예측 탐색하고, Miss면 스스로 메모리에 가져옴. 접근 locality (시간 + 공간)이 데이터의 착지 계층을 결정——"행 순회 vs 열 순회 수십 배 차"의 근본 이유.
- **ID/연속 순으로 접근**: 데이터 지향으로 하면 메모리 배치가 자연히 밀집되어 현대 CPU의 캐시 기구에 적합. ECS는 포인터가 아닌 ID로 엔티티를 참조해, 복수 Job의 동일 엔티티 병행 접근이 Data-Race를 피하면서 접근 열을 연속으로 유지해 캐시 진동을 회피. 딱딱한 순회 (최적화 없는 생 루프) 자체가 캐시 설계에 자연히 맞고 빠름. 반대로 quadtree 등 공간 구조는 캐시 순서를 흐트러뜨림——알고리즘 계산량은 내려가도 CPU 실행이 반드시 빠르지 않음 (레이트레이싱 파이프라인의 두 가지 중요한 sort도 모두 데이터 정렬을 위한 것).

## 4. Burst와 컴파일 파이프라인

- **Burst는 LLVM 기반**으로, 공식 기준으로는 "최선 시 C++보다 30% 빠름" (적극 최적화 + 레지스터 할당).
- **Burst가 컴파일하는 건 IL2CPP 파이프라인 산출물**——IL2CPP baseline (계산 평균 1.5–2× vs Mono)이 전제 조건. Mono 프로젝트에서는 Burst 편익이 할인된다.
- **IL2CPP의 메모리상 혜택**: Mono와 달리, IL2CPP에서는 GC한 빈 메모리를 OS에 반납 가능——"heap은 올라가기만 한다"의 red line은 IL2CPP에서 한 단계 완화 가능 (scripts-gc.md §2 백엔드 대조와 상호 검증).
- **Mono 퇴역의 배경 4 인자**: 라이선스 / 성능 / 유지보수 비용 / 64비트 대응. 공식 방향은 IL2CPP + Burst. 이건 "백엔드 선정"이지 "즉시 마이그레이션"의 근거가 아니다.

## 5. IL2CPP / AOT 엔지니어링 면

### 5.1 백엔드 결정 체인

- **결정 순서**: 64비트 스토어 정책 → Android는 IL2CPP 강제. iOS는 AOT만. C# DLL 핫 업데이트가 불요하면, 기획 단계는 Mono로 내고 정식 버전은 IL2CPP.
- **C# 핫 업데이트가 필요한 경우**: IL2CPP 하에서는 HybridCLR (런타임 레벨) 또는 ILRuntime (인터프리터 실행, 성능이 한 단계 아래). 서드파티 VM 메타데이터가 IL2CPP와 안 통하면 보충 메타데이터 기구로 AOT generic을 받침.
- **크기 대조의 기준**: Android `libil2cpp.so` 40MB vs `libmono.so` 3MB——**단순 대소 비교는 무의미**: 전자는 전체 로직을 컴파일한 C++ 포함, 후자는 단순 VM. IL2CPP 패키지 증대의 주원인 = C#→C++ 코드량 급증. 신규 버전에서 지속 개선.
- **IL2CPP의 PSS가 Mono보다 높은 구성**: 64비트 + generic 전개가 Code / Native Heap / Private Other에 반영 (memory.md §① 기준과 상호 검증). iOS측 managed 대형 배열은 VM_ALLOCATE 영역에 있어, Instruments를 All VM Regions로 전환해야 함.

### 5.2 Strip과 빌드 함정

- **Strip Engine Code 트레이드오프**: 체크하면 Engine Code까지 strip된다. 공식 기준은 "켜면 코드량이 줄고, 문제 나면 끈다". **리플렉션 / 핫 업데이트 있는 프로젝트는 신중히**.
- **IL2CPP 크기 축소 리스트** (메모리/패키지 양편익): 1MB C# ≈ 3MB IL2CPP 바이너리. 불요 Built-in Packages 제거. Lua Wrap 생성 축소. link.xml preserve를 클래스 레벨로. Managed Stripping Level=Medium (High는 더 세지만 리스크 있음). iOS는 ARM64만. 심볼 제거는 symbol.zip으로 대피. 프로젝트 중기부터 착수 권장, 릴리스 직전에 하지 말 것.
- **Xcode 증분 컴파일 함정**: IL2CPP가 코드를 생성한 후, C#이 그대로여도 `Preprocessor.h` 등 파일 mtime 변화로 풀 컴파일이 돈다——내용 diff로 동기화 (svn/비교 툴)로 회피.
- **측정 도구의 백엔드 사각지대**: 일부 상용 리포트는 IL2CPP 모드에서 asset 관리·GPU 성능·heap 메모리 탐지가 불가——**이 3 항목을 보는 측정은 반드시 Mono 모드로 빌드할 것**. 그렇지 않으면 데이터 사각지대 (범용 원칙: 백엔드를 갈아탔으면 먼저 모니터링 체인이 살아있는지 확인할 것).

## 6. 흔한 오해 리스트

1. **메인스레드 프레임레이트 높음 = bottleneck 없음** ✗ —— Job 부하는 Worker thread에 있다. Timeline 뷰의 코어 간 부하를 볼 것.
2. **DOTS를 넣으면 빨라진다** ✗ —— 먼저 데이터 배치를 바꾸고 Burst. 비즈니스 로직은 평범한 C#에 두고, DOTS는 대규모 동질 계산만 먹인다.
3. **Job 내에서 managed 오브젝트에 함부로 접근** ✗ —— 컨테이너 밖은 모두 copy 마샐링. 스레드 간 데이터는 NativeContainer로.
4. **ECB.CreateEntity는 이번 프레임에 읽힌다** ✗ —— 다음 프레임에 재생됨. 타이밍 민감 로직은 먼저 플레이스홀더 엔티티를.
5. **libil2cpp.so가 libmono.so보다 크다 = IL2CPP가 팽창** ✗ —— 전자는 전체 로직 코드 포함, 후자는 VM만. 기준이 다르다.
6. **IL2CPP에서도 heap은 올라가기만 한다** ✗ —— IL2CPP는 OS에 반납 가능 (올라가기만 하는 건 Mono 2.x). red line은 백엔드별로 읽을 것.
7. **Burst도 Mono 프로젝트에 동일하게 듣는다** ✗ —— Burst는 IL2CPP 파이프라인 산출물을 컴파일하며, IL2CPP baseline이 전제.
8. **Strip Engine Code를 무조건 온** ✗ —— 리플렉션/핫 업데이트 프로젝트는 신중히. 문제 나면 1 반응은 off 후 재측정.

## 7. AoS/SoA와 캐시 메커니즘층 (보충)

> 출저: 코퍼스 통합 리스트 A5/B9/B14/B15 (2026-12 추가). 원래 코퍼스 파일은 case-library와 함께 삭제된 상태이고, 항목의 결론만 잔존. 캐시 메커니즘층의 도구 선정과 텍스처 캐시 결론은 cache-miss-and-simd.md §2·§3 참조.

### 7.1 AoS/SoA 경계 조건 (A5)

<!-- source: data/forum/topics/890905-if-soa-is-faster-than-aos...md L100–114 (DreamingImLatios)；751653-...fibonacci-man.md L36–40 -->

- **prefetch 스트림 고갈**: 하드웨어 프리페처가 추적하는 접근 스트림에는 상한이 있고, 컴포넌트 수 >8이면 교대/멀티스트림 접근이 프리페치를 무효화——XXXXYYYY_ZZZZ형 블록 교대 배치가 필요하고, 각 스트림을 연속으로 유지.
- **랜덤 접근 증폭**: 순수 AoS → 복수 SoA 배열으로 옮긴 후, 동일 인덱스 랜덤 접근은 cache miss × 배열 수. 순차 순회해야의 편익이 실림.
- **반례**: 애니메이션 blend 등 소구조를 고빈도 읽기/쓰기하는 장면에서, AoS의 type punning (일괄 reinterpret)이 역으로 이김——SoA는 무조건 빠른 게 아니다.
- **Burst의 위치**: SoA + SIMD를 작성하기 쉽게 해주는 것 (벡터화는 컴파일러가 수행)이지, 데이터 배치의 결정을 대체하는 게 아니다.

### 7.2 ECS의 cache-friendly 메커니즘층 (B9)

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> 메커니즘층 전개는 §3.1 "범용 최적화 테크닉: 데이터 접근의 cache-friendliness"로 통합했고 (동출처 코퍼스). 여기에는 B9 항목의 포인터와 증분 결론만 남긴다.

- **ID 접근은 Data-Race 면제**: Entity는 포인터가 아닌 ID로 참조되고, 복수 Job의 동일 엔티티 병행 접근에 락 불요——ECS가 OO의 포인터 순회에 대해 가진고유한 우위 (§3.1에서 미전개의 한 조).

### 7.3 DOTS의 순차 배치와 순회 방식 (B14/B15)

<!-- source: …/articles/EDU_LogicalTree.txt L32；UWA_LCTree.md L40；data/forum/topics/759761...md L72 -->

- **순차 배치가 hit rate를 올림**: 논리 트리/DOTS 데이터를 접근 순으로 배치해 캐시 히트 향상 (§1의 데이터 배치 선행, cache-miss-and-simd.md §1 ""와 상호 검증. 해당 절에 DOTS 편익 공식도 수록).
- **DoD 편익의 정량화 경계**: 단일 오브젝트 장면에서는 OO가 조금 느릴 뿐. 대량의 동질 오브젝트에서야 자릿수 차이가 열린다——소규모에서는 서둘러 전면 DoD화하지 말 것.
