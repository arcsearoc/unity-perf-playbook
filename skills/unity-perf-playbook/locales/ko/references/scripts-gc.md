# 스크립트 & GC 성능 최적화 플레이북

> Unity 매니지드 스크립트층 (C# / Lua)의 성능 최적화 플레이북: CPU와 확보의 핫스팟, GC의 메커니즘, Mono heap leak, Lua 브리지, ffi 고성능 경로, 흔한 오해. 상용 진단 도구 의존 없음——모든 원칙과 특정 기법은 Unity Profiler, Deep Profiler, 자체 계측에 착지한다.

## 1. CPU와 매니지드 확보의 핫스팟

### 먼저 측정, 다음에 손 대기

스크립트층 최적화에는 직교하는 3 개의 계측축이 있고, 모두 "함수 분해 + 역방향 스택으로 특정" 방법론을 공유한다:

1. **CPU 시간**: 함수 콜스택 (Profiler CPU 모듈 또는 Deep Profiler의 프레임별 데이터).
2. **Heap 확보**: 확보 콜스택 (GC Alloc 열 / Deep Profiler의 확보 뷰).
3. **오브젝트 참조의 상주**: 스냅샷 내 오브젝트 수·사이즈·참조 루트 (§3 참조).

매니지드 코드의 코스트가 CPU 시간 Top 20이나 확보 리포트에 나타나면 주의. 범용 특정 기법 둘:

- **역방향 스택 분석**: 정방향 스택은 수십 층을 열어 봐야 비로소 진짜 무게급 함수가 드러남. 역방향 (가장 높은 심층 함수를 앞으로 부유)으로 하면 직접 bottleneck에 맞춤. CPU·heap 확보 양쪽에 적용.
- **Heap 확보의 3 시점**: ① 확보 peak를 본다. ② 지속 확보를 본다——프레임별 확보가 GC에 가장 쌓이기 쉽고, 우선순위 1 위. ③ 역순으로, 확보 점유율 높은 부모 노드를 본다.

**업계 벤치마크 (경험 기반 참조. 타깃 기기마다 재검증)**: 확보 콜스택 Top 10 함수의 매니지드 확보 합계 < 50MB / 1 만 프레임. 단일 함수의 단일 확보 >2MB는 경계, >8MB는 회피 (치명적). 확보 레이트 환산: 1KB/frame의 임시 확보 @60fps ≈ 3.6MB 쓰레기/분——저메모리 기기에서는 수용 불가.

### 후보와 확인 방법

| 후보 | 확인 | 최소 처치 |
|---|---|---|
| self time이 높은 단일 Update/이벤트/coroutine | markers로 단계 분할. 인스턴스 수와 호출 빈도 확인 | 클로즈다운·작업 감량·알고리즘 변경. 메소드의 단순 이동으로 때우지 않음 |
| 다수의 MonoBehaviour 콜백 | 엔진 콜백 코스트와 실제 스크립트 작업을 분리 | 통일된 관리 또는 온디맨드 활성화. 실행 순서와 라이프사이클 검증 |
| 핫패스의 GetComponent/Find | 프레임별/고빈도 호출 확인 (단발 Awake/Start가 아님) | 안정 참조 캐시 또는 명시적 등록. 파기와 교체를 처리 |
| LINQ·이터레이터·delegate·문자열이 확보 | 확보 콜스택 on. 정확한 문과 프레임별 bytes 확인 | 단일 패스 재작성·결과 캐시·버퍼 재사용. 먼저 semantics 보존 |
| Instantiate/Destroy peak | 동일 프레임 수, 초기화 부분 호출, 후속 GC | 재사용이 이득일 때만 풀화. cap과 완전 리셋 정의 |
| async/await나 이벤트가 핫스팟을 숨김 | continuation·클로저·구독·복귀 스레드 확인 | 무의미한 비동기와 중복 구독 컷. 타이밍 검증 |

### 4 대 확보원의 메커니즘

- **Delegate/클로저**: 아무것도 잡지 않는 무명 함수는 컴파일러가 static 메소드 + static delegate 필드 (`<>f__mg$cache0` 류)로 컴파일——1 회 new 후 영구 캐시, zero 확보. 판정은 `((Delegate)action).Target == null`. 외부 변수나 `this`를 한 번이라도 잡으면 static화 불가로, 호출마다 delegate 오브젝트를 new (~104B/call IL급 실측 규모). `Find(t => t.Num < i)`의 루프 변수를 잡는 클로저는 ~2.5KB/call 측정. AnonStorey의 함정 둘: 루프에서 잡아 전 요소가 최종값을 가리킴. 조건 분기가 통과되지 않아도 확보는 이미 발생 (첫 IL 명령이 AnonStorey를 구축). List계 7 함수——Find/FindAll/ForEach/RemoveAll 등——는 전부 delegate 파라미터로 상습범이 되기 쉬움.
- **무명 delegate의 동일성 함정**: `AddListener(_ => Test())` 뒤 `RemoveListener(_ => Test())`은 별 인스턴스——제거는 no-op이고, Enable 사이클 반복으로 콜백이 증식. Add/Remove를 페어로 하는 delegate는 반드시 동일 인스턴스를 캐시.
- **문자열**: interning은 컴파일 시 리터럴만 본다. 런타임 연결/파스로 태어난 문자열은 자동 재사용되지 않음 (`==`이 true여도 `ReferenceEquals`는 false). 문자열은 immutable → 핫패스 연결은 무거운 벌스를 받음: 연결 결과의 캐시와 재사용. 코어 루프로의 연결 추방. 코드에 크게 박힌 리터럴 (스크립트/설정 텍스트)은 영구 해방 불가 낭비.
- **Coroutine의 YieldInstruction**: `new WaitForSeconds` 류는 사용마다 YieldInstruction 서브클래스 오브젝트를 확보 (16B 규모. 10 coroutine @60fps ≈ 9.6KB/s)——전부 정적 캐시해 재사용해야 함.

### 오해의 변호

- **GetComponent는 "리플렉션"이 아니다**: 엔진 내부의 네이티브 lookup (캐시 계층 포함)으로, 직접 필드 접근보다 비싸긴 해도 엔진 구현. `FindObjectOfType`는 매번 씬 전체 스캔의 안티패턴.
- **`new WaitForSeconds`는 오브젝트 확보이지 "박싱"이 아니다**: 처치는 정적 인스턴스 재사용이지, "박싱 회피"가 아님.
- **LINQ의 확보 유무는 구체적 조작·타입·구현에 달림**: "LINQ = 확보"는 일괄 주장이 아니고, 정확한 문으로 확보 콜스택 확인.
- **계측 자신은 zero-overhead여야 함**: 자체 계측을 `[Conditional("...")]` 또는 `#if`로 싸서, release 빌드에 컴파일되지 않게——"성능을 상하지 않는 계측"의 범용 패러다임. 런타임 전용 토글은 세지 않음.

## 2. GC의 메커니즘과pause 스파이크

### 메커니즘: Unity의 GC가 이 모양이 된 이유

Unity의 매니지드층은 Mono/IL2CPP에 내장된 **Boehm-BDW (마크·스윕, 비압축, 비세대)** 가비지 컬렉터를 쓴다. 4 개의 메커니즘 세부가 후속의 모든 최적화 결정을 설명한다:

1. **트리거와 코스트**: heap 확보가 부족해질 때 자동 발화 + 코드에서의 강제 호출. 문제 둘 = stop-the-world pause peak + 비세대·비압축에 의한 **파편화**. 파편화는 두 가지의 효과: 상주가 손해를 봐 늘고, GC 실행 빈도도 올라감.
2. **알로케터의 계층**: 최소 확보 단위 GRANULE=16B. 소형 오브젝트는 상한 128×16=2048B. ≥2048B는 대형 오브젝트로 4KB 배수로 통째로 확보. Free list는 4KB 블록으로 정리되고, 탐색 실패 시 큰 블록을 분할 (절반 사용, 절반 풀로).
3. **확보 실패 체인**: 연속 블록을 못 찾음 → 먼저 GC 실행 → 그래도 부족 → heap 확장. Unity는 **확장 후 페이지 반환이 rare**하고 간격도 예측 불가——GC 직후 시스템 메모리가 내리리라는 기대를 하지 말 것.
4. **비세대 → 전 매니지드 오브젝트를 매번 스캔**: heap 위 참조가 많을수록 1 회의 GC가 비쌈. 상주 오브젝트 규모 자체가 GC 코스트의 1 요인——**상주 제어가 GC 코스트의 제어**.

### 먼저 증상을 분류한다

- **확보 레이트가 높음**: GC 빈도만 올라감. **상주 leak이 아님**.
- **GCpause 스파이크**: 트리거 지점·확보 컨텍스트·Incremental GC 설정 확인.
- **매니지드 상주의 상승**: 스냅샷 복수 지점으로 오브젝트 수·사이즈·참조 루트 비교 (§3).

**Incremental GC의 정확한 위치**: 작업을 프레임에 분산해 단일 pause peak를 평활화——**GC 전체를 빠르게도 파편화도 고치지 않음** (~Unity 2019.1 이후 default on). 단순pause 평활화 도구이지, 파편화 치료가 아니며, 물론 "GC 최적화" 자신이 또한 아님.

### 빈도와 규모——경험 기반 참조

- GC 트리거 간격 ≥1000 프레임/call (실기의 경험칙): 미만은 확보 과빈. 두 개의 "공식 직관"은 모두 실측에서 붕괴——수동 `GC.Collect` 남발이 hitch를 줄이는 게 아니라 만든다. heap을 확장해 GC를 피하는 건 의심스러운 손——정답은 heap 확보를 내리는 것.
- "몇 개의 큰 GC"보다 우선해야 할 것은 **매 프레임 발생하는 작은 확보** (GC 트리거로 쌓임).
- 파편화율 baseline: 실측 사례에서 상주/Reserved 비의 파편화가 약 절반 (112MB/219MB ≈ 51%)에 도달. 오브젝트의 확보와 해제가 잦을수록, 실소비량이 파편화량에 가까워짐. 파편화 대책 셋: ① 핫패스의 임시 확보 제거 (문자열 연결 / 컨테이너 확장) ② 고빈도 생성/파괴된 오브젝트의 풀링 ③ 예측 가능한 컨테이너 용량의 사전 확보.

### 처치 규칙

1. **동일의 안정점에서 복수 스냅샷**을 뜬 뒤, 3 개의 형태를 변별: **과도 peak** (로드 중의 단발 급등 후 복귀), **캐시의 하이레벨** (높아진 자리에 정착——정당한 상주), **단조 leak** (내리기만 하다 상승 → 계속 내리기만 하고 오르기만 함). 3 번째만 leak 결론이고, "왜 파기되지 않았는가"의 드릴다운을첨부한다.
2. 확보 감축은 실증된 핫패스에서 우선. 풀링은 용량 cap과 씬 간 참조 처리가 필수.
3. 런타임 강제 `GC.Collect` / `UnloadUnusedAssets`를 default 처치로 하지 않음: 긴 프레임을 만들고, 계속 참조되는 오브젝트를 못 살림.적정한 형태는 **세이프 윈도우 잡 플로우**——로드/귀환촌/전투 중단 윈도우에서 능동적으로 GC 중지 또는 incremental로 전환, 후로 복원. 전투 중 GC 중지는 씬 종료 시 full collect 1 회를 요구 ("중지–재개–full collect"의 리듬).
4. **백엔드와 Reserved**: Reserved가 돌아오는가는 어떤 백엔드인가——Mono 2.x/.NET 3.5는 오르기만 함. .NET 4.x는 줄어들 수 있음 (잦지 않음). IL2CPP는 줄어들 수 있음. Unity가 Reserved를 내려도 시스템 메모리 (PSS)가 즉시 해제하리라는 보장은 없음. "heap 메모리가 높음"은 먼저 백엔드 확인, 이어서 Unused 회수 가부를 판정.
5. **검증은 병독**: GCpause·확보 레이트·정체 메모리·로드 peak·시스템 메모리——하나를 잘라 별들이 크게 올랐다면 재정밀 재심사.

### overlooking되기 쉬운 root cause

과대해진 부팅/로드 확보 (큰 설정 테이블의 byte[], NavMesh 등)이 heap을 한 번에 붙인다. GC 후에도 시스템에 안 돌려주고, 미사용 Reserved가 GB 규모에 (실기 계측). 수정 방향 = 부팅/로드 peak 확보의 압축. 부팅기 확보는 일반 캡처에서는 스택이 안 보일 수 있음——프로세스 시작부터 캡처해 발생원을 거슬러 올라감.

## 3. Mono heap leak 패턴

### 참조 루트의 5 클래스

상주 상승 = 어떤 루트 경로가 오브젝트를 회수 불가로 유지 중. 참조 루트를 따라 고빈도 5 클래스를 걷는다:

1. **이벤트**: 구독하고 구독 해제하지 않음——이벤트가 delegate를 보유하고, delegate가 구독자를 붙듦.
2. **정적 컬렉션**: 늘어나기만 하는 static List/Dictionary.
3. **클로저**: 큰 오브젝트를 붙드는 delegate/lambda를 장명이 소유.
4. **캐시**: eviction 없는 쓰기 전용 캐시 사전 (정당한 상주인지는 "캐시의 하이레벨"과 대조).
5. **미해방 핸들 / 미unload asset**: Lua 참조, 네이티브 핸들, 페어 생성한 Material/RenderTexture를 만들어 놓고 해제하지 않음.

특정: 스냅샷 복수 지점 비교 + 참조 루트로의 소급. 각 용의 오브젝트에 "**왜 파기되지 않았는가**"라고 답하게 함——답할 수 없으면 특정은 미완.

### 위장 null: 파기된 오브젝트의 null 가면

UnityEngine.Object는 "C# 래퍼 오브젝트 + C++ 네이티브 실체"의 2 부 구성으로 `==`/`Equals`를 override——**파기된 오브젝트가 null과 true로 비교됨**. 따라서 C++ 실체는 파기파기된 상태인데 C# 래퍼가 정적 컨테이너에 아직보유된 때, `obj == null` 생존 판정이 전부 틀림.

**테스트**:

```csharp
// obj == null인데 래퍼 오브젝트가 아직 존재 → C++ 파기된 상태, C# 잔존 (위장 null)
if (obj == null && (obj as System.Object) != null) { /* leak */ }
```

브리지층의 오브젝트 색인 (objectsBackMap / ObjectTranslator / ObjectCache 등)을 걸어 해당 조건에 부합하는 오브젝트를 수집——그것이 잔존 리스트.

### 참조 체인 소급법

**Lua Registry 또는 _G**에서 출발해, table/함수/userdata를 재귀 스캔해 "위장 null userdata" (하이재크된 파기된 C# 오브젝트)를 모두 찾고, 보유 관계를**역방향으로 따라가며 참조 체인을 열거**해 _G/Registry까지 도달시켜, 구체적인 Lua 오브젝트/코드 파일로 착지. C#측도 마찬가지로, 정적 컨테이너와 이벤트 multicast delegate 체인에서 구독자로 소급.

### 확보 번호 diff

"양방향 참조로 GC가 회수하지 못하고, 맞히기만 남는" 아픔을 해결:

1. 오브젝트가 풀에 들어갈 때 **자동 인크리먼트 확보 번호**를 발행하고, 양쪽 스택을 기록——C#측 `StackTraceUtility.ExtractStackTrace()` + Lua측 `debug.traceback()`.
2. 두 개의 시점에 표식을 남김 (예: A=100, B=150).
3. GC를 강제하고, 남은 풀을 걷는다——[100,150]의 오브젝트는 그 윈도우의 신상품. 참조 체인을 분석——도입 지점이 직접 보임.

### 쓸어내기 로직의 공백

- **무효화된 컴포넌트는 OnDestroy를 발화하지 않음**. 더 골치로운 것은, **한번도 active가 된 적 없이 파기된 GameObject는 OnDestroy를 부르지 않음** (Awake는 발화). OnDestroy 기반의 전량 unbind/쓸어내기가 여기서 붕괴. 대책: 루트노드 관리 스크립트가 Destroy 시 active로 켜서 자식을 쓸어냄, 부모가 능동적으로 1 회 SetActive, editor에서의 Prefab Activation 상태 스캔.
- **leak 사냥은 긴 테스트 필수**——leak은 모래알씩 쌓임. 짧은 윈도우에서는 아무것도 안 보임.

## 4. Lua–C# 브리지의 오버헤드

### 한 줄 코드의 진실

`go.transform.position = pos`의 Lua 바인딩은 다음 경로를 걷는다: 복수 회의 프로퍼티 get → 스택 push → C#↔Lua 형 변환 → 사전 lookup → 멤버 lookup → 임시 userdata 반환. 극단적으로는 `lua_isnumber + lua_tonumber` ×4까지 압축됨——이것이 **크계 횟수를 보면 Lua측 로직량보다 최적화 가치가 있다**는 것을 설명한다.

### 오브젝트 색인과 임시 오브젝트의 함정

C측은 C# 오브젝트를 직접 다룰 수 없어, 주류 솔루션 (xLua/ToLua/SLua)은 정수 ID로 오브젝트를 표현하고, C#측 사전 (ObjectTranslator / ObjectCache / objectsBackMap)이 ID↔오브젝트 사상 보유:

- 오브젝트를 수반하는 파라미터/멤버 호출은 모두 사전 lookup 1 회를 요구.
- **임시 반환 오브젝트** (예 `.transform`)가 Lua측에서 연속 참조되지 않으면 즉시 GC되고, 사전 색인도 삭제. 재획득은 준비한 세트를 재실행——반복 확보 + GC의 거대한 함정. 고빈도 경로는 오브젝트 참조를 캐시해, 임시 크계 오브젝트의 생과사를 반복하지 않게 함.

### 파라미터 마셜의 계층 (경험 기반 참조)

| 계층 | 파라미터 타입 | 이유 |
|---|---|---|
| 엄격하게 회피 | Vector3/Quaternion류 Unity 값 타입, 배열 | 크계마다 구조 변환/마셜링 |
| 중도의 나쁨 | bool / string / Various한 오브젝트 | 비Blittable로 마셜 변환 필요. 문자열은 게다가 매니지드 heap 복사 + utf8/16 변환 |
| 권장 | int / float / double | 스택 직접 수발 |

- **파라미터 수 ≤4**: 10 개 초월 파라미터 함수를 프레임마다 수백 회 부르면 10ms 규모의 손실 (PC baseline 실측. 실기로 재검증).
- **out 파라미터로 복잡한 반환값 대체**: `Vector3 GetPos(obj)`를 `void GetPos(obj, out x, out y, out z)`로——export 코드가 "필드 획득 + 각 float 변환"에서 "수치 체크 + 수치 획득"으로.
- **값 타입 반환값의 캐시 함정**: 일부 바인딩 구현은 반환 오브젝트의 색인을 캐시하지만, **값 타입은 반환마다 신 색인을 주조**. 커스텀 값 타입 (Vector/Color 같은 빌트인 특례가 아닌 것)은 크계마다 Lua측으로 Table을 1 장 더 캐시——`obj.transform.position = LuaVector3.New(...)`가 프레임마다 Table을 생성·회수하는 것은 빈발한 프레임별 소확보원.
- **리플렉션 모드는 Field만 대조**: xLua류 프레임워크의 리플렉션 모드는, 파라미터로 전달된 커스텀 struct의 Properties를 인식하지 않음 (Vector3가 도는 것은 XYZ가 Field이니까). 리플렉션과 코드 생성 양 모드를 가진 프레임워크는 크계 구조를 Field로 설계해야 함.

### Delegate/클로저의 양방향 참조

Lua 함수를 C# 이벤트/delegate에 대입하면 양방향 참조가 형성된다 (상세 §5). C# delegate를 null로 해도 미Dispose의 LuaFunction이 남으면 잔존. 거버넌스: 등록/해제 페어는 동일 인스턴스를 보유. C#측은 "어떤 오브젝트가 delegate를 참조하는가"를 기록해 정기적으로 쓸어냄.

### 정적 export + 자체 ID

정적 함수는 오브젝트/metatable lookup을 생략. 더 나아가면 Object 대신 int ID를 넘기고, C#측 배열 (사전보다 좋음)으로 ID↔Object를 기록해 수명을 자체 관리——**성능과 leak을 한 손에 해결**.

### 계측과 선정의 원칙

- 나눠서 측정: Lua 자신의 시간, C#↔Lua 크계 횟수, 파라미터 마셜링, delegate/클로저, GC——5 개의 원천을 묶어 하나의 귀속으로 하지 않음.
- Lua측 호출 통계: `debug.sethook` 또는 코드 생성기 개조로 각 Wrap 함수에 카운터 삽입 (조건 컴파일, release zero-overhead). C#→Lua 방향은 LuaFunction.Call에 훅.
- **런타임의 차이는 크다——실기의 Release급 데이터를 믿어라**: JIT 유무, 바인딩 구현 (리플렉션/코드 생성), 플랫폼 제한이 모두 다름. Editor 데이터와 역사 기사의 순위는 직접 이식되지 않음.
- **런타임 교체 (xLua/ToLua/SLua/타)는 아키텍처 결정**이고,어느 한 편의 역사적 성능 기사로도 결정되지 않음——먼저 위 순서로 크계 횟수를 줄이고, 이어서 교체의 이야기를 하지 않음.

## 5. Lua측 5 개의 leak원과 Destroyed 기준

### 메커니즘

Lua가 C# 참조를 보유 → 브리지층의 색인 사전이 pin → C# 오브젝트는 Destroyed인데도 Mono heap에 잔존. Lua측의 userdata 회수는 C#측의 색인과 오브젝트 해방을 의미하지 않고, 그 반대도 그러함——**양 끝은 각자의 리듬으로 인크리멘탈 GC를 돌림**.

### 5 개의 원천

1. **Lua 글로벌 (_G)이 직접 오브젝트를 보유**: `local` 누락으로 실수로 _G에 들어간 변수 포함——leak원이면서 동시에 성능 손실도 (글로벌 lookup은 느림). Luacheck계의 정적 검사로 받침.
2. **글로벌 관리 Table이 오브젝트를 보유**: MVC의 Ctrl/Model층이 View/오브젝트를 캐시——참조는 null이 될 수 있는측 (View측) 오브젝트에 두시고, 글로벌 매니저에 두지 말 것.
3. **Lua 함수가 C# 이벤트/delegate에 대입**: 양방향 참조——구독 해제가 없으면 양 끝 모두 회수되지 않음.
4. **Lua 무명 함수를 C# 프록시로 등록**: 등록된 함수는 C# 프록시가 보유. LuaGC 단독으로는 회수 불가——장명의 무명 함수를 등록하지 말 것. C#이 타이머로 프록시를 Dispose.
5. **C# delegate를 null로 하고 LuaFunction을 미Dispose**: delegate 필드의 null은 C#→Lua측만 끊음. 미Dispose의 LuaFunction 자신이 브리지층 색인으로 계속 pin됨. 대책: delegate 매니저가 각 delegate를 참조하는 C# 오브젝트를 기록 + 정기 쓸어내기.

### IClear 쓸어내기 패턴과 그 공백

이벤트를 등록한 C# 클래스에 통일 쓸어내기 인터페이스 (IClear 패턴)를 주고, OnDestroy에서 불러 unbind한다. 두 개의 함정:

- **무효화 컴포넌트는 OnDestroy를 발화하지 않음**——`GetComponentsInChildren<IClear>(true)` + 수동 sweep과, 글로벌 균일 Destroy 래퍼 함수.
- **한번도 active가 되지 않은 GameObject는 OnDestroy를 부르지 않음**——OnDestroy 기반 쓸어내기는 모두 이 공백을 가짐 (§3 참조).

### Destroyed 기준

브리지층 Cache 내의 "Destroyed인데도 색인에 남는" 오브젝트 (C++ 파기·C# 잔존——§3의 위장 null 테스트로 식별)을 센다:

- **이론 목표: 0을 향해가는 트렌드**.
- **지속 상승 = leak**. 두 개의 샘플링 지점에서의 오브젝트 참조 비교와 곁들이면, 특정은 정확한 참조 체인까지 날카로워짐.
- leak 사냥은 **긴 테스트** 필수 (씬입출, UI 개폐 반복 루프 stress).

### 양 끝 GC 리듬의 갭: 먼저 위장 leak을 배제한다

진단 순서: **먼저 Lua GC를 1 회 실행하고, 이어서 Mono 커브를 읽는다**.

- Lua GC 후 Mono가 올랐다가 내리면 → C# leak이 아님——양 끝의 참조 카운트가 비동기. 대책: ① Lua GC 빈도를 올림 (Lua측은 작은 userdata가 LuaGC 단독으로는 회수 불가. 둔하게 빈도를 올리는 게 가장 단순하고 효과적). ② 정기 Tick sweep으로 파기된 오브젝트를 검출해 null화.
- Lua GC 후에도 내리지 않으면 → 비로소 진짜 leak 사냥으로 (§3의 참조 루트 + 참조 체인 소급).

## 6. ffi와 고성능 경로

### 최적화 래더와 규모 (PC i7-4770 / JIT off 실측 규약, 백만 Lua→C# 콜. 실기로 재검증)

`go.transform.position = pos`를 기준으로 한 동일 과제 래더 벤치 (각 단 독립·누산 가능):

| 단 | 시간 | 비고 |
|---|---|---|
| 시작: 풀 프로퍼티 체인 + Vector3 수발 | 903ms | baseline |
| Vector3를 받는 멤버 함수 | 539ms | 크계 프로퍼티 접근을 1 개 절감 |
| 파라미터를 float 3 개로 분할 | 343ms | 값 타입 마셜링 회피 |
| 정적 export + ID + float 3 개 | 304ms | 자체 오브젝트 색인, object/metatable lookup 생략 |
| **ffi 직접 호출** | **200ms** | 이전 단에서 ~1/3 절감 (JIT-on 맥락에서의 실측. ffi의 편익은 JIT 상태 의존, 하술) |

규모의 결론: export 정갈함의 여정 (903→304ms)으로 합계 ~2/3 절감. ffi로 더 ~1/3. 정갈함 코스트는 미미하고 런타임 교체가 필요 없음——**먼저 인터페이스 형태를 고치고, 그다음 ffi를 생각**.

### 왜 ffi는 빠른가——그리고 빠른 게 아닐 때는 언제인가

- **원리**: ffi가 C 프로토타입 선언을 제공하고, LuaJIT가 C와 직접 주고받는 기계 코드를 생성, 바인딩층의 스택 push/사전/마셜링 전체 세트를 생략. Lua↔C#의 ffi 경로 = Lua가 자체 등록한 C 함수 포인터 ID 표를 호출 (C#측은 `Marshal.GetFunctionPointerForDelegate`로 등록, Lua측은 ID로 호출).
- **양날의 검**: ffi가 빠른 것은 JIT가 on일 때뿐. JIT 금지 플랫폼 (iOS/PS4/Xbox——OS가 실행 가능 메모리를 금지)에서는 Interpreter 모드로 오히려 느림——**플랫폼 스위치가 필수** (`if jit then jit.off(); jit.flush() end` 류).
- **LuaJIT Interpreter 모드** 자신이 견실한 선택: 크로스 플랫폼 안정, 거동은 native Lua에 가까움, 실측으로 평균 3~8× 빠름. JIT 모드는 실패해 느려질 수도 있음 (실행 가능 메모리의 연속 확보 실패, 레지스터 부족, 미대응 바이트코드)——JIT로 간다면 `jit.v` verbose 출력으로 hit율을 검증해야 함.
- C 폴백과 JIT는 누적되지 않음: C 경로의 호출이 많을수록 JIT가 최적화할 몫이 줄어듦.

### 파라미터 규약

고빈도 export 함수는 **파라미터 ≤4**. 고빈도 값 타입 (Vector3 등)은 "float 분할 / ID + 정적 함수" 형태를 우선하고, 마셜링을 C측에서 1 회로 해결.

## 7. 흔한 오해 리스트

1. **GetComponent = 리플렉션** ✗ — 캐시포함한 엔진 네이티브 lookup. `FindObjectOfType`가 프레임별 씬 전체 스캔의 안티패턴.
2. **`new WaitForSeconds` = 박싱** ✗ — YieldInstruction 오브젝트 확보. 처치는 정적 재사용.
3. **LINQ는 항상 확보** ✗ — 조작·타입·구현에 달림. 확보 콜스택으로 확인.
4. **확보 레이트가 높음 = leak** ✗ — 높은 확보 레이트는 GC 빈도만 올림. leak에는 참조 루트의 증거가 필요.
5. **Incremental GC는 GC를 빠르게/파편화를 고침** ✗ —pause의 프레임 분산만. 파편화는 임시 확보 제거·풀링·사전 확보로 처치.
6. **GC.Collect는 default 처치** ✗ — 긴 프레임을 만들고 참조 오브젝트를 못 살림. 세이프 윈도우 잡 플로우에서만 사용.
7. **`obj == null`이 Unity 오브젝트 생존을 테스트** ✗ — 파기된 오브젝트는 null과 true. 위장 null 테스트를 쓰라.
8. **GC 후 시스템 메모리가 돌아와야 함** ✗ — Mono측 heap 확장은 거의 페이지를 반환하지 않음. Reserved의 복귀 가부는 백엔드 의존 (Mono 2.x는 오르기만 함, IL2CPP는 줄어들 수 있음)이고, 시스템 PSS는 게다가 늦음.
9. **Lua GC가 끝났으면 C#도 클린** ✗ — 양 끝은 각자의 리듬으로 회수. 먼저 Lua GC 1 회, 이어서 Mono 커브를 읽고 위장 leak을 배제.
10. **OnDestroy 쓸어내기는 반드시 돈다** ✗ — 무효화 컴포넌트와 미active GameObject는 발화하지 않음. 부모측 active 쓸어내기가 받침.
11. **무명 함수가 Add/Remove로 페어가 된다** ✗ — 별 인스턴스. 제거는 no-op. 동일 delegate 인스턴스를 캐시.
12. **delegate를 null로 하면 LuaFunction 해제된 상태** ✗ — Dispose도 해서 브리지층 색인을 제거.
13. **Lua의 문자열 연결은 싸다** ✗ — immutable. `..`는 계층마다 중간 문자열을 생성. table.concat과 단일 버퍼를 쓰라.
14. **바인딩 런타임 교체로 성능 해결** ✗ — 아키텍처 결정. 먼저 크계 횟수 감축·인터페이스 재형성 (파라미터 분할 / 정적 export / 자체 ID), 그다음 ffi, 그래도 교체.
15. **ffi는 항상 빠름** ✗ — 빠른 것은 JIT on뿐. JIT 없는 플랫폼에서는 느려짐. 스위치가 필수.
16. **리플렉션 모드의 struct 전달은 코드 생성 모드와 같다** ✗ — 리플렉션은 Field만 대조. Properties는 인식되지 않음.
17. **"성능을 상하지 않는 계측"이 공짜로 handed에 들어옴** ✗ — `[Conditional]`/`#if`의 조건 컴파일이 필요. release zero-overhead가 기준.
18. **짧은 stress 테스트로 leak이 보임** ✗ — leak은 모래알씩 쌓임. 긴 루프 stress + Destroyed 카운트 트렌드가 필요.

## 8. GC 스캔의 Prefetch와 배칭 (보충)

> 출처: 코퍼스 통합 리스트 B1, 2026-12 추가.
> ⚠️ 명명 함정 주석: 원자료는 **UE5.7의 UObject GC** (module-10 노트에 Unity GC가 아님이라 기재). 메커니즘은 Unity측 대규모 오브젝트 스캔 / 참조 회수에 이식 가능.

<!-- source: …/articles/GCoptimization.md L85–112；summaries/module-10.md L122, L128–130 转述 -->

### 8.1 FPrefetchingObjectIterator: OS prefetch으로 비동기 읽기 선두

- **기법**: GC 마크 단계가 오브젝트 그래프를 스캔하는 중, 반복 `++`로 OS Prefetch IF → OS Prefetch 인터페이스를 사용해 비동기 선두 읽기를 발행——사용보다 먼저 6 번째 오브젝트의 Outer/ClassPrivate와 16 번째 오브젝트의 Class를 prefetch.
- **레이턴시 규모**: 메모리 접근 ~60ns vs L1 ~1ns. 오브젝트 그래프 스캔은 포인터 추적이고, prefetch는 다음 hops의 캐시 라인을 빨리 읽어, 포인터 추적 레이턴시를 마스크한다.
- **이식 메모**: "큰 오브젝트 그래프의 폭/깊이 스캔" 단계 (참조 회수, 도달성 마킹, 풀 스캔)는 모두 동일한 software prefetching 채택 가능. Unity측 시나리오 = 대규모 NativeContainer/엔티티 스캔, editor 풀 스캔 도구.

### 8.2 참조 회수의 배칭 + 명령 캐시

- **기법**: 참조 회수를 **~500 오브젝트/batch**의 블록으로 처리하고, batch별 작업량과 캐시 풋프린트를 평균화.
- **함수 분할**: UE4는 600+ 행의 GC 단일 함수를 ≤90 행의 소형 함수로 분할——명령 캐시 (I-Cache)를 위해: 소형 함수는 핫 영역에 수용되어, 명령 페이지 폴트/추방을 감소.
- **이식 메모**: 긴 함수 + 큰 루프의 핫 스캔 코드는 "배칭 + 소형 함수"로 분할하고, Profiler의 I-Cache miss 지표로 검증.