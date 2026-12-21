# 렌더링 성능 최적화 플레이북

> 범용 Unity 렌더링 성능 리퍼런스: 모바일 우선, PC 는 대조군. 렌더링 CPU 측과 GPU 측의 비용 구성, 배칭과 인스턴싱 트레이드오프, GPU 아키텍처 원리, 메트릭 판독, 그림자/라이팅, 흔한 함정을 다룬다. 상용 진단 도구 의존 없음——측정 툴킷은 Unity Profiler, Frame Debugger, RenderDoc, 엔진 내장 통계, GPU 하드웨어 counter (읽는 법은 §5). 이 문서의 모든 수치는 경험 참조값이며, 기기/프로젝트를 넘어 쓸 때는 대상 기기에서 반드시 재검증.

**마스터 트리아지 원칙: 먼저 쪽을 특정하고, 다음에 구간을, 그다음 경로를 고른다.**

1. 먼저 CPU bound 인지 GPU bound 인지: 메인 스레드 Camera.Render 시간 vs WaitForPresent/WaitForGPU 류 대기 (§1.2).
2. CPU bound 면 4 구간으로 분할: 카링 / submission / 대기 / 고정 비용 (§1.1).
3. GPU bound 면 층층이 드릴: fill rate → 아키텍처 → 메트릭 (§3–§5).

CPU submission 오버헤드를 낮추는 세 가지 범용 경로 (본문 전체를 관통):

- **수량 절감**: 카링, LOD, 계층 제어, 중복 오브젝트 축소.
- **배칭**: 정적 배칭 / SRP Batcher / GPU Instancing / 동적 배칭을 조건으로 선정 (§2).
- **1 회 submission 비용 저하**: shader state 단순화, 중복 Set/Upload 감소 (SRP Batcher 는 여기).

## 1. 렌더링 CPU 측 비용 구성

### 1.1 한 프레임 렌더링 CPU 시간의 4 분할

Unity Profiler 의 Camera.Render 하위에서, 렌더링 CPU 시간을 4 구간으로 분할한다——**먼저 구간을 특정하고, 그다음 최적화 경로를 고른다**:

| 구간 | 내용 | 전형적 증상과 행선 |
|---|---|---|
| 카링 구간 | 가시성 판정, UI Canvas 카링, 그림자 캐스터 트리밍 | Culling 점유율은 경험상 10%–20%, **20% 초과는 주의** (§1.3) |
| Submission 구간（배칭 / DrawCall 준비） | 정적 배칭, 동적 배칭, SRP Batcher, Instancing 설정, 상태 전환 | submission 시간이 높다 → §2 배칭 체계 |
| 대기 구간 (Wait / Present) | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | 여기가 높은 것은 대부분 **CPU bound 가 아니라** GPU bound 이거나 vsync (§1.2) |
| 고정 비용 구간（렌더링 준비） | 카메라별 고정 오버헤드: 그림자, 포스트 이펙트, 오클루전 관리, RT 전환 | 단일 모델/카메라가 비쌀 때의 주범——각 제어 항목과 활성화 타이밍을 순서대로 확인 |

### 1.2 대기 구간의 증감——진짜 병목을 판정한다

- **WaitForTargetFPS 와 BuildBatch 는 자리를 바꾼다**: vsync 온에서는 대기가 WaitForTargetFPS 에 나타나고, 오프에서는 BuildBatch 에 나타난다. 한쪽이 높은 것 자체가 병목은 아니다——대기의 「다음 링크」 를 본다.
- **Gfx.WaitForPresent (멀티스레드 렌더링) / Graphics.PresentAndSync (싱글스레드 렌더링)**: 메인 스레드의 Present 대기 + vsync 대기. **값이 높다 = GPU 부하가 무겁다**——삼각형 수·간단한 shader·저해상도에서 공략. Android 대다수 기종은 vsync 를 못 끈다.
- **WaitForGPU 가 높다 = GPU bound**. WaitForPresent 가 눈에 띄지 않아도 GPU 유휴 ≠ 증명: GPU 측 메트릭 (§5) 과 교차 검증할 것.
- **RenderThread 가 높다 ≠ 렌더링 압력**: MeshSkinning, Cloth 등의 Job 을 기다리는 것일 수 있다.
- **WaitingForJob 이 높다**: UI Canvas rebuild job 미완료로 렌더 스레드가 기다리는 가능성 (UGUI 의 일부 처리는 초기 버전 이후 메인 스레드에서 이주).

### 1.3 DrawCall 과 Batches 읽기

- 일반적으로 **DrawCall ≥ Batches**. 둘은 서로 다른 기준이다 (Batch 는 정렬 후의 배칭 결과에 가깝다).
- **SRP 파이프라인에서의 핵심 판정 규칙: DrawCall 이 수백, ~1000 에 달해도 Batches 가 200–300 으로만 있고 렌더링 시간이 평범하면 → DC 를 따로 쫓지 않는다.** Batches 가 적다 = 상태 전환이 적다. CPU 가 실제로 내는 값은 전환과 submission 의 비용이지, DC 카운트 자체가 아니다.
- 드라이버 수준 submission 수 (glDrawElements 등) ≠ Batches——기준이 달라 직접 비교 불가.
- **Triangle 통계는 이번 프레임에 렌더링된 삼각형 수**이며, 씬 모델 삼각형이 아니다: 멀티패스 shader 나 듀얼 카메라로 두 배 집계.
- UGUI 씬에서는 Canvas.RenderSubBatch 피크를 UI submission 수로 그대로 읽는다 (모바일 실측에서 수백 submission 이 수 ms 에 대응하는 사례. 일부 Unity 버전의 marker 이름은 CanvasBatchIntermediateRenderer.RenderSubBatch, 같은 계열 기준).
- 카링 측 판독 앵커: Camera.Render 를 드릴다운해 Culling 점유율 10%–20% 가 건전역, 20% 초과는 주의.

### 1.4 규모 참조값 (실측 재검증)

| 메트릭 | 참조값 |
|---|---|
| DrawCall 주류 범위 (저사양기) | 0–150 (씬 전체 기준 0–200) |
| 씬 삼각형 피크 | < 10 만 |
| 스킨 메시 삼각형 수 | < 1500 삼각형 |
| 파티클 렌더링 시간 (Update + Draw) | < 3ms. Playing 파티클 시스템 프레임 피크 ≤ 50 (Active 기준, 저메모리 기기) |
| UI DrawCall 건전역 (주 화면) | 20–30 |

### 1.5 카링 체계 선정 (카링 구간을 드릴 후)

Culling 점유율이 예산 초과이거나 submission 량이 겉보기에 과대일 때, 알고리즘 전가복에서 경로를 고른다:

| 알고리즘 | 단계 | 요점과 비용 |
|---|---|---|
| Frustum 카링 | 애플리케이션 단계 | 바운딩 볼륨 교차 판정. 가장 효과적인 수단 중 하나, 범용 상시 온 |
| 거리 카링 | 애플리케이션 단계 | 오브젝트-카메라 거리로 직접 카링. 씬별 조정 필요. 식생 인스턴스 다수 씬에 적합 |
| Occluder 소프트웨어 카링 | 애플리케이션 단계 | CPU 가 저해상도 Z-Buffer 를 구축하고 큰 오클루더를 그린 뒤 작은 오브젝트의 바운딩 박스를 판정. 아트 측의 오클루더 지정 필요·CPU 소비·GPU stall 없음——큰 오클루더가 있는 씬용 |
| Occlusion Query (하드웨어 occlusion 쿼리) | 뎁스 테스트 → 애플리케이션 | 바운딩 박스/프록시를 그려 샘플 수를 readback. **readback 은 PCIe 라 느리고, 범용 해 = 이전 프레임 결과 readback 으로 이번 프레임 가시성 결정** (바운딩 박스는 보수적, 오답 비용 작음)——중규모 씬 |
| 자체 카링 / PVS | 애플리케이션 단계 | 대형 월드에서 셀별 가시 집합 사전 계산. 청크 스트리밍과 세트 |

- **그림자 캐스터는 숨은 카링 청구서**: 캐스터 삼각형 수 × Shadowmap 해상도가 그림자의 2대 승수 (§6)——대형 씬에서는 먼저 그림자 캐스터 카링을 확인하고, 그다음 본 렌더링 카링을.
- **배칭 vs 카링의 긴장**: 수동으로 거대 메시에 머지하면 CPU 카링이 Renderer 전체 바운딩 박스로 작용——교차만 있어도 전체 데이터가 GPU 프론트엔드로. 분할 해상도를 남겨 카링을 먹이고, 배칭은 SRP Batcher / Instancing 에 맡긴다 (§2.5 반례와 상호 검증).
- **CullingGroup 계열 리스너 API** 는 인스턴스 수로 과금된다 (4000 인스턴스 ≈ 2ms 가 중급기 기준). 고빈도 가시성 반전 오브젝트는 오브젝트별 SetActive 보다 이쪽을 우선.

### 1.6 Impostor

카링은 「무엇을 그리지 않을지」 를 정한다. Impostor 는 「더 싼 것으로 바꿔 그린다」 를 정한다: 원경 또는 다수의 풀 모델을 사전 베이크된 방향 텍스처·billboard 쿼드·점군 (즉 impostor/billboard 대체) 으로 교체해 정점 submission 과 PS 비용을 바닥까지 끌어내린다. 전형적 장면: 식생/풀/쇄석의 광대 원경과 「다량 중복이 불규칙하게 교차」 하는 오브젝트 (negative-instancing 의 반례 장면, §2.5 와 상호 검증). 비용과 제한: impostor 텍스처가 메모리를 먹는다. 시점 변화 시 방향 전환이 팝할 수 있다. 라이팅과 그림자 충실도가 저하——원거리 LOD 의 별 경로. 타깃 거리 티어와 품질 허용도와 맞바꾸며 검토하고, 실측 검증.

## 2. 배칭과 인스턴싱 트레이드오프

### 2.1 네 가지 방식——선정표

| 방식 | 배칭 조건 | 장점 | 단점 / 제한 |
|---|---|---|---|
| 정적 배칭 | 다른 메시 + **동일 머티리얼** (Static 체크로 통합 메시에 합류, 각각 SubMesh) | 정점 바인딩과 지오메트리 전송 절약, 인접 동일 머티리얼 전환 제거 | 오프라인 머지는 중복 정점 포함 → 빌드와 메모리 증대. 런타임 머지는 CPU 단기 스파이크. lightmap 붙은 면은 전통 배칭 불가 (lightmapIndex 가 UV2 점유) |
| SRP Batcher | 다른 메시 + **동일 shader 이자 동일 버리언트** (머티리얼 프로퍼티 차이는 무시) | Batch 내에서 CPU Write 없음. 머티리얼 데이터는 VRAM 상주로 재업로드 없음 | CBuffer 고정 VRAM 오버헤드. MaterialPropertyBlock 미지원. Mesh/SkinnedMeshRenderer 전용. 실측 silent-failure 함정 (§2.4) |
| GPU Instancing | **동일 메시 + 동일 머티리얼**, 다량 중복 | 배칭과 동시에 오브젝트별 submission 도 절약. 오브젝트별 차이는 CBuffer/Instanced 데이터 경유 | **순손실 가능** (§2.5). 교차로 흐트러지기 쉬움. 멀티패스 shader 는 전 패스에 instancing 코드 필요 |
| 동적 배칭 | 소(小)메시, < 65536 정점 | 설정 제로 | 신규 파이프라인에서 가장 비권장. 스키닝 메시 미지원. 머지 메시는 VRAM 업로드 후 해제 (소스 메시는 상주 채로) |

**조합 전략 (URP 프로젝트 경험)**: SRP Batcher 를 주력으로 (미지원 shader 나 교차로 인한 배칭 실패를 제외), 곁들여 런타임 정적 배칭 (비중복 소품 묶음 타격) + GPU Instancing (다량 중복 모델). UI 와 파티클은 각자의 배칭 경로를 걸으므로 개별 분석 필요. 양쪽 호환이면 SRP 우선. MaterialPropertyBlock 은 SRP 를 끊으므로, 이 부류는 Instancing 로. 복합 가능: 3D 씬은 SRP + 중복은 Instancing.

### 2.2 SRP Batcher internals

전통 파이프라인은 Draw 마다 방대한 머티리얼 데이터 준비를 다시 한다 (머티리얼이 많을수록 CPU Setup 이 무겁다). SRP Batcher 는 머티리얼 데이터를 GPU 메모리에 영속화하고, 내용 변화 시에만 재업로드. 엔진 내장 프로퍼티는 전용 고속 수집 경로를 탄다. 캡처에 세 cbuffer 가 찍힌다:

- cbuffer0 = 글로벌 shader 변수 (프레임당 1 회 리프레시).
- cbuffer1 = UnityPerDraw (고정 크기 링 버퍼 반복 사용, 범위 포인터만 이동).
- cbuffer2 = UnityPerMaterial (동일 머티리얼이면 완전 불변).

활성화하면 Draw 이벤트 수가 거의 절반으로 줄고, 단일 오브젝트도 instanced draw 를 탄다. 요점: **CPU submission 최적화는 「API 호출 수」가 아니라 「중복 Set/Map/Upload」 을 볼 것**——군더더기 호출 제거는 프레임레이트를 거의 움직이지 않고, 버퍼 업로드 최적화의 편익이 현저하다.

### 2.3 배칭 방해 요인 체크리스트 (배칭 안 될 때 항목별 확인)

1. 서로 다른 머티리얼 오브젝트의 **위치 교차**: 교차 순서가 N 개 Batch 를 N~2N 으로 찢는다.
2. **서로 다른 Cull 상태** (Off/Back/Front 중 하나라도 다르면 단절): Cull 값 통일. 투명 오브젝트는 정렬 사정으로 강제 변경이 어렵다.
3. **서로 다른 unity_LightmapST**: 해법 = 정적 배칭 (UV 가 월드 공간으로 통일) 또는 GPU Instancing (CBuffer 엔트리로 배칭).
4. **서로 다른 Lightmap index**: 전통 배칭 불가, SRP Batcher 제외.
5. **머티리얼 직렬화 잔존 키워드** (여분 키워드가 직렬화되는 엔진 버그): 클린업 후 모바일 실측에서 CPU 렌더링 비용 ~20% 차이 사례.
6. **CBuffer 에 선언됐으나 Properties 에 없는 Uniform**: GLES 실측에서 SRP silent failure, Editor 는 compatible 표시 (§2.4).
7. **MaterialPropertyBlock**: SRP 를 직접 끊는다.
8. **비인접 RenderQueue**: 비인접 배칭은 큐 인접이어야 통합 가능.
9. **멀티패스 shader**: GPU Instancing 은 전 패스에 instancing 코드 필요.
10. 파티클 시스템: SRP 하에서는 Mesh 모드만 instancing 지원, 편익도 제한적.

### 2.4 SRP 실측 vs Editor (실측에만 드러나는 함정)

- GLES 실측에서 Uniform 이 「CBuffer 에 선언됐으나 Properties 에 없는」 shader → SRP Batcher silent failure 인데 Editor 는 여전히 Compatible 표시. 검출법: CBuffer 선언과 Properties 리스트를 shader 별로 대조.
- 커스텀 SRP Feature Block 은 Unity 가 할당하는 오프셋 크기에 맞춰 선언해야 한다——아니면 cbuffer overlap 으로 데이터가 흐트러진다.
- 엔진 버전 거동은 타깃 버전에서 확인: SRP Batcher 호환 규칙과 실측 거동이 버전 사이에서 현저하게 변동.

### 2.5 Instancing 은 순손실 가능 (결정 전 체크)

실측된 모바일 패턴: instancing 대상 무리를 GPU Instancing 으로 전환한 후——

- 소정점 수 (수십 정점): CPU submission 이 거의 절반, GPU Present 가 소폭 상승, 순편익 양(+)의.
- 대정점 수 (수천 정점): CPU submission 은 여전히 낮아지지만, **GPU Present 가 거의 두 배가 되어 프레임레이트 하락**.

이유: Instancing 은 오브젝트별 submission 비용을 GPU 정점 처리로 옮기고, 인스턴스별 데이터의 일괄 submission 이 세분 카링이 의지하는 공간 국소성을 약화한다. **교훈: Instancing 도입 전 GPU 측 여유를 확인할 것. CPU bound 와 GPU bound 의 편익을 서로 이송하지 말 것.** CommandBuffer 버전은 Update 오버헤드와 GC 도 추가로 절약.

관련 반례——「DC 감소 ≠ GPU 고속화」: 크로스리전 소메시를 수동으로 거대 메시에 머지하면, CPU 카링이 Renderer 전체 바운딩 박스로 작용해 교차만 있어도 전체 데이터가 GPU 프론트엔드로 들어오고 정점 처리와 전송 비용이 이미 지불된다. **수정: 공간 국소성을 위한 분할 해상도를 남겨 CPU 카링을 먹이고, 배칭은 Static Batching / GPU Instancing / SRP Batcher 에 맡긴다.**

### 2.6 RenderQueue 강제 배칭 vs Early-Z

RenderQueue 를 조정해 불투명 오브젝트를 연속 그리기로 강제하면 배칭이 개선되지만, 엔진은 기본값으로 불투명을 근→원으로 그려 Early-Z 에 먹인다. **강제 정렬이 Early-Z 를 깨면 저사양기 (하드웨어 카링 없음) 의 Overdraw 부담이 통째로 GPU 로 넘어간다**. 「CPU Batch 편익 vs GPU fill rate 압」 을 저울에 건다. 권장 순서는 여전히 Opaque → AlphaTest → Transparent. Opaque 와 AlphaTest 의 교차 렌더링은 뎁스 기록백의 파이프라인 stall 을 부른다.

### 2.7 정적 배칭과 메모리 트레이드오프

- Static 체크 → 대 VBO + 저 DC. 체크 없음 → 저 VBO + 고 DC. **경험칙: DC 가 이미 낮으면 (~50 전후) DC 를 조금 VBO 와 바꾸는 것이 타당하고, 대역과 메모리를 절감**.
- 머지 메시 정점 > 65535 → 엔진이 32-bit 인덱스로 전환. 자발적으로 메시를 분할.
- **서로 다른 정점 속성의 메시 combine 금지**——속성이 서로 메꿔 낭비된다. Submeshes 모델 머지는 CombineInstance 마다 triangles 재지정 필수.
- AssetBundle 로드가 Static 플래그를 잃는 일이 있다 (복수 버전 엔진 버그): prefab 화 오브젝트를 쓰거나, 로드 후 정적 배칭 API 수동 호출.
- 다수 소오브젝트가 교차로 배칭을 끊고 재배열이 불가능할 때: Texture2DArray 머티리얼로 복수 머티리얼 통합. 반투명 교차가 SRP 를 끊을 때: 머티리얼 큐 분할 / 머티리얼 통합 / 원거리를 프레임 시퀀스로 다운그레이드.

## 3. GPU 측 비용: Fill Rate, Overdraw, 투명과 포스트 이펙트

### 3.1 Fill Rate 와 Overdraw

Fill rate = 프레임마다 셰이딩 (또는 블렌드) 되는 픽셀 총량으로, 「해상도 × 픽셀별 중복 셰이딩 횟수」 로 결정된다. Overdraw 에는 공인된 측정 공식이 없다 (흔한 기준은 Σ그린 픽셀 / Σ화면 픽셀로, 점유율 높은 프레임에 끌려가기 쉽다). **그 가치는 동일 도구 기준 내에서의 순위와 전후 비교에 있다**.

경험 참조 라인 (재검증 요):

| 메트릭 | 참조값 |
|---|---|
| 평균 fill 배율 | > 3 주의 (스카이박스 있으면 4 까지 허용) |
| 피크 프레임 Overdraw | > 5 는 본색으로 다룬다 |
| 파티클 Overdraw (중저사양기) | ≤ 5 |

조사 루틴: Overdraw 차트 + 동일 프레임 스크린샷 대조로 「면적이 과대하고 레이어가 과다한」 발생원을 노린다. Overdraw 절감의 3 축: 파티클 수와 동시 화면 수 감축, 오프스크린/원경 파티클의 Update 무효화, 화면 피복 면적 축소 (전체 화면 이펙트 축소, quad 대신 팔각형, 다층 billboard 의 오프라인 프레임 시퀀스 베이크).

### 3.2 투명 레이어 수

Alpha Blend 는 뎁스를 쓰지 않는다 → 파이프라인 stall 은 없지만, 겹치는 레이어의 Overdraw 가 모두 유지되고 거리 정렬 + 레이어별 블렌드가 필요하다. 투명 레이어 수는 fill rate 의 제1 증폭기:

- 동시 가시 투명 레이어 수 제어 (이펙트, UI 글로우, 수면, 반투명 식생).
- 반투명은 불투명으로 바꿀 수 있으면 바꾼다 (식생은 극력 불투명 + 형상 맞춤).
- Alpha Test 는 뎁스를 쓰지만 「그릴지 말지는 PS 완료 대기」——구 GPU 는 Early-Z 를 직접 죽이고, 현행 GPU 는 조기 테스트 후 기록백 가능. 어느 쪽이 빠른지는 case by case.
- **이펙트 다운스케일 (투명 이펙트를 반해상/저해상으로 렌더링)**: 이펙트 층을 별개의 저해상 RT 에 렌더링하고 샘플백으로 합성 (1/2 또는 1/4 에서 시작). fill 비용은 면적으로 이차함수처럼 감소하고, 소프트한 번짐질감은 이펙트에서는 거의 무손실. §3.3 의 Bloom 다운샘플과 같은 사고. 비용: 여분 Blit 1 회와 RT 왕복 대역 (계상 필수, §3.3/§4), 예리하거나 고상세한 이펙트가 무뎌진다——광역 소프트 이펙트는 편익 대, 하드 엣지는 실측으로 화질 비교 후取舍.

### 3.3 포스트 이펙트

- **OnRenderImage 의 모바일 비용**: Graphics.Blit 한 줄만으로도 실측 가능한 프레임 하락. 대안: OnPreRender 에서 카메라에 RenderTexture 를 할당하고, OnPostRender 에서 포스트 이펙트——동일 시각으로 프레임레이트 대부분 회복 (중저사양기에서 현저). 전제 = HDR 없음 (Gamma 공간에서 HDR 효과는 퇴행 가능). 양쪽을 동일 카메라에서 혼재 불가.
- **복수 이펙트는 반드시 통합**: 독립 Blit 수 각각 왕복하는 것은 성능 사고——동일 Blit/동일 shader 로 통합하고, 키워드로 각 이펙트 토글. 프레임마다 쓰는 머티리얼 프로퍼티 ID 는 캐시. 문자열 키를 쓰지 말 것.
- **성능 감응 파라미터**: DOF 비용은 블러 크기로 결정 (모바일은 최소값 권장. Bokeh 는 Gaussian 보다 훨씬 비쌈. 가장자리 어두움은 DOF 가 아닌 Vignette). Bloom 은 Quality 와 ScreenPercentage 를 내려서 off 보다 균형. 다운샘플은 1/4 또는 1/8 해상도에서 시작. SSR 포스트는 기본적으로 모바일 부적.
- **로컬 Bloom**: 이펙트 발광만——고휘도 영역을 1/4~1/8 변장 RT 로 직접 블러 (전 해상도의 다운샘플이 아님), 대역 75%–94% 절감 가능 (소스 수치, 실측 재검증). 글로우 텍스처는 anisotropic/trilinear 필터 off.
- **Clear 시간이 높음 = 포스트 이펙트 과용 증세**: 프레임마다 포스트 이펙트가 많을수록 확보 버퍼도 많다. 먼저 고빈도 vs 산발로 분류, 다음에 「전체 off·1 항목씩 on」 으로 이분 특정.
- **깊이 텍스처의 혼재**: shader 내 _CameraDepthTexture 샘플링은 그 카메라의 깊이 렌더링을 트리거해 DrawCall 배가 가능. 멀티카메라 씬은 「후단 카메라 RT 컬러 vs 전단 카메라 깊이」 체인을 우선.

### 3.4 RenderScale, 동적 해상도와 업스케일링

RenderScale 는 타깃 해상도와 **곱셈**으로 작용해 fill rate 의 가장 직접적인 총 스위치. 동적 해상도는 밑바닥에서 플랫폼 Memory Aliasing 에 의존 (Vulkan/DX12. GLES 는 저수준 메모리 API 가 없어 소프트웨어 스케일링으로 퇴화), 전제는 GPU bound. 멀티패스 포스트의 직렬은 대역 병목을 만들기 쉽다 (총 GPU 대역의 20%+ 까지 실측)——RenderScale 하향과 포스트 패스 축소는 세트로 실시.

저해상도로 절약한 fill rate 는 **슈퍼 해상도 / 업스케일링** 으로 품질을 되살릴 수 있다: 출력 해상도 미만으로 렌더링하고, 공간적 또는 시간적으로 재구성해 타깃 해상도로 되돌린다 (FSR/NIS 계 공간 재구성, SGSR/TAAU 계 시간 재구성. Unity 에도 SGSR 등). 시간 재구성은 카메라 지터 + 이력 프레임에 의존해 보통 공간 재구성보다 우위지만, TAA/MSAA 와 UI 선명도와 상호작용한다. 재구성 패스 자체도 Blit 샘플백과 이력 RT 대역을 가져 계상 필수 (§3 의 readback 주석 참조). 해상도 축소 경로와 업스케일링은 동일 변수의 양면——한꺼번에 계산하고 실측 검증.

## 4. 모바일 GPU 아키텍처와 대역

### 4.1 세 가지 아키텍처와 진화의 동기: 대역 곧 전력

모바일 GPU 의 제1인자는 연산량이 아니라 **대역——대역은 전력으로 직접 환산된다** (경험 환산: 10GB/s ≈ 1000mW, 기기 총 전력의 20%+ 에도). 세 아키텍처는 대역 때문에 태어났다:

- **IMR (데스크톱 주류)**: 비용을 도외시하고 처리량만 추구는다. 전체 화면 framebuffer 를 다수 회 읽고 써서 대역이 무겁다.
- **TBR (모바일 주류)**: 화면을 타일로 분할 (주류 32×32). 타일 내 Depth/Blend 는 전부 온칩에서 완료——그래서 MSAA 가 싸다.
- **TBDR**: TBR 에 deferred 한 단 (binning) 을 더해 픽셀 셰이딩을 가시성 판명까지 지연시켜 Overdraw 를 더 말살한다.

**TBR 의 두 함정**: 정점 데이터 + 프리미티브 리스트가 VRAM 에 착지했다가 다시 읽힌다 → 정점 수가 거대할 때 대역 오버헤드가 현저하다 (모바일 tessellation/geometry shading 비용의 근원). 다수 타일에 걸치는 큰 삼각형은 반복 래스터라이즈된다.

### 4.2 벤더별 하드웨어 카링: HSR / FPK / LRZ

- **HSR (PowerVR 계)**: 픽셀급 즉시 렌더링. Tag Buffer 가 「픽셀 → 프리미티브」 사상을 유지. 그리기 순서 무관, 이론상 제로 Overdraw.
- **FPK (ARM Mali 계)**: quad(2×2) 급 선행 읽기 픽셀 카링. 뎁스 FIFO(~128 엔트리) 로 중복 제거. **Early-Z 의존**——Early-Z 무효면 FPK 무효. 투명 오브젝트 미지원.
- **LRZ (Qualcomm Adreno 계)**: binning 단계에서 저해상도 Z-Buffer 로 프리미티브 카링.

### 4.3 HSR/FPK 의 실패 조건——하드웨어 카링에 의존하지 말 것

- **용량 만충 시 flush**: Tag Buffer / 뎁스 FIFO 가 현행 오클루전 관계를 못 끌어안으면 자발 flush, 오클루전이 분실되어 → Overdraw 역행. **삼각형이 특히 많은 씬이야말로 TBDR 의 약점**.
- 실측 HSR 유무 검증: 카메라 앞에 전체 화면 불투명 쿼드를 층층이 쌓고 (먼 쪽일수록 낮은 RenderQueue), 층 수와 함께 프레임레이트가 떨어지는지 본다——HSR 기는 몇 층을 쌓아도 풀 프레임레이트, 비 HSR 기는 2 층에 현저 하락. 저사양기는 보장 없음 → **대형 지형은 여전히 RenderQueue 말미로 밀어 Early-Z 를 저사양기에서 먹인다**. 엄격 정렬과 배칭이 충돌하면 프로젝트별로 tinh 심.
- **결론: HSR/FPK 는 「上添花(베끼는 것)」. 씬 복잡도 제어 (삼각형 수·Overdraw·카링) 가 여전히 근底(바닥)**. 칩 벤더 자신도 쉽게 하드웨어 카링 의존을 권하지 않는다 (FPK 는 Early-Z 의존에 비교적 새로운 아키텍처 필요. Adreno 공식은 여전히 front-to-back 정렬 권장).

### 4.4 Early-Z 와 렌더 순서

- 뎁스 테스트가 PS 앞으로 이동. 실패한 플래그먼트는 PS 를 실행하지 않는다. **PS 내에서 뎁스 값을 쓰면 무효화**. 구 하드웨어는 미지원이라 오히려 감속.
- 권장 순서: **Opaque → AlphaTest → Transparent**. AlphaTest 의 그리기 판정은 PS 완료 대기. 구 GPU 는 Early-Z 를 직접 죽이고, 현행 GPU 는 「조기 테스트 후 뎁스 미기록, PS 후 기록백」 이 가능——대가는 동일 픽셀의 후속 프리미티브 차단.
- 모바일에서 deferred 를 대역 절약으로 제대로 하는 길: Vulkan 은 RenderPass 내 SubPass + InputAttachment 로 GBuffer 를 온칩에 두고 1 회 기록백. Metal 은 memoryless storage + storeAction=Don'tCare 로 등가 실현.

## 5. GPU 메트릭 읽기

> 읽는 법: Clocks·대역·cycles 는 모두 **Unity Profiler 가 노출하지 않는** GPU 하드웨어 counter——GPU 벤더의 캡처/트레이스 도구 또는 플랫폼 counter 인터페이스가 필요하다. 입수성은 기기/드라이버 의존. 먼저 대상 기기에서 해당 counter 가 읽히는지 확인하고, 그다음 읽기 논의를 하자.

### 5.1 Clocks 의 정량 예산

- **Clocks = 한 프레임을 렌더링하는 GPU 작업량**. 프레임레이트에 좌우되지 않는다 (프레임 내용이 불변이면 불변).
- **결정 규칙: 프레임당 Clocks × 타깃 프레임레이트 > 기기 GPU 최대 주파수 → 프레임레이트는 반드시 못 미친다**.
- 고주파역 throttling 발열을 피하기 위해, **경험칙: Clocks 를 최대 주파수의 80% 이내로**. 최적화 목표 = Clocks 를 「타깃 프레임레이트를 justo(딱) 유지 가능」 할 때까지 내리기.
- **120fps 예산 예**: 기기 GPU 최대 주파수 902MHz 일 때, 902÷120 ≈ 750 만 cycles/프레임, ×80% ≈ **600 만 cycles/프레임** 예산선. 60fps/30fps 도 동법.

### 5.2 이차원 드릴: 프리미티브와 플래그먼트

- **총 프리미티브 수** ≈ 엔진 측 submission 의 삼각형 총수. **가시 프리미티브 수** = GPU 측 클리핑 후 실제로 셰이딩되는 삼각형 면.
- **가시 프리미티브 점유율은 경험상 ≥50%** (대부분의 모델은 방향 사정으로 약 반면의 삼각형이 카링된다). 점유율이 극히 낮음 = 광면적 모델 (지형/건물) 이 적절히 분할되지 않았다——frustum 에 들어오는 삼각형은 적지만, 전체 데이터가 GPU 프론트엔드로 submission 된다. **과잉 프리미티브 처리는 대역과 전력을 직격——카링은 가급적 프로그램 측에서 완결**.
- **Fragment Shaded = 프레임당 Fragment Shader 총 실행 횟수**. 렌더 해상도로 「화면 수」 환산: 모바일 실측 3500 만–5000 만 ≈ 14–20 전체 화면——넘으면 fill rate 고압역. Overdraw 차트와 함께 특정.

### 5.3 대역 메트릭

- **대역은 프레임레이트를 직접 때리지 않지만, 전력과 발열을 강하게 때린다**. 대역 병목은 GPU 모델 의존, 범용 임계값 없음.
- **벤더별 수집 파라미터가 다르다 → 대역 메트릭은 동일 기기 종(세로) 비교만** (최적화 전후). 기기 가로 비교 불가.
- 대역 높음의 조사 순서: **Mipmap 편익 > 텍스처 압축** (먼저 Mipmap 작동 확인: Non-Base Level 샘플링 점유율이 너무 낮음 = 전 샘플링이 Mip0 직격) → RT 해상도와 포맷이 주범 → 항목별 무효화로 검증.
- 경험적 확보: **30fps 목표는 40 을 그릴 수 있어야 (성능 35% 확보)** 로 throttling 후에도 목표 도달.
- GPU 라이트 대역의 7 구성: MRT, HDR 포맷, 대형 RT 라이트, 프레임당 Clear, 군더더기 Pre-Z, ComputeShader 블록 라이트, 멀티카메라.

### 5.4 렌더링 리소스와 사용률

- 렌더러블 리소스 분석은 「메모리 상주인데 렌더링에 미사용」 인 자원을 들춰낸다 (불투시 renderer, 나쁜 패킹/로드 전략).
- 온도 연동: CPU 와 GPU 칩은 근접——**CPU 부하가 크면 GPU 발열도 견인된다**. GPU 발열 판단은 CPU 부하와 함께 본다.
- RT 관례 상한: **1920×1080 해상도, ~200 만 픽셀, 32-bit**. 넘으면 대역 도둑.

### 5.5 Shader Cycles: 4 분할

총 Cycles 를 **Arithmetic / Interpolator / LoadStore / Texture** 로 분할해 병목 유닛을 빠르게 특정. 고복잡도 용의군: 포스트 이펙트, 대형 지형, 수체, 고상세 캐릭터 모델, 파티클 이펙트. 대처 방향: Texture/LoadStore 높음 → 정밀도 저하·샘플 수 감소·반정밀도 검토. Arithmetic 높음 → 명령과 분기 단순화. Interpolator 높음 → 출력 varying 축소. 수정 후 동일 기준으로 재측정.

## 6. 그림자와 라이팅 비용

### 6.1 비용 구성

- **Shadowmap 은 2 단계**: 라이트 공간에서 뎁스 렌더링 (캐스터 × Shadowmap 해상도 × 캐스케이드 수) → 본 렌더링에서 라이트 공간으로 변환해 뎁스 비교 (샘플 비용 × 리시버 점유율 × PCF 탭 수). 그림자 ≈ 숨은 「씬 재렌더링」. 캐스터 삼각형 수와 Shadowmap 해상도가 2대 승수.
- **캐스케이드 (CSM)**: 캐스케이드 수 많을수록 정확도 상승, DrawCall 과 Shadowmap 메모리는 곱셈 증대. 흔한 실무: 지수 분할 + 수동 비율 블렌드. **Stabilize CSM** (frustum 바운딩 스핀에서 회전 하의 라이트 공간 AABB 산출) 는 기본 온. 대가는 유효 범위 축소와 정확도의 미세 저하. **CSM 캐싱**——원거리 캐스케이드 갱신 빈도를 낮추고 (앞단 몇 단은 프레임마다, 뒷단 몇 단은 순환) 비용을 크게 상각.
- **소프트 그림자**: PCF 는 사전 계산 Poisson 분포 + 픽셀별 회전 노이즈로 범위 확장 (grid 샘플링은 밴딩 결함). PCSS 는 반사가距离로 넓어지고 샘플이 많아 불안정——게임에서는 드물게 사용.
- **선정 경험 (모바일 실측 횡비 결론)**: Close Fit (고해상도·약간의 흔들림) 은 화질 양호하지만 CPU 가 현저 상승하고 불안정. **저해상도 + 블러 1 회 (512² Shadowmap + 저해상 RT 에서 가우스 2 회) 로 아트 기대치 도달——스위트 스폿**. Shadowmap 해상도의 단독 인상은 거의 무의미. 블러는 본질적으로 Blit 1 회 추가——대역에 계상.
- **필터 가능 Shadowmap (VSM/ESM 등)**: 소프트 그림자는 블러 단계의 고정 비용이 있고, 하드 그림자 씬에서는 퇴행하며, 릭과 오버플로 경계가 있다——모바일에서는 PCF 대안으로 권하지 않음. 정적 베이크 그림자는 전처리 블러를 시도해 볼 만함.

### 6.2 Bias 와 정확도

- 3 안: Constant Bias (사면에 잔존 오차). Slope Scaled (θ→90° 에서 발산, clamp 필수). Normal Offset (법선 방향 오프셋, 발산 없음). Unity 는 실제로 Constant + NormalOffset.
- Bias 과대 → Peter Panning (틈샘(누수)). 전제 = 밀폐 모델·앞뒤 올바름·박물 회피.
- 뎁스 RGBA Pack 은 256 이 아니라 255 를 쓴다 (정밀도가 나쁘고 하드웨어 거동이 불일치).

### 6.3 모바일의 저렴한 안

- **그림자 기법 스펙트럼**: blob shadow 쿼드 (극고 비용효율) → 평면 투영 → Shadow Atlas 투영 (라이트와 캐스터 불변이면 프레임마다 재사용 가능) → Shadowmap. 정적 씬은 먼저 Lightmap 베이크 우선.
- **Projector + RT 실시간 그림자** (모바일 게임에서 광범위): RT 는 **R8 포맷** (2048² 에도 단 4MB), AA off, Clamp, DepthBuffer 없음. CommandBuffer.DrawRenderer 가 SetReplacementShader 보다 배칭 양호. 캐스터는 frustum + 가시성의 2 조건으로 카링.
- **PerObject/Modulated Shadow**: 캐릭터별 소형 Shadowmap 1 장으로 자체 그림자 + 지면 투영을 동시에 커버, DstColor Zero 로 블렌드. 단점: 곱셈 틴트는 진짜 오클루전이 아니라 오차 있음, 복수 복사본 겹침 오류, 특정 시점 아티팩트.
- **Contact Shadow**: 화면 공간 단거리 raymarching (0.1–0.5m) 으로 근거리 CSM 정확도 보완 (Shadowmap 정확도는细葉/모발의 자체 그림자에 부적).
- 반투명 그림자 수신: Transparent 는 그림자 경로 스킵 → 자체 shader 가 Shadowmap 을 샘플링해 강제 계산, **겹치는 곳에서 그림자가 진해진다**.
- 그림자 캐스터 카링: ComputeShader/GPU Instancing 으로 그려지는 내용 (나무/풀) 은 엔진이 캐스터 카링을 담당하지 않는다——직접 라이트 공간 AABB 클리핑 구축 (「본체는 frustum 밖인데 투영이 frustum 안에 착지」 의 놓침 주의).

### 6.4 라이팅 측

- 픽셀별 라이팅 비용 ≈ 라이트 수 × 화면 점유율 × 샘플 수. 다중 라이트는 Forward+ / 클러스터, 또는 정점별로 다운그레이드.
- 베이크 경로: Stationary/Mixed 가 정적 그림자와 간접광을 Lightmap/Shadowmask 로 베이크하고, 동적은差分만 그린다. 다품종 그림자 겹침 → 먼저 Shadowmask 베이크, 그다음 동적 중첩.
- PBR 적용성: 주인공/NPC 만 PBR 은 보통 허용 (화면 점유율 작고 체류 짧음). **지형 등 광역 오브젝트의 PBR 은 저사양기에서慎重에**. 저사양 티어는 Blinn-Phong 전면 다운그레이드도 가능.

## 7. 흔한 함정 리스트

**측정의 함정**

1. 멀티스레드 렌더링 빌드에서는 메인 스레드에 RenderLoop Job 밖에 안 찍히고, 실제 submission 시간이 숨는다——**QA/특정은 멀티스레드 미지원 빌드로**.
2. BuildBatch 가 높은 것은 「이전 프레임 Present 대기」 의 통계 어긋남일 수 있어, 이번 프레임 submission 이 느린 것과 다르다.
3. WaitForPresent 가 눈에 띄지 않음 ≠ GPU 유휴. Deep Profiler 는 팽창. Editor 메모리/렌더 데이터 ≠ 실측.
4. Triangle 통계는 이번 프레임 삼각형 수. 멀티패스/듀얼 카메라로 배가——DCC 삼각형 수와 안 맞으면 먼저 여기.

**배칭과 인스턴싱**

5. SRP Batcher 실측 silent failure: CBuffer 에 선언됐으나 Properties 에 없는 Uniform (GLES 특유. Editor 는 compatible 표시).
6. 직렬화 머티리얼 잔존 여분 키워드가 배칭을 끊는다. 클린업 후 비용 ~20% 차이.
7. MaterialPropertyBlock 이 SRP 를 끊음. 멀티패스 shader 한쪽 패스에 instancing 코드 작성 누락. AssetBundle 로드의 Static 플래그 상실.
8. Instancing 순손실: CPU 감소·GPU Present 증가·프레임레이트 하락——대정점 수 씬은 먼저 GPU 측 여유 확인.
9. RenderQueue 조정의 강제 배칭이 Early-Z 를 파괴, 저사양기(저사양 기기)의 Overdraw 를 GPU 로 이전. 거대 메시 수동 머지가 공간 국소성을 깨 CPU 카링 무효화.

**GPU 측**

10. shader 의 _CameraDepthTexture 샘플링이 뎁스 재렌더링을 트리거, DrawCall 배가.
11. R11G11B10 에 알파 채널 없음 → 포스트 체인 알파 상실. 직렬 멀티패스 포스트가 대역을 먹는다.
12. 대역 메트릭은 기기 가로 비교 불가——세로만. Mipmap 무효 (전 샘플링 Mip0) 는 숨은 대역 도둑.
13. HSR/FPK 하드웨어 카링 의존: 용량 만충 flush, Early-Z 무효화, 투명 미지원——씬 복잡도 제어가 여전히 근본.
14. CommandBuffer 가 항상 빠른 것은 아니다: Blit 복사백으로 Present 급증, RT 스러시는 사건 의존——항목별 실측 검증.

**범용 결정 규칙**

15. DC 대·Batches 소·시간 평범 → DC 를 쫓지 말 것.
16. 가시 프리미티브 점유율 < 50% → 대형 모델 분할로 카링 입도 유지.
17. 최적화 전에 구간 (카링/submission/대기/고정 비용) 과 측 (CPU/GPU) 을 특정. 대기 구간이 높다 → 먼저 GPU 메트릭.
18. 모든 임계값은 참조값: 실측에서 「항목별 무효화 검증법」 을 1 회 돌려 자체 baseline 확립.