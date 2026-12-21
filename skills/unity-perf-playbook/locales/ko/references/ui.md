# Unity UI 성능 최적화 플레이북

> 모바일 Unity 프로젝트 대상 플레이북. UGUI / NGUI / FairyGUI 공통의 성능 문제를 다룬다. 모든 threshold는 경험 기반 참조값——채택 전에 프로젝트 타깃 디바이스 티어(고/중/저사양)로 반드시 재검증.

## 1. UI 성능 지표와 참조 threshold

UI 성능에 단일 red line은 없다——측정 기준별 그룹으로 읽는다. 아래 수치는 경험 참조값으로, **프로젝트 디바이스 티어(고/중/저사양) 실측 재검증**을 거쳐야 비로소 프로젝트 기준이 된다.

### 1.1 CPU / DrawCall

| 지표 | 참조값 | 설명 |
|---|---|---|
| UI DrawCall (화면 전환 순간 peak) | < 40 (red line) | 모바일 실측 경험치 |
| UI DrawCall (단일 화면 steady 목표) | 20–30 | 30 이내면 보통 UI 렌더링이 3ms 내 수렴 |
| 씬 전체 DrawCall | 0–200 참조용 (저사양 주 범위 0–150) | bottleneck 종류와 강하게 상관, 안전값 아님 |
| UI CPU 시간 (SendWillRenderCanvases + BuildBatch 등) | 0–5ms 권장 | 모바일 실측 범위. 저사양은 별도 상한 필요 |
| UI Culling 점유율 | 10%–20% | 비정상적으로 높음 → UI 계층 깊이와 요소 총수 확인 |

**DC 측정 노트**: 도구 간 비교는 Frame Debugger / 엔진 Batch 통계를 우선. Unity Profiler의 DrawCall 카운트는 glDrawElements 호출수에 근사하며 Batch 기준으로 직접 환산 불가. 초과 DrawCall 특정 시 CanvasBatchIntermediateRenderer.RenderSubBatch의 분할 양상을 볼 것.

### 1.2 메모리 규모

| 지표 | 참조값 | 설명 |
|---|---|---|
| UGUI heap 메모리 (UI 모듈) | ≤ 3MB | 모바일 실측 정상 샘플 ~1.3MB 규모 |
| NGUI heap 메모리 | 합계 ≤ 30MB (20MB 목표) | 시험 기간 누적 할당 기준. NGUI mesh buffer는 원래 크다——한 단계 정도 완화 |
| 폰트 텍스처 메모리 | < 10MB | 반례: 중국어 폰트 2 세트 각 +50MB. 아트 문자/임팩트 문자 전용 폰트 아틀라스 회피 |

### 1.3 구조 앵커

- Canvas당 정점수: **< 1000은 분할 불요** (일반 기능 패널급); **2000+는 분할 요** (복잡한 다중 페이지 패널급). 프로젝트의 Typical 패널로 실측 보정.
- 텍스트 요소당 정점: **> 300이면 dynamic batching 단절** (Outline/Shadow가 정점 배증. 실측 2→7 DC 악화 사례).

**판독 원칙**: 모든 threshold는 "특정 → Profiler 확인 → 프레임급 귀속"의 출발점일 뿐, 최종 판정은 타깃 실측으로 돌아간다.

## 2. Rebuild 메커니즘: Rebuild와 dirty flag

UGUI rebuild 비용은 관찰 기준도 대처도 다른 2 단계로 나뉜다:

- **Rebuild 단계** (`Canvas.SendWillRenderCanvases`): UI 요소 단위. Color, 폭/높이, Alpha, Enable, scale 변경이 모두 트리거되며, 모든 Canvas 요소의 Transform 상태도 부수 효과로 리프레시. **순수 이동은 SendWill을 트리거하지 않는다.**
- **Rebatch 단계** (`Canvas.BuildBatch`): Canvas 단위. **모든 요소 변화(위치 이동 포함)**가 Canvas 전체 mesh 재병합을 트리거하며, 서브스레 시대엔 SortJob/GeometryJob이 동반된다.

특정법: Profiler에서 Canvas.BuildBatch를 선택하면 오른쪽에 그 프레임에 Rebatch된 Canvas 목록이 보지만 *원인*은 보이지 않는다——정적/동적 분리로 범위를 좁힌다.

### 핵심 개념

1. **Mesh update ≠ mesh rebuild**: 단일 요소의 정점 속성 재작성은 저렴하다. Canvas 전체 mesh 재병합은 비싸다.
2. **완전 정적인 UI도 매 프레임 DrawCall을 submission한다**——DC는 submission 기준이지 "변화 시에만 발생"이 아니다. 이것이 정적/동적 분리의 이론 기반.
3. **Rebuild 비용은 비선형**: Panel 내부 mesh가 커질수록 rebuild 시간이 초선형으로 상승——Canvas당 요소 규모의 제어가 첫 레버.
4. **서브스레 rebuild 대기 서명**: `PutGeometryJobFence` + `WaitingForJob`이 쌍으로 나타나고 시간 높음 → UI가 서브스레 rebuild 대기 (Android에서 더 두드러짐). 쌍 점유율 > 80%면 대체로 UGUI rebuild 귀속 가능.

### 흔한 dirty flag 함정

- **Animator 구동의 RectTransform.Scale는 대입으로 dirty**: 매 프레임 SendWill 트리거. Scale=0식 "가짜 숨김"은 rebuild를 아끼지 못하고 오히려 비싸다 (§4 참조)——유일한 출구는 Animator 또는 GameObject 전체 정지.
- **동일값 재작성**: 매 프레임 같은 Color/값을 컴포넌트에 재작성해도 dirty flag 경로를 탄다——먼저 중복 update 제거.
- **ScrollRect.LateUpdate**가 EnsureLayoutHasRebuilt를 경유해 SendWill을 조기 트리거——스크롤 화면 rebuild가 높을 때 먼저 여기.

### NGUI 대응

NGUI는 4개 함수가 rebuild를 담당: `UIPanel.LateUpdate` (상태 갱신 + mesh rebuild + DC 병합, 주역), `UICamera.Update` (클릭 감지 시), `UIRect.Update` (앵커 OnUpdate 모드), `UIRect.Start` (인스턴스화 시). **CreateVBO 시간 높음 = NGUI rebuild 신호**. 비 UI TextMesh rebuild도 CreateVBO에 appearance된다.

## 3. Canvas 분할과 정적/동적 분리

정적/동적 분리는 UGUI 최적화의 제1법칙 (전제: Unity 5.2+). 다만 먼저 무엇을 관장하고 무엇을 안 관장하는지 명확히 하자.

### 분할이 관장하는 것: BuildBatch이지 Rebuild가 아니다

- 정적/동적 분리의 표적은 **BuildBatch (Rebatch 단계)**: 동적 요소가 변할 때 같은 Canvas의 요소만 mesh를 재병합——동적 요소를 격리하면 폭발 반경이 축소된다.
- **SendWillRenderCanvases 내부의 UV/레이아웃 재계산은 분할로 구제되지 않는다**——갱신 빈도 제어만 유효 (스로틀링, 중복 write 제거).
- **Mesh 비선형성**: 단일 Canvas 내 mesh가 커질수록 rebuild 시간이 초선형 상승——Canvas당 요소 규모 제어가 분할의 제1동기 (앵커 §1.3: 정점 < 1000 분할 불요, 2000+ 분할).

### 분할 원칙

- Batch는 Canvas 단위, material + 렌더 순으로 재정렬. 복잡한 화면 (다중 탭, 다중 서브패널)은 자체 Canvas.
- **갱신 빈도로 한 번 더 분할**: 고빈도 요소 (카운트다운, HP 바, 애니메이션 구동 부품)를 독립 Canvas로——정적 요소를 끌어들이지 않게.
- **과도 세분화 금지**: 과분할 → DC 상승 + Canvas 횡단 occlusion 관리 난화. 미세 동적 요소가 많을 때의 최종해는 빈번한 shader 구동 UI (GPU/정점측 연대와 CPU rebuild의 교환——항상 이득은 아니며, 먼저 bottleneck이 rebuild측인지 확인).
- 분할은 필요한 요소만 범위. 3D 오브젝트와 UI 레이어가 교차할 때 `Image.sortingOrder`가 UGUI 배칭에 덮어써지는 점에 주의——Canvas를 분할하고 Canvas측에 sortingOrder를 설정.

### 동적 요소의 폭발 반경 특정

- 정적/동적 혼재 시, 어느 한 동적 요소의 변화 → Canvas 전체 Rebatch.
- Profiler에서 `Canvas.BuildBatch`를 선택해 그 프레임의 Rebatch Canvas 목록 확인. SceneView 와이어프레임 모드 + Profiler UI 패널을 결합해 Canvas별·Batch별 정점수를 확인하고 Canvas 단위로 범위를 좁힌다.

### 정점 컬러 vs TintColor (고빈도 recolor의 트레이드오페어)

| Recolor 방식 | Rebuild 비용 | DrawCall 비용 |
|---|---|---|
| `Image.color` (정점 컬러) | Rebuild 트리거 | 추가 DC 없음 |
| `Material` Tint Color | Rebuild 없음 | material당 +1 DC |

고빈도 변화 → 정점 컬러. 저빈도 대형 아이콘은 Tint 가능.

### 부속 세부

- `EventSystem.Update` 비용 = 이벤트 트리거 + 이벤트 감지 2 부분. 감지는 자식 Canvas에 전용 GraphicRaycaster를 붙여 raycast 탐색을 좁히고, 비조작 요소는 Raycast Target을 클리어.
- ScrollRect + Pixel Perfect 동시 온 → OnDimensionChanged가 SendWill을 상시 고값으로 (§7 상세).
- 정적/동적 분리 5법칙: Unity ≥ 5.2 / 정적을 별도 Canvas로 + 갱신 빈도별 추가 분할 / Canvas당 요소수 엄격 제어 / RectMask2D 우선 / 텍스처 타이트.

## 4. 표시/숨김 전략 스펙트럼

화면/요소를 숨기는 무료 설정은 없다——최저부터 완전까지 스펙트럼: **SetActive → 화면 밖 이동 → Canvas 무효화 → Layer/Culling Mask 숨김 → 전용 Canvas + Culling Layer 풀 스킴**. 전환 빈도와 요소 규모로 티어를 고른다.

| 티어 | 방식 | 설명 |
|---|---|---|
| 최저 (환상) | `SetActive(false)` | 숨길 때: 전 자식 OnDisable + 동일 프레임 rebuild 체인. 보일 때: 체인 역주행——"숨기느니 싸다"는 환상 |
| 화면 밖 이동 | RectTransform을 viewport 밖으로 | 이동은 SendWill을 트리거하지 않으나 Rebatch는 한다. 게다가 **DC가 안 내려갈 수 있다**——CPU는 계속 submission, GPU측은 차별 없음 |
| Canvas 무효화 | Canvas 렌더링 정지 | 렌더링은 아끼지만 Profiler에서 안 보이고, 정점은 공유 mesh에 계속 잡힘——**메모리는 장부에 남는다** |
| Layer 숨김 | Culling Mask 전환 | 전용 Canvas와 결합해야 비로소 유효 |
| 풀 스킴 | 전용 Canvas + Culling Layer 숨김 + GraphicRaycaster 정지 + Animator/Tween 명시 정지 | 숨김 후 SendWill/BuildBatch가 실제로 하락 |

### Scale=0 반례

"Scale 0으로 숨기기"는 통하지 않는다: 정점 소거 → 재표시 시 블록 전체 rebuild로 항상 표시보다 비싸다. 게다가 Scale이 Animator 구동이면 대입이 매 프레임 dirty → SendWill 매 프레임으로 더욱 악화. 유일한 출구는 Animator 또는 GameObject 전체 정지.

### 판정 기준

- 숨김 전략이 맞았는지 확인: 전환 후 `SendWillRenderCanvases` / `BuildBatch` 하락을 볼 것.
- 풀링 UI는 실제로 SetActive 숨김 또는 Layer 전환해야 부하를 낮춘다. Canvas 무효화만으로는 메모리가 안 아껴진다.
- 화면 밖 이동은 고빈도 전환 소수 화면에만 적합 (상시 비용은 남는다).

### NGUI측 차이

- Panel은 NGUI의 rebuild 단위: 단독 UIPanel 이동은 rebuild하지 않으므로 "이동으로 숨기기"가 성립.
- 숨김은 UIPanel 단위 (자식 요소 Layer는 런타임에 Panel에 강제 추종)로, 화면 밖 이동과 결합해 "Panel Layer 교체"가 된다.
- 다만 `UIPanel.LateUpdate`의 상시 비용은 남는다——역시 고빈도 전환 화면만.

## 5. 아틀라스와 텍스처 포맷

### SpritePacker의 껍질 메커니즘

- **Sprite는 껍질, 아틀라스가 패키지에 들어간다**: 같은 Packing Tag를 참조하는 Sprite를 가진 AssetBundle 2개 → 각각 자기 아틀라스를 build (AB 중복화의 주원인 중 하나). 중복화 방지 규칙: 같은 Packing Tag의 소스 텍스처는 같은 AB 이름으로.
- 같은 Packing Tag의 sprite끼리만 pack된다. Packer Mode가 병합 시점을 결정 (pack 시 병합 / Editor 런타임 병합).
- **Include in Build semantics**: 체크하면 아틀라스가 앱 패키지로 (AB가 아니라). 아틀라스가 이미 AB 관리이면 **체크 금지**——그렇지 않으면 asset이 이중 존재.
- SpriteAtlas late bind: Include in Build 체크는 수동 bind를 제거하지만 Bundle 중복화 문제와 짝을 이룬다. `atlasRequested` 콜백으로 비동기 bind 가능.
- 소수 sprite만 쓰는 화면은 단독 텍스처 직접 사용 가능 (아틀라스 불요). 다수 sprite가 화면을 공유할 때만 관례로 분할.

### 분할과 크기 관례

1. 아틀라스는 정사각형 + 2의 거듭제곱 크기 필수 (PVRTC 하드 요건, 아래 참조).
2. ETC2와 ETC1 혼재 금지 (혼재 시 투명/불투명으로 포맷 2종 공존).
3. 이미지 naming 표준화. 기획이 설정표로 아틀라스 귀속을 배정해 아티스트가 신경 쓰지 않게.
4. 상주 아틀라스 + 기능별 아틀라스 계층. 화면은 아틀라스 참조 index 보관. 사용 범위 제한.
5. 크기 티어: 상주 범용 2048/4096. 기능별 ≤ 1024. 1024가 3장 차면 2048으로 승격.
6. 소형 sprite의 동적 아틀라스 투입 cost-performance: DC 20+를 없애야 본전. 10 미만은 무리 (10–20은 판단 그레이존).
7. MeshType: **Full Rect** (Tight의 외곽선 검출이 추가 메모리를 부를 수 있음). Clamp 샘플링 + 아틀라스 가장자리의 투명 패딩 픽셀로 bleed 방지.

### 텍스처 포맷 결정 체인

- **iOS PVRTC**: 정사각형 + 2 거듭제곱 필수. 투명 왜곡 불량은 디코드측 문제 → Alpha 채널 분할 가능 (런타임에 독립 alpha 아틀라스 로드, 또는 pack 전처리로 Sprite.alphaTexture 기록——후자는 플랫폼 횡단 정합으로 권장). PVRTC RGB와 RGBA는 메모리 동일——채널 분할은 디코드 품질과 왜곡의 교환. 양측을 "왜곡 vs 메모리"로 계상.
- **Android**: ETC1에 alpha 없음. 투명 이미지는 2×ETC1 (RGB + Alpha 분리) ≈ RGBA32의 1/4. 디바이스에 ETC2 없으면 RGBA32 폴백 (~4배). ASTC는 GLES 3.2 필수, 구형은 ETC2 폴백.
- **Dither565 다운스케일**: Floyd–Steinberg 오차 확산으로 32bit → RGB565, 거의 시인 불가한 왜곡. 파이프라인은 file-name 규칙으로 트리거되는 후처리이며, **naming 누락 = 조용히 skip**. 마지막에 RGB565 압축.
- **검증 기준**: 압축 미리보기 패널의 최종 포맷 표기를 신뢰 (import settings 아님). Unity 버전별 압축 툴체인에 폴백 함정 존재.
- 비트맵 폰트 AB가 Atlas를 참조하면 중복화——AssetBundleName 명시 설정으로 시정.

## 6. 텍스트와 폰트

텍스트는 UI 3대 hotspot 중 하나 (CPU·GC·메모리 각 1 비용).

### GC: 인스턴스화 체인과 리프레시 체인

- **OnEnable mesh 배열**: Text를 포함한 Prefab 인스턴스화는 흔히 텍스트 mesh 배열 할당으로 GC를 spike——고빈도 생성은 풀 / SetActive 재사용으로 Instantiate 회피.
- **Zero-GC 리프레시 체인**: 할당원 3종 = 문자열 연결 / 수→문자열 / 포맷 boxing. TMP의 `SetText(StringBuilder / char[] / 수치 오버로드)`로 문자열을 우회하고, 포맷팅 로직을 재구성해 재사용 버퍼에 직접 기록. 주의: **Editor가 디버그 코드 블록의 할당을 흔히 남긴다**——zero-GC는 실측(실기)으로 판정.
- 리프레시 원칙: 표시값이 실제로 변할 때만 갱신——먼저 동일값 중복 write-back 제거.

### 메모리: FontTexture 팽창

- 단일 텍스트 mesh 캐시 > 2s (`Font.CacheFontForText`) = FontTexture 팽창 진행 중.
- 폰트 세트 다수 + 넓은 글리프 커버 → 폰트 텍스처 팽창. 중국어 폰트 2세트 +50MB 각이 실측 반례, 목표 < 10MB (§1.2 참조). 아트/임팩트 문자 전용 폰트 아틀라스 회피——베이크된 이미지 우선.
- NGUI 폰트 손상 2 원인: 한 번에 너무 많은 문자 전개 (처음부터 큰 FontTexture), 멀티스레드 렌더링과의 충돌.

### 정점과 이펙트

- **단일 텍스트 요소 300 정점 초과 시 dynamic batching 단절**. Outline/Shadow는 정점 배증 (실측 2→7 DC 악화).
- 외곽선 다운그레이드 4단계: 필요성 확인 → 베이크된 외곽선의 정적 폰트로 → 갱신 빈도 저하 → 저사양에선 Shadow로 교체.
- **TMP 배리언트 유실**: 빌드에서 외곽선/그림자 누락은 uncollected shader_feature keyword가 보통 원인——Always Included Shaders에 추가 또는 IPreprocessShaders로 수집.
- 굵은 글자의 진실: dynamic font의 bold = 누락 글리프의 늘어난 재현. 진짜 bold는 bold 웨이트 동봉이 필요.
- 흐림 2 원인: 정렬 안 된 픽셀/텍스처 스케일링, Canvas Scaler의 전체 스케일링이 dynamic font에 비정수 샘플링 강제.

### 이미지 텍스트와 HUD 텍스트

- 대형 타이틀/임팩트 문자 규모 → **이미지 텍스트**: 언어/콘텐츠별로 이미지 렌더, 언어별 Texture로 배리언트 로드. 설계 관례상 이미지 텍스트는 아틀라스 밖.
- World-space TextMesh 이름은 이름당 1 DC를 소비 → 화면 좌표를 계산해 HUD Canvas에 모아 통합 렌더링.

## 7. ScrollRect와 가상 리스트

### Jank 3 원천

1. **단일 프레임 내 이동 요소 다수** → Canvas 전체 Rebatch.
2. **Pixel Perfect** → OnDimensionChanged가 SendWill을 상시 고값으로.
3. **Mask** → 요소당 stencil DC (RectMask2D로, §8 참조).

### 재사용 (가상 리스트) 요점

- 정확한 cell sizing이 핵심: ContentSizeFitter/LayoutElement는 padding 포함 필수——부정확한 크기는 jitter / jump 유발.
- 가시 영역 + 버퍼 threshold로 entry 추가/제거. **머리 삽입/제거 후에는 content.anchoredPosition을 보정해 jump 방지**.
- 오브젝트 풀 + 재사용 시 index 콜백으로 데이터/선택 상태 리프레시. 극단 시 추가/제거 후 `Canvas.ForceUpdateCanvases()` 호출.
- Canvas rebuild 도중에 요소 프로퍼티를 바꾸지 않는다.
- 재시험 지점: 첫 open 시간, 연속 스크롤 중 frame-time p95, 프레임당 할당. 빠른 스크롤 백, 탭 선택, 동적 삽입/제거 하의 위치 안정성.

### 시간 앵커

Cell이 Animator 애니메이션을 가질 때, **스크롤 상태와 idle 상태는 별개의 장부**: 스크롤 중 `Animators.Update` ~1.9ms + `SendWillRenderCanvases` ~1.6ms 대 idle 0.3ms / < 0.05ms——수 배 차이. 이 앵커로 먼저 "스크롤 중 jank"와 "상시 jank"를 구분. Animator 구동 cell은 CPU 여유가 있는 경우에만 적합——state machine을 단순하게.

### 해법 스펙트럼

- 기본 LoopScrollRect식 패치: ScrollRect를 복제해 루프 재사용으로 패치.
- 컴포넌트형 솔루션 (FancyScrollView 계열 라이브러리): Cells가 content/position 갱신 단계를 제공, Scroller가 총수와 값 조회를 구동, Loop·스냅 대응.
- NGUI 루프리스트 함정: selectedIndex 기반 위치 특정 의존 금지 (모듈 정렬 어긋남).
- overhead-name류 고빈도 소형 리스트 3수: Outline/Effect 정점 팽창 제거 → Canvas 그룹 분할 → 이동 거리 threshold로 update 스로틀링.

## 8. Mask와 클리핑

Mask에는 3개의 장부: **DC** (2 패스 stencil), **rebuild** (클리핑 영역 변화의 파급), **구현** (실제 Mask / RectMask2D / 형상 위장 / Shader).

### RectMask2D 우선

RectMask2D의 Mask 우위는 장면을 넘어가는 총의 (정적/동적 분리 법칙, ScrollRect 최적화, 스크롤 리스트 조언에 재등장): stencil 없이 DC도 rebuild도 저렴. 트레이드오프:

- Mask는 마스크 하위 전 요소의 DC에 타격. 요소가 많으면 rebuild 영향도 큼——화면 형태로 선택.
- RectMask2D는 직사각형 클리핑만. 원 등 정형 → **Filled/다각형 위장**으로 근사 (정점 다수, 정적 Panel 내부에 둘 것).
- RectMask2D 하의 커스텀 UI Shader는 자동 클리핑되지 않음——`UnityGet2DClipping` 수동 추가.

### 반전 마스크

"마스크 영역 밖이 보임"——2법: UI-Default.shader를 복사해 Stencil의 `Comp`를 `NotEqual`로. 또는 Image 서브클래스를 파생해 `GetModifiedMaterial`을 override하고 CompareFunction을 NotEqual로.

### 파티클 위 UI

3법: 프레임 시퀀스 순수 UI화 / RenderTexture + 카메라 렌더링 / stencil Shader + SortingLayer.

### material 함정

- Mask 안 Image에 커스텀 material을 직접 대입하면 Mask의 material로 덮어써짐——material 방식은 stencil 기법과 맞물려야 함.
- 투명 블렌드 + Clamp 샘플링 + 아틀라스 가장자리 투명 패딩으로 bleed 방지.

## 9. FairyGUI / NGUI: 요점과 트러블슈팅

### FairyGUI

위치: "동적 post-최적화"——런타임 자동 배칭 (에디터에서 자유 레이아웃 → 런타임 재정렬). UGUI의 "High authoring 규율, 최적화 없으면 난리"와 상호보완.

- **선정 기준**: 내장 렌더 파이프라인이면 둘 다 작동. FairyGUI는 개발/리팩터 효율이 높음 (UI 리팩터가 잦으면 명확한 우위). **URP에서 UI 최적화 전담 팀이 없으면 UGUI 선택**——SRP 배칭 정렬 규칙이 dynamic batching과 달라 튜닝 어려움. 배칭 안되면 UGUI보다 나쁠 수도. 비용: 에디터 1개 추가, 컴포넌트가 MonoBehaviour가 아님 (디버깅이 한 단계 간접), 내장 캐시가 "메모리 leak 환상"을 만들 수 있음.
- **Rebatch 재트리거 표면** (FairyBatching 무효화 리스트): 자식 노드 추가/제거, 가시성, blend 모드 변화, Image의 Texture 교체, 애니메이션 재생, 클리핑/마스크, draw 모드 등——배칭 이상 시 먼저 이 리스트를 걷는다.
- **트러블슈팅 체인**: 이미지 + 텍스트 배칭 실패 → 먼저 에디터 단계 확인 (placeholder/region spec 잔존) → 이펙트 교차는 Known unsolvable 케이스 → Frame Debugger가 "300 정점 초과, dynamic batching 없음" 힌트 → Shadow/Outline 정점 배증 확인. 전 효과 필요하면 수용.
- 함정: 루프리스트는 selectedIndex 금지 (모듈 어긋남). 모든 Image의 COLOR_FILTER가 신규 material 생성으로 배칭 파괴. 레이어드 배칭은 타이틀/배경/아이콘을 동기화된 다중 List 스크롤로 분할하고 touch는 한 레이어만 수신.

### NGUI

- **4 함수 rebuild 분담**: §2 "NGUI 대응" 참조——주역은 `UIPanel.LateUpdate`. `Mesh.CreateVBO` 시간 높음 = rebuild 신호 (비 UI TextMesh rebuild도 여기 등장).
- **DC는 Panel 단위**: 같은 Atlas의 sprite도 다른 Panel에서는 병합 안 됨. Panel mesh 팽창은 rebuild 비용을 비선형 상승——Panel 그룹핑이 첫 레버.
- **Heap 삭감 방향**: vertex buffer 풀링, 동적 IndexBuffer에 unmanaged list, List.capacity 사전 할당. 실측 heap 23.5MB → 9.7MB 규모로 하락.
- **멀티 레졸루션**: UIRoot Scaling Style + anchor + 크롭 여백 있는 배경 이미지. 뒤틀린 UI 3 대책 = Flexible 스케일링, 타깃 해상도 기준 sprite sizing, Mipmaps.
- **에디터 환상**: Editor Profiler의 UICamera GC (MissingComponent 프록시 할당)는 실기에 존재하지 않음——Editor vs 실기 고전 샘플.
- Safe-area 대응 (노치): RectTransform anchor 조정 + 네이티브 SafeArea 리딩 우선. 카메라 ViewPort 교체나 Tween/전환의 전체 스케일링에는 함정 존재.

## 10. 3D UI와 Shader 구동 UI: 정적/동적 분리의 엔드게임

미세 동적 요소를 Canvas로 계속 분할하면 마침내 역효과 (DC 상승 + Canvas 횡단 occlusion 관리 난화)——엔드게임은 고빈도 애니메이션을 "UI mesh + rebuild"에서 **material/shader 구동**으로 갈아타는 것, GPU·정점측 연대와 CPU rebuild를 교환. 먼저 bottleneck이 rebuild측인지 확인 (§3에서 플래그).

- **미니맵 Mask → RawImage + UV offset**: viewport 이동은 vertex shader 내 UV offset으로 (zero rebuild). 프레임을 같은 material로 병합하면 DC 추가 절약.
- **회전 애니메이션 → 회전 행렬 vs UV**: `_Time.y`에 fmod로 정밀도 드리프트 방지. worldPosition이 Canvas-local임에 주의 (중심은 ScreenPointToLocalPointInRectangle로 계산).
- **프로그레스 바 → PS alpha 컷아웃**: 바/링 (atan2)을 macro로 전환. Clamp 샘플링 + 투명 가장자리 패딩으로 bleed 방지.
- **부수 비용**: shader 구동 UI는 자체 렌더 경로를 걸으며 UGUI 배칭 시스템에서 별도 계상. `mesh.uv2 = null` 등 vertex 채널 사용은 Batch수에 직접 영향 (§11 함정 리스트 참조). RectMask2D 하 커스텀 Shader는 2DClipping 추가 필요.
- **판독**: 전후에 "rebuild 시간 + DC" 쌍 기록——이득은 SendWill/BuildBatch 하락 + GPU 소폭 상승으로 나타나야 함. GPU가 눈에 띄게 오르면 화면 피복 폭주——분할 단위와 피복을 제어.

## 11. 흔한 오해 체크리스트

"증상 → 근본 원인" 쿼릭 검색:

**Rebuild / CPU**

- Canvas 안에 정적·동적 혼재: 애니메이션 하나가 대형 rebuild 소환 → 갱신 빈도로 Canvas 분할.
- 매 프레임 동일 Color/값 재작성 → dirty flag 공회전. 먼저 중복 update 제거.
- Animator가 RectTransform.Scale 구동: 대입이 dirty, SendWill 매 프레임.
- ScrollRect + Pixel Perfect: SendWill 상시 고값. 우선 Pixel Perfect 무효화.
- `PutGeometryJobFence` + `WaitingForJob` 쌍 고값: UI가 서브스레 rebuild 대기 (Android에서 두드러짐)——UGUI rebuild 귀속.
- SendWill만 보고 BuildBatch 미확인: 측정 기준 불명확 = 대처 방향 (분할 vs 스로틀링) 오답.

**표시/숨김**

- Scale=0으로 숨김: 복원 시 블록 전체 rebuild가 더 비싸다.
- 화면 밖 이동으로 DC 하락 착각: CPU는 계속 submission, DC는 안 내려감.
- Canvas 무효화로 메모리 절약 착각: 정점은 공유 mesh에 계속 잡힘.
- SetActive 풀 체인: OnEnable + 동일 프레임 rebuild 체인——"숨기느니 싸다"는 환상.

**DrawCall / 배칭**

- 텍스트 요소 300 정점 초과로 dynamic batching 단절. Outline/Shadow가 정점 배증.
- `Image.sortingOrder`가 배칭에 덮어써짐——layer는 Canvas측에 설정.
- 고빈도 recolor의 Material Tint: material당 +1 DC——정점 컬러로.
- Mask 안 Image의 커스텀 material이 조용히 실패. RectMask2D 하 커스텀 Shader의 2DClipping 누락.
- FairyGUI 전 Image COLOR_FILTER가 신규 material 생성.
- Shader화 실험에서 `mesh.uv2 = null`이 Batch를 1 개 줄임——vertex 채널 사용 확인.

**아틀라스 / 메모리**

- 같은 Tag Sprite를 참조하는 AB 2개 → 아틀라스 중복 중복화.
- AB 관리 아틀라스에 Include in Build까지 체크 → asset 이중.
- ETC2와 ETC1 혼재 → 포맷 2종 공존. Dither naming 누락 → 조용히 미처리.
- 상주 아틀라스 AB의 잦은 Load/Unload → 고아 asset 2부.
- UI 메모리 미해제 5 체크: 미해결 참조 체인 (Destroyed 카운트 상시 상승은 early warning) / 잘못된 HideFlags / 아틀라스 AB 완전 미unload / RenderTexture 미Released / 고빈도 byte[] 할당의 파편화.
- 중국어 폰트 2세트 +50MB 각: 폰트 텍스처 세트 무관리.

**리스트 / 텍스트**

- 가상 리스트 머리 삽입/제거 시 anchoredPosition 보정 누락 → jump.
- NGUI/루프리스트 selectedIndex 위치 특정 → 모듈 정렬 어긋남.
- Text 포함 Prefab 고빈도 Instantiate → mesh-array GC spike. 재사용으로.
- TMP 빌드 시 외곽선/그림자 유실 → uncollected shader_feature keyword.
- Zero-GC가 Editor에서만 실패 → 먼저 디버그 코드 블록 잔존 확인.
