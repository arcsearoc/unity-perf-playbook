# 애니메이션 최적화 플레이북

> 엔진 비종속 범용 플레이북. 모든 수치는 경험 기반 참조값으로, 도입 전에 반드시 실기 재검증.
> 본문은 메커니즘·결정 규칙·최적화 패턴만 다루고, 구체적 조사 절차는 프로젝트 툴체인을 따른다.

## 1. 애니메이션 비용의 구성

### 1.1 비용 유형의 분해 (비용이 어디로 흐르는지 본다)

프레임당 애니메이션 CPU/GPU 비용은 최소 6 단계로 나뉘고, 각각 다른 Profiler 항목에 대응——조사 전에 매핑해 둘 것:

| 단계 | 내용 | 비용 특성 |
|---|---|---|
| 샘플링/평가 | clip 곡선의 시간 샘플링, 상태 machine 평가, 레이어 blend | clip 수·본 수·레이어 수·Animator 수와 상관. Mecanim은 멀티스레드화 가능 |
| Rebind | Animator.Initialize / RebuildInternalState: clip 로드 + 내부 구조 구축 | Instantiate / SetActive 시 단발 spike. 고빈도 인스턴스화로 만성 비용에 증폭 |
| Skinning | SkinnedMeshRenderer가 본 행렬로 정점 변환 | 비용 ≈ 스킨 메시 삼각형수 × 본 수——"다수 캐릭터" 장면의 CPU 무게급 |
| 구속 | 부모-자식 구속, Aim/Constraint solve | 구속 1개당 행렬 solve 1 회. 체인 수에 선형 |
| IK | 발/손 IK solve | 캐릭터 수 × IK 체인 수. 카링되지 않은 화면 밖 캐릭터는 full로 지불 |
| Culling | Animator 가시성 culling (Cull Update Transforms / Cull Completely) | culling 정책이 화면 밖 캐릭터의 평가/skinning 지속을 결정 |

두 애니메이션 시스템은 Profiler에 별개로 열거된다: `Animator.Update` (Mecanim)와 `Animation.Update` (Legacy)는 다른 모듈——비용 귀속 전에 프로젝트가 어느 쪽을 쓰는지 확인할 것.

### 1.2 어디를 읽고 얼마면 초과인가

- **애니메이션 모듈 4 지점 판독** (실기 Profiler / 성능 리포트 관례): 애니메이션 clip 수 peak, Animator.Update CPU 평균, Animation.Update CPU 평균, MeshSkinning.Update CPU 평균.
- **threshold는 평균이 아니라 주 범위에서 읽는다**: 5%~95% 주범위에서취한다, 경험 참조는 각 판독의 CPU 주 범위 평균 < 3ms. 평균 정상이여도 ≠ 문제 없음——롱테일은 평균에 평활화된다.
- **Skinning 비용의 책임 경계**: MeshSkinning.Update는 삼각형수 × 본 수로 구동. 본 수는 주로 ProcessAnimationsJob에 영향, Optimize Game Object (OGO)가 영향 주는 건 dirty 객체/write-back 단계——양쪽에 필연적 상관 없이, 실기 측정이 권위. 본 수에서 애니메이션 비용 전체를 추정하지 않는다.
- "스키닝 메시가 너무 많다"류 경고는 주로 MeshSkinning.Update와 Animator.Update에 영향. 애니메이션 페이지 CPU 점유율이 높아지지 않으면 신경 안 됨.

### 1.3 AnimationClip 메모리 지표 (척도를 착각하지 말 것)

| 판독값 | 의미 | 결론 |
|---|---|---|
| FileSize | 디스크 상 파일 크기 | 런타임과 무관 |
| MemorySize (Profiler) | 런타임 메모리 판독 | Editor에서는 직렬화 + 원 파일 2부 포함——**신용 불가**. 실기에서는 BlobSize에 근사 |
| BlobSize (Inspector의 Size) | 직렬화 완료된 바이너리 크기 | **신용 가능한 실기 메모리 참조** |

규칙: 애니메이션 메모리 관련 결론은 모두 실기 재측정. Editor에서 실기 규모를 알려면 Inspector 표시 size를 읽는다.

**메모리 압축 메커니즘**: 애니메이션 압축의 본질은 0에 가까운 값을 0으로 만들어 곡선을 상수 곡선으로 바꾸는 것——단순 소수점 절사가 아니다. 따라서:

- 범용 애니메이션 압축은 편익이 명확. Humanoid는 정보가 이미 Muscle 공간에 있어 (already trimmed로 0 근방이 적음) 정밀도 하락 편익이 작다——더 줄이려면 압축 Error를 올리는 수준.
- 경험 참조: FBX import 애니메이션에 keyframe 감소 + 정밀도 압축으로 메모리 ~80%~90% 절감. 엔진 최고 압축 대비 import 후처리 (scale 곡선 제거, float 정밀도 절단)로 추가 ~40%. 수작업 AnimationClip은 원래 작다——생략 가능.
- 회전 압축 오차는 도 단위. Position/Scale 압축 오차는 편차 퍼센티지로, 명목 1~100이지만 실제로 그 이상이어도 성립 가능. 조정 기준: 육안 허용 가능한 편차에서의 최소 크기.

### 1.4 로드와 패키징 메커니즘

- Unity asset 로드 = deserialization. FBX의 AnimationClip 직렬화 파일은 이미 곡선 데이터를 포함해 직접 로드된다. **독립 .anim 파일은 곡선 데이터를 보유하지 않고 소스 파일을 가리키며**, 로드 시 소스 해석 + 포맷 변환을 경유한다.
- 귀결 (경험 참조): 텍스트 직렬화에서는 독립 .anim 로드가 FBX 내장의 50 배 이상이 될 수도 있고 (편집·저장된 상태면 악화), 바이너리에서는 ~2~3 배. 주로 Editor 플레이 모드에 상처를 주고, pack 후에는 영향이 제한적.
- AnimatorController를 Destroy해도 참조 Clip은 해방되지 않는다——참조 카운트 0 도달 + UnloadUnusedAssets 필요.
- 애니메이션 이벤트 타이밍: 이벤트는 평가 후 발화——이벤트 콜백 내에서 인스턴스화한 Animator는 다음 프레임에 평가됨. 동일 프레임 효과를 원하면 새 Animator에 `Animator.Update(0)`을 호출.

## 2. Skinning과 다수 동질 캐릭터: 3 개 노선

모든 노선은 같은 공식에서 시작: skinning 비용 ≈ 스킨 메시 삼각형수 × 본 수 + 프레임당 Transform 계층 곱셈과 write-back. 최적화는 2 층으로 나뉜다: **patch 레벨 (CPU skinning 최적화——이것부터)**과 **아키텍처 레벨 (skinning과 애니메이션 평가를 일반 파이프라인에서 이동)**. 아키텍처 3 노선은 모두 대규모 개조로 최소 패치가 아니다——**판단 전에 프로토타입과 측정**. 일괄 전개 금지.

### 2.1 CPU Skinning 최적화 (patch 레벨)

| 기법 | 메커니즘 | 참조 규모 |
|---|---|---|
| Transform 갱신 최적화 | 글로벌 Transform 읽기/쓰기 (재귀적 local 행렬 곱, 캐시 경로 없음)이 동적 본/skinning 프레임 CPU의 ~30%를 점유할 수 있음. local 행렬 캐시, 곱셈 감소, write-back 통합 | ~30% 점유면 최적화 대상 |
| SIMD 행렬 배치 | 본 행렬 × BindPose 행렬 적을 SIMD 명령으로 배치 계산, 요소별 곱셈 대체 | 40%~50% 절감 (실기 측정 참조) |
| Job화 + 조기 dispatch | 메인스레드 LateUpdate의 본별 루프를 Worker thread로. dispatch 스크립트가 실행 순서로 Job을 가능한 한 조기 dispatch하고 worker thread 사용률 최대화 | 메인스레드 비용이 원래의 한 자리 %까지 하락 가능 |
| 베이킹과 압축 | 동적 체인의 정적 부분 제거. 본 수 감소. 정점별 본 영향 저하 (저사양은 2 본으로 충분) | 면적 × 본 수에 선형으로 하락 |

- 정점 애니메이션 대안: 깃발/풀/파문 최소 이펙트는 BakeMesh로 프레임 시퀀스 메시에 베이크 가능 (메모리와 교환). 베이크 시간이 길어 로드 시 수행. 수백 유닛 × 수백 삼각형 유닛은 저사양에서도 매끄러움.

### 2.2 GPU 애니메이션: 3 개 노선 (아키텍처 레벨)

| 차원 | 노선 A: 텍스처 스키닝 | 노선 B: Instancing + ComputeBuffer | 노선 C: DOTS/ECS 변형 |
|---|---|---|---|
| 본 행렬 반체 | 전 프레임 본 행렬을 텍스처에 기록 (3×4 pack으로 대역 절약) | 텍스처 (본 행 / 키프레임 열) | ByteAddressBuffer를 Shader에서 해석 |
| Submission | Shader가 텍스처를 샘플링해 skinning | DrawMeshInstancedIndirect로 submission | 인스턴싱 mixed submission |
| 정점 데이터 | 일반 스키닝 메시 | boneIDs + weights를 UV2/UV3에 베이크, 정점당 2 본. ComputeBuffer 인스턴스 데이터는 정점당 수십 bytes 규모 | 정점당 최대 4 본 |
| Graphics 요건 | GLES 2.0 호환 | GLES 3.x Instancing | **SM5 필수** |
| 배칭과 규모 | uniform 배열 본 수 상한 회피. 중저사양 Android에서 2600 삼각형 / 24 본 × 300 캐릭터가 Mecanim을 명확히 상회 (실기 측정) | 인스턴싱 submission. 데모는 수천~수만 캐릭터 | 단일 Batch로 200+ 캐릭터 |
| 비용 | GPU 대역/Fill 증가. 애니메이션 이벤트와 blend는 자체 구현 필요 | 자체 파이프라인 | 애니메이션 시스템 전체 자체 구현 (clip 포맷, 레이어, blend) |

노선 노트:

- **노선 A**: 전 프레임 본 행렬을 텍스처에 기록한 후, 캐릭터별 서로 다른 프레임 범위를 샘플링——멀티 캐릭터 비동기가 자연스럽게 해결. 행렬 최종 행은 항상 (0,0,0,1)이라 3×4 전송으로 대역 절약. 함정: clip에서의 회전 추출——euler인지 quaternion인지 확인. 회전 quaternion은 반드시 정규화.
- **노선 B**: 정점별 본 인덱스와 가중치를 UV 채널에 베이크하고, 인스턴스 데이터를 정점당 수십 bytes로 압축. Indirect로 수천 캐릭터를 1 콜의 draw로.
- **노선 C**: CPU측에서 SkinMatrix = (root 본 world 행렬의 역 × 본 LocalToWorld) × BindPose를 Burst Job으로 병렬 계산해 GPU로 전송. 레이어 규약은 "최상위 레이어만 재생". Cross Fade는 신규/구곡선 선형 보간. Additive는 미구현. 범용 DOTS Animator 컴포넌트는 아직 없고, 시스템 전체 구성 구축 필요.

### 2.3 배칭과 의상 교체 (인접 문제)

- 스킨 배칭 전제 = **본 공유 + 동일 material**. SkinnedMesh는 정적/동적 대형역 배칭 미지원——유일한 출구는 mesh 재구성.
- 의상 교체: 본 이름으로 매칭하고, CombineMeshes로 SkinnedMeshRenderer 재구성——배칭 편익과 mesh 재구성 비용을 합쳐 계정.
- sharedMesh 덮어쓰기는 직접 반영 (SkinnedMeshRenderer에 "리프레시" 함수는 없음)지만, 내부 renderer 재구성을 유발——고빈도 대량 사용 시 1 건씩 분석.

## 3. Animator 상태 machine과 blend

### 3.1 프레임 스킵 평가와 본 보간

- 애니메이션 평가 비용 = 샘플링 + 계층 곱셈——렌더링 프레임 수에 본질적으로 의존하지 않음. 엔진 레벨 최적화 패턴 (타사 엔진 애니메이션 모듈의 성숙 실적): 평가를 고정 저빈도 (예 30Hz)로 돌려, 렌더링측에서 본 transform의 **LerpBoneTransforms에 의한 프레임 스킵 보간**을 수행하고, 상태 machine 4 상태 조합과 평가 빈도를 decouple——평가 CPU가 렌더링 프레임 수에 비례해 늘지 않음.
- 이식 가능한 결론: Unity의 고프레임레이트 실기 (60/120fps)에서 애니메이션측 편익은 주로 skinning/Transform. 평가는 클럭다운해 감가 가능. 자체 애니메이션 프레임워크를 짤 때는 평가 빈도와 submission 빈도를 별도 노브로 설계.

### 3.2 상태 machine 단순화 = 메모리 절약 + 동적 로드

- 거대한 단일 Controller에 전 Clip 탑재: 메모리 상주, 초기화 지연 (Initialize/RebuildInternalState). 분할 패턴: 상태 machine에는 작은 코어 Clip군만 남기고, 주변 액션 Clip은 온디맨드로 동적 로드/교체——**상태 machine 단순화 자체가 메모리와 초기화 최적화**.
- **런타임 교체 최종해**: 건별 `override[name]=clip`는 Controller의 Clip 수와 함께 비용 증대 (실기 70+ clip에서 50ms 규모). `ApplyOverrides`도 은탄환이 아니라——여전히 느리고 heap 할당도 낸다. 최종해 = **완성된 AnimatorOverrideController를 N개 사전 구축하고, 런타임 animatorController 참조를 통째로 교체**해 건별 override + ApplyOverrides의 이중 비용을 회피.
- 타이밍 규칙: 동적 AddClip / 교체는 씬 전환 시 수행, 전투 중 고빈도 수행 금지.
- NPC 씬 메모리: Humanoid 리타겟팅으로 복수 캐릭터가 동일 Clip군 (공통 대기/웨이브 등)을 공유 가능, 유지 애니메이션량이 "캐릭터 수 × 액션 수"에서 "액션 수"로 감소.

### 3.3 Blend와 상태 machine 거동 함정

- **BlendTree 가중치** = 시간 정규화된 Clip의 가중 평균. **길이가 다른 Clip**을 blend하면 출력 길이가 파라미터와 함께 drift——애니메이션 이벤트 의존이나 Duration 읽기 로직에 주의.
- **UI 개폐 애니메이션**: 아무것도 하지 않는 빈 상태 + OnStateExit로 컴포넌트 무효화. 함정 = 재입장 시에도 빈 상태를 경유하고, **Write Defaults가 default 체크 → 애니메이션 프로퍼티가 복원되지 않음**. 첫 프레임 플래시 → 전부 열린 상태에서 Prefab 저장.
- **화면 밖 갱신 체크**: Cull Update Transforms / Cull Completely가 화면 밖 캐릭터의 평가/skinning 지속을 결정. **Cull Completely는 RootMotion 캐릭터를 화면 밖에서 동결**——어떤 culling 정책이든 "화면 밖 → 복귀" 거동을 검증해야 함. updateWhenOffscreen은 프레임당 SMR Bounds 갱신에도 영향.
- 도구측: UnityEditor.Animations API로 Transition을 일괄 편집할 때, 부분 상태 machine과 BlendTree는 재귀 탐색 필요.

## 4. 파티클

### 4.1 지표별 비용 분해

| 단계 | 내용 | 비용 특성 |
|---|---|---|
| 방출 | rate × lifetime, startCount, Burst | 파티클 수의 발생원. Burst의 단일 프레임 peak는 별도 관찰 |
| 시뮬레이션 | particle별 갱신 + 모듈 (color/size/UV/충돌 응답) | CPU측. 동일 화면 particle 수에 선형. 모듈 수가 누적됨 |
| 충돌 | 월드 충돌 / particle 간 충돌 | 높음——온디맨드로 활성화. default 전부 ON에 두지 말 것 |
| 화면 점유율 | 큰 alpha 투명 particle의 겹침 | GPU fill 무게급. 흔히 시뮬레이션보다 아픔 |
| 렌더링 | particle 수 × material/texture | material 1개, mesh particle 1개가 각각 Batch 후보 |

### 4.2 결정 규칙

- **화면 밖 pose**: 카메라 밖 particle은 pose/정지해 CPU 절약. 다만 **재표시 순간**에 spike가 있다——시뮬레이션 재개, 캐치업, Batch 재구성이 1~2 프레임에 집중. "화면 밖 체류 → 복귀" 프레임레이트 곡선을 기록해 검증. 정상 상태만으로는 부족.
- **동일 화면 particle 수 참조 상한**: 경험 참조값——동일 화면 active particle 총수 ≤400, particle system 수 peak ≤600 (저사양) / ≤1000 (중고사양), 단일 에미터 ≤50 (thresholds.md §2/§4의 particle 행과 동일 기준). 초과 시 에미터를 분할하고 페이드인/아웃을 배치화. 실기에서는 순간 peak가 아니라 5%~95% 주 범위를 읽는다.
- **Overdraw와의 상호작용**: particle을 작게, 가장자리를 부드럽게, 페이드아웃 곡선은 화면 점유율 하락——흔히 수치 감소보다 편익이 큼. 먼저 애니메이션 페이지의 높이가 CPU (시뮬레이션)인지 GPU (fill/배칭)인지 판별. 두 기준을 섞지 말 것.
- **콜백 내 GC**: ParticleSystem 콜백/이벤트 API가 default로 배열을 반환하면 heap 할당 발생——NonAlloc 오버로드 사용.
- **풀링의 부모-자식 분할**: 컴포넌트는 부모 노드, ParticleSystem은 자식에. Activate/Deactivate는 자식만 조작하고, 부모는 컴포넌트 Enable/Disable——Scale=0으로 숨기면 particle이 계속 움직여 CPU를 낭비.

## 5. 흔한 함정 리스트

1. Editor에서 Profiler의 AnimationClip MemorySize를 실기값으로 취급 (직렬화로 배증, 신용 불가)——실기 결론은 Inspector 표시 size를 읽을 것.
2. 독립 .anim 파일은 FBX 내장보다 훨씬 느리게 로드된다 (소스 해석 + 포맷 변환). 주로 Editor 플레이 모드에 상처.
3. AnimatorController를 Destroy해도 Clip은 해방되지 않는다——참조 카운트 0 + UnloadUnusedAssets 필요.
4. 애니메이션 이벤트는 평가 후 발화: 이벤트 콜백에서 인스턴스화한 Animator는 다음 프레임 평가. 동일 프레임이면 `Animator.Update(0)` 호출.
5. Cull Completely + RootMotion 캐릭터가 화면 밖에서 동결. culling 정책 변경은 반드시 화면 밖 → 복귀 거동 검증.
6. BlendTree 길이 다른 Clip blend——출력 길이가 파라미터와 함께 drift.
7. UI 애니메이션 재입장에서 빈 상태 경유 + Write Defaults default 체크: 프로퍼티 미복원. 첫 프레임 플래시는 전부 열린 상태 Prefab 저장으로.
8. 순수 정점 애니메이션 메시가 거짓 frustum culling에 걸림——bounds 수동 수정.
9. 본은 설정수로 과금: 40 설정에 30 사용이어도 40으로 과금.
10. GPU skinning 노선의 회전 quaternion 추출에서 norm ≠ 1이 직접 에러. 저사양 tex2Dlod 샘플링 적응은 실측 필요.
11. SkinnedMeshRenderer.sharedMesh 덮어쓰기에 리프레시 함수 없음——직접 반영이지만 내부 재구성 유발.