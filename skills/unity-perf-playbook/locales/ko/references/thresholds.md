# Unity 성능 threshold 퀵 레퍼런스 (범용 경험치)

> **사용 규칙**: 모든 항목은 **경험 기반 참조값이며, 프로젝트의 사실이 아니다**——인용 전에, 현재 프로젝트의 타깃 디바이스 티어·품질 티어·Unity 버전으로 반드시 재검증하고, profiling.md의 자체 측정 baseline 플로우에 따라 타깃 기기로 자체 baseline을 확립할 것. "성질" 열은 각 threshold의 성격을 분류: 모바일 실측 / 업계 벤치마크 / 리포트 수치 / 공학 실무 / 결정 규칙.

## 1. 렌더링 CPU측

최적화 대책은 rendering.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| DrawCall/Batch | ≤250 | 미기재 | 업계 권장 threshold | 저사양기 DC 주범위 수치와 함께 티어 판정 |
| DC 주범위 (씬 포함) | [0, 150] | 저사양기 | 모바일 실측 | 리포트의 주범위를 읽고, peak가 아님 |
| 총 DC (씬 포함) | [0, 200] 참조만, 안전값 아님 | 미기재 | 실측 참조 | bottleneck 종류와 상관, 절대값 아님 |
| 씬 삼각형 peak | < 10 만 (합격률 35.6–55.2%뿐) | 미기재 | 업계 벤치마크 | 낮은 합격률 = "흔히 놓치는 항목" |
| Culling 시간 점유율 | 10%–20% 내로 수렴 | 미기재 | 공학 실무 | 비정상적으로 높음 → 계층/요소 수 확인 |
| CullingGroup 감시 overhead | 4000 인스턴스 ≈ 2ms | 중위급 기기 | 모바일 실측 | 인스턴스 수 선형 외삽은 실측 필요 |
| 스킨 메시 삼각형 수 | < 1500 삼각형 | 미기재 | 공학 실무 | 애니메이션 스키닝 코스트와 연동 |
| MOBA급 SkinnedMesh 수 | 90–110이 경계 | 미기재 | 실측 참조 | 장르 특화, MOBA급만 참조 |
| 파티클 렌더링 시간 | < 3ms; 스킬당 ≤10 DC | 미기재 | 모바일 실측 | particle system 수 threshold는 §2 |
| 정적 배칭 정점 상한 | 65535 (초과 시 분할) | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 32-bit 인덱스는 별도 |
| Splats 레이어 수 (지형) | < 3 | 미기재 | 공학 실무 | 미기재 |
| GPU Instancing UBO 상한 | 16KB → 128 인스턴스 | 중위급 기기 | 모바일 실측 | UBO 사이즈는 기기 의존 |
| dPVS 가시성 런타임 코스트 | 2–3ms로 불안정 | 미기재 | 실측 참조 | 미기재 |
| 투명/불투명 렌더링 시간 | 투명 1–6ms; 불투명 2.7–4.4ms | 미기재 | 모바일 실측 | 투명은 변동 큼, Overdraw와 연동 |
| ShadowMap/포스트 이펙트 시간 점유율 | 그림자 ≈ 렌더링의 7%, 포스트 13% | 미기재 | 리포트 수치 | 점유율 기준 수치 |
| Shader.Parse 단일 청크 peak | 200ms+ | 미기재 | 모바일 실측 | 복수 소스가 규모로 일치 |
| Shader.Parse 단일 호출 | 22.5–56.5ms | 업계 벤치마크 (2018) | 업계 벤치마크 | 연도 벤치마크, 현행 버전으로 재검증 |
| FixedUpdate.PhysicsFixedUpdate 호출 | 프레임당 1–3 회 권장; 1 프레임 17 회 = default 캐치업 상한 | 미기재 | 리포트 수치 | 프로젝트가 hitch/stutter될수록 물리 호출이 늘어난다——물리 시간은 결과이지 원인이 아님 |

## 2. 렌더링 GPU측

최적화 대책은 rendering.md 참조. 리포트 판독 규칙은 §8과 profiling.md.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| Overdraw (fill 배율) | 평균 fill 배율 >3 주의 (스카이박스 있으면 4까지 허용); 단일 프레임 >5는 중대 | 미기재 | 모바일 실측 | 리포트 수치는 다음 행 |
| Overdraw | ≤ 5 | 미기재 | 리포트 수치 | 동계통·위 행과 다른 기준 |
| GPU Bound 판정 | GPU Clocks × 목표 프레임레이트 ≥ GPU 최대 주파수 × 80% → GPU Bound로 판정 | 미기재 | 결정 규칙 | 높은 CPU 압력은 GPU 압력을 숨김. 대기 marker 없음 ≠ 압력 없음 |
| GPU cycles 예산 | 정격 주파수 × 목표 프레임레이트 = 이론 상한, 더 ×80%가 서멀 예산 (예: Mali-G76 720MHz@30fps = 24M cycles/프레임 상한, 열대처 ×80%; 902MHz@120fps ≈ 7.5M → ×80% ≈ 6M cycles/프레임) | 모바일 기기 (정격 주파수 유지 불가) | 결정 규칙 | Clocks는 기기/아키텍처 간 비교 불가. 티어마다 표준 테스트기 1 대 고정 |
| Fragment Shaded 판독 | 3500만–5000만/프레임 ÷ 250만 픽셀 (1080×2400) ≈ 14–20 화면 → 중복 draw와 fullscreen pass 확인 | 미기재 | 결정 규칙 | 실제 해상도로 화면 수 환산 |
| 업스케일링 활성 시 화면 수 환산 | 출력 해상도가 아닌 렌더 해상도로 환산. 재구성 pass + history RT 대역은 별도 계상하고, 출력 픽셀로 평가하지 않음 | 미기재 | 결정 규칙 | 선정과 상호작용은 rendering.md §3.4 |
| Read Stall / Write Stall | 각 < 5% | 미기재 | 리포트 수치 | Read 높음 → 대역 압력. Write 높음 → 메시 축소/framebuffer 제어 |
| Particle system 수 peak | ≤ 600 (저사양) / ≤ 1000 (중고급) | 미기재 | 업계 벤치마크 (리포트 수치도 동값) | 동일 화면 particle 수는 §4의 particle 행 |
| Playing particle systems (프레임 peak) | ≤ 50 (중저사양, Active 기준) | 미기재 | 리포트 수치 | "파티클 렌더링 <3ms"와 병독 |
| 가시 프라미티브 점유율 | 3D 씬은 이상 ≥50% (대부분의 모델은 방향의 탓에 절반가량이 카링됨). 크게 낮으면 지형/건물 대형 메시 미분할 | 미기재 | 결정 규칙 | 미기재 |
| RT spec 관례 상한 | 1920×1080, ~200만 픽셀, 32-bit | 미기재 | 공학 실무 | Clocks 정상인데 대역 높음 → 텍스처 (Mipmap 편익 > 압축)와 RT 확인 |
| 서멀 여유 확보 | 성능 35% 확보 (30fps 목표는 40을 그릴 수 있을 것) | 모바일 기기 (대역 bottleneck은 GPU 모델 의존, 범용 threshold 없음) | 공학 실무 | 서멀 스로틀링 장면에의 프레임레이트 목표 환산 |

## 3. UI / UGUI

최적화 대책은 ui.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| UI 화면 오픈 지연 (탭 → 조작 가능) | < 200ms (예측 baseline) | 미기재 | 공학 실무 | 인스턴스화 + 데이터 바인드 + 첫 rebuild의 엔드투엔드 대기. 초과 → 먼저 loading.md로 로드 체인을 분해하고, 이어서 rebuild 시간 (UI CPU 시간, 다음 행) |
| UI DrawCall (모바일 UI peak) | < 40 (red line) | 모바일, 화면 전환 순간 | 모바일 실측 | DC 기준은 Total Batches. Profiler DrawCall과 대조하지 않음 |
| UI 단일 화면 DC 목표 | 20–30 (64→30이면 <3ms 도달 가능) | 미기재 | 공학 실무 | 초과 시 CanvasBatchIntermediateRenderer.RenderSubBatch 확인 |
| 전투 UI DrawCall | 40–50 최적 | 미기재 | 리포트 수치 | 전투 씬의 완화 티어 |
| Canvas별 정점 수 | < 1000은 분할 불필요; 2000+는 분할 | 미기재 | 모바일 실측 | 스킬 패널/퀘스트 패널 실례로 보정 |
| UI CPU 시간 | 권장 범위 0–5ms (사례 0–8.9ms) | 미기재 | 모바일 실측 | PutGeometryJobFence + WaitingForJob 페어 높음 = 서브스레드 rebuild 대기 |
| UI Culling 점유율 | 10%–20% | 미기재 | 공학 실무 | 비정상적으로 높음 → 계층/요소 수 확인 |
| UI heap 메모리 (UGUI) | ≤ 3MB | 미기재 | 모바일 실측 | 29000 프레임에 heap 1.3MB가 건전 샘플 |
| UI heap 메모리 (NGUI) | 합계 ≤ 30MB, 20MB 목표 | 시험기 누적 확보 기준 | 모바일 실측 | NGUI 메시 버퍼는 원래 큼. 한 단계 완화 |
| 폰트 텍스처 메모리 | < 10MB (2 세트 폰트가 각 +50MB인 것은 반례) | 미기재 | 모바일 실측 | 아트 문자/임팩트 문자의 전용 폰트 아틀라스 회피 |
| 텍스트 요소별 정점 | > 300 정점에서 배칭 파절 (DC 2→7 사례) | 미기재 | 모바일 실측 | 동적 배칭 300 정점 상한. Outline/Shadow가 정점을 배증 |
| 소형 스프라이트의 동적 아틀라스 투입 cost-effect | 교차 ~20 DC면 가치 있음; < 10 DC는 안 맞음 | 미기재 | 공학 실무 | 예: 10인 MOBA급 군단전 교차 |
| 아틀라스 사이즈 티어 | 상주/공통 2048/4096; 기능별 ≤ 1024; 3×1024에 도달해 2048로 승격 | 미기재 | 공학 실무 | 아틀라스 분할 규약의 일부. square + 2의 거듭제곱 (PVRTC hard requirement) |
| 동일 화면 Atlas 수 | ≤ 2 | 미기재 | 리포트 수치 | 미기재 |
| 아틀라스 사용률 | > 65% | 미기재 | 공학 실무 | 실효 픽셀 점유율이 낮음 = 메모리/샘플링 대역 낭비. 소형 아틀라스 통합 또는 규약 엄격화 |
| 빈 Text의 GC Alloc 견적 | 50 자로 계산 | 미기재 | 리포트 수치 | 리포트 견적 기준 |
| NGUI HUD 고빈도 텍스트 갱신 | 동일 화면 600 텍스트, 슬로틀링 후 1%–5% 프레임 갱신은 허용 | 미기재 | 모바일 실측 | 이동 거리 threshold로 갱신 슬로틀링 |

## 4. 메모리와 asset 로드

최적화 대책은 memory.md / loading.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| Reserved Total | 150MB (내역: 텍스처 50 / 메시 20 / 애니메이션 클립 15 / 오디오 클립 15 / Mono heap 40 / 기타 10, MB) | 주류 Unity 게임 (512/768MB 저사양 Android 고려) | 업계 벤치마크 (2016 수치) | 복잡한 폰트와 Text Asset 포함하지 않음, 프로젝트별 별도 계상 |
| 채널 PSS 제한 | < 200MB | Android 채널 | 업계 벤치마크 | 채널 요건은 연대로 변동 |
| 텍스처 예산 | 50MB (사례 87MB→50MB) | 미기재 | 공학 실무 | 개발기는 너그럼보다 엄격함을 우선 |
| 폰트 메모리 편익 벤치마크 | 중국어 폰트 에셋 50MB→<10MB (폰트 텍스처 threshold <10MB는 §3) | 미기재 | 모바일 실측 | 미기재 |
| 설정 테이블 메모리 | ≤ 20MB (heap 상주) | 미기재 | 공학 실무 | 전략: 직렬화 선정 + object pool + Mono 모드 심층 캡처 |
| Streaming Budget | default 512MB; 중저사양 실질 ~200MB; 티어: 고 512MB–1GB / 중 200–300MB / 저 100–150MB | 디바이스 티어별 | 공학 실무 | 디바이스 티어 행과 동값 |
| WebGL 웹게임 메모리 | ≤ 256MB (단일 asset 상한 ≤1MB) | WebGL | 모바일 실측 | WebGL 전용 티어 |
| ES2.0 vs ES3.0 디바이스 메모리 | ~200MB vs ~600MB (실측) | 미기재 | 모바일 실측 | 그래픽스 API 티어차 |
| iOS 4GB+ 디바이스 크래시선 | 1.8GB (Increased Memory Limit entitlement로 2.3GB까지 인 상한 가능) | iOS | 업계 벤치마크 | os_proc_available_memory |
| iOS 전 기종 크래시 점유율 | 매크로: RAM 256MB→49–51%, 512MB→53–63%, 1GB→57–68%, 2GB→68–69%, 4GB→77%, 6GB→81%; 예외 iPhone X=50%, XR=63%, 11 시리즈=54–55% | iOS 기종 | 업계 벤치마크 (과거 통계) | 과거 데이터, 신기종은 재테스트 |
| iOS Jetsam 크래시 threshold | 보통 <3GB에서 발동 시 정확. 개발기는 3–4GB 예산으로 stress 테스트 | iOS | 모바일 실측 | 위 기종표 보완 |
| Android 16KB 페이지 | 2025-11-01부터 Google Play가 Android 15+ 64-bit 앱에 16KB 페이지 대응 의무화 | Android 15+ | 플랫폼 정책 | 구엔진은 .so 소수정의로 적응 가능, 업그레이드 불필요 |
| AB granularity 상한 | ≤1MB (5.3 이전 수치, LZ4 이후 완화 가능) | 미기재 | 공학 실무 | WebStream 4–5 배 팽창에 근거 |
| 미니게임 단일 파일 | 2–5MB 권장 (이론 상한 100MB); 다운로드 병행 10 | WeChat 미니게임 | 플랫폼 제한 | 초과는 대기열 |
| Android SerializedFile 고정 overhead | 512KB/파일; 160 파일 = 80MB | Android 5.3–5.5 | 모바일 실측 | 미기재 |
| AB merge 목표 | 평균 100KB, ~1 만 파일 (1GB / 2 만 파일 merge는 허용) | 미기재 | 공학 실무 | 미기재 |
| LZ4 header 메모리 | 2.5MB (7000+ material 1 팩) | 미기재 | 모바일 실측 | 미기재 |
| AB 중복 플로어 | 2% (실용량 대비, Diff Patch 기준) | 미기재 | 공학 실무 | 미기재 |
| asset 수 peak | 동일 프레임 내 동일 asset 최대 수 >1 → 중복 의심; 실무 2–3 = 중복 의심 | 미기재 | 결정 규칙 | 두 소스에서 합류 |
| 중복 포함 AB 점유율 | 1/5 (411 회 검사 통계) | 미기재 | 모바일 실측 (통계 baseline) | 미기재 |
| RUUA (UnloadUnusedAssets) 단일 호출 | 300–2000ms; 최적화 인수 200→50ms (Snapdragon 865) | 미기재 | 모바일 실측 | MMO급 수동 trigger 간격 5–10 분. 규칙적 고빈도 호출은 흔한 로드 시간의 범인 |
| WWW WebStream 전개 팽창 | 4–5 배 (1MB AB → WebStream 5–6MB, LZMA 비 20–25%). iOS에서 WWW vs LoadFromFile 메모리차 2 배 | 미기재 | 모바일 실측 | 완화 = LoadFromCacheOrDownload/CreateFromFile |
| LZ4 vs LZMA 메모리차 | ~200MB (실측) | 미기재 | 모바일 실측 | 미기재 |
| Mipmap 추가 overhead | ×1.33 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | UI의 Mipmap은 순수 낭비; Mipmap 순 정렬로 UI 탐색 |
| Read&Write 활성 | 텍스처 메모리 ×2 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 미기재 |
| ETC2(GLES2)/ASTC+NPOT 디코드 | RGBA32로 다운그레이드, 메모리 ×4 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 잘못된 포맷 선정의 코스트 |
| 씬 Mesh 거버넌스 | 200MB 규모에서 Memory Pool 2 규칙 발동 (풀 cap + 타임아웃 쓸어내기) | 미기재 | 공학 실무 | 미기재 |
| 헛돈 Mono heap | 빈 = Reserved − Used. 청/자선 장기 이격 = 상주 헛 heap (사례 40MB) | 미기재 | 모바일 실측 | 단발 큰 확보로 붙들리지 않게 |
| UI 텍스처 중복의 수동 수정 편익 | 50–60MB → 20–30MB | 미기재 | 모바일 실측 | 편익 규모의 참조 |
| PSS 안전선 | RAM≤4GB → PSS≤2GB; 4GB 기기에서 PSS>2000MB는 크래시 리스크; PSS≥2000MB 세션 점유율 >30%는 경계 | Android 라이브 모니터링 | 라이브 모니터링 수치 | 프로덕트급 모니터링 수치 |
| 전력 red line | 휴대폰 평균 ~3000mW, peak <4500mW (최대 사례 12115mW). GPU 대역 7–9GB/s로 현저한 발열 | 휴대폰 라이브 모니터링 | 라이브 모니터링 수치 | 발열 귀속의 참조 |
| 동일 화면 particle 수 | ≤ 400 (동일 화면 권장). 아트 사양: 이미터별 ≤50, 동일 화면 ≤500 | 미기재 | 공학 실무 | 단일 prefab에 100–200 particle system이면 이미 부적 (Update ~5ms 규모) |
| 카메라 클립 near/far 평면 | 0.1–2000은 저사양기 깊이 정밀도를 파괴 | 미기재 | 공학 실무 | 미기재 |

## 5. GC / Mono / Lua

최적화 대책은 scripts-gc.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| Total Mono heap peak | < 40MB | 모바일 게임 | 업계 고빈도 threshold | 표 전체의 고빈도 threshold. §4의 내역 행도 참조 |
| Mono heap 권장 상한 (심층 테스트선) | ≤ 80MB (초과 → Mono 모드로 심층 테스트) | 미기재 | 리포트 수치 | 40MB red line과 다른 기준 |
| Mono heap 해제선 (CI) | ≤ 300MB | 미기재 | CI 릴리스 게이트 |런치 게이트이지 일상 red line이 아님 |
| GC trigger 간격 | ≥ 1000 프레임/call (미만 = 확보 과빈) | 미기재 | 업계 벤치마크 (2018 합격률 23.2%뿐) | 수동 GC 비권장. 문서 semantics = 6 회 스캔에서 아무것도 못 찾아야 OS에 반환 |
| 단일 heap 확보 | >2MB 경계 / >8MB 회피 (치명적). 프레임별 작은 확보 우선 | 미기재 | 공학 실무 | 큰 확보는 peak를 붙들고 안 내려옴 |
| Top10 확보 합계 | < 50MB / 1 만 프레임 (1 만 프레임당 평균) | 미기재 | 업계 권장 threshold | 미기재 |
| GC 파편화율 | ~51% (112/219 사례, 상주/Reserved 비 baseline) | 미기재 | 모바일 실측 | baseline이지 red line이 아님 |
| 확보 레이트 환산 | 1KB/frame@60fps = 3.6MB 쓰레기/분 | 미기재 | 환산 기준 | 미기재 |
| Coroutine 확보 | 10 coroutine@60fps = 9.6KB/s (`new WaitForSeconds` 류) | 미기재 | 모바일 실측 | 미기재 |
| Lambda 클로저 확보 | 104B/call | 미기재 | 모바일 실측 | IL급 실측 규모 |
| Find 클로저 확보 | 2.5KB/call | 미기재 | 모바일 실측 | 루프 변수를 잡는 콜백 |
| 문자열 연결 확보 | 5KB/frame (타 확보가 1 만 프레임 >90MB까지 누적된 사례) | 미기재 | 모바일 실측 | 고빈도 핫스팟 |
| UsedHeapSize 환산 | ≈ 10× ManagedObjectSize | 미기재 | 리포트 수치 | ToLua 통계 기준 |
| SGen 세대 파라미터 | Nursery 4MB / 대형 오브젝트 threshold 8KB / >1MB는 OS에서 청구 후쓸어내기 후 반환 | Mono 3.2+ (SGen) | 엔진 버전 거동 (타깃 버전으로 확인) | Boehm과 대조해 "Unity heap은 메모리를 안 돌려줌"을 설명 |
| ReservedUnUsedSize 팽창 사례 | 2GB 규모 (큰 확보가 peak를 붙인 후 Mono가 안 돌려줌) | 미기재 | 모바일 실측 | 설정/지형 navmesh 로드 시 빈발 |
| 메모리 리포트 파편화 사각지대 | 리포트는 파편화 미포함, 실 heap과의차가 400MB까지 | 미기재 | 리포트 수치 | Profiler.GetTotalReservedMemoryLong으로 threshold 판정 |
| export 방식 재구축과 ffi | 903→304ms (export 재구축으로 ~66% 절감). ffi 직접 호출로 200ms까지 | PC (i7-4770) | PC 실측 (실기로 재검증) | Lua→C# 백만 콜. ffi 편익은 JIT 상태 의존 (scripts-gc.md §6). 파라미터 ≤4 |
| LuaJIT Interpreter 모드 | vanilla Lua보다 3–8× 빠름. JIT 실패 시 100× 열화 | 미기재 | 모바일 실측 | 핫 업데이트 선정의 참조 |
| il2cpp.so vs libmono | 40MB vs 3MB | Android | 모바일 실측 | 백엔드 사이즈차 |
| IL2CPP 계산 overhead | 평균 1.5–2× (실측 3×+, 규모 일치) | 미기재 | 모바일 실측 | 백엔드 트레이드오프 |
| Burst/Job 가속 규모 | Lookup 16× (2.89→0.045ms). Burst는 C++보다 최대 30% 빠름 | 미기재 | 모바일 실측 | 미기재 |
| 빈 테이블 사이즈 대조 | Lua Table 56B vs Il2Cpp 오브젝트 72B | 미기재 | 모바일 실측 | 하이브리드 런타임의 오브젝트 코스트 |
| Lua 설정 테이블 | 3 구조 95/65/24KB. 압축 후 <1/2 사이즈. MAXVARS=200 스코프별 local 상한 | 미기재 | 모바일 실측 | 직렬화 분석비 10:4:3 vs Parse |
| 서버 1 경기 로직 시간 | ≤20ms/경기 (50ms→8 코어 13 경기의 코스트 모델) | 서버 프레임 동기 | 공학 실무 | 미기재 |
| 프레임 동기 결정성 | 동일 입력으로 1 만회 실행. ≥5 회 불일치 (0.05%)는 반드시 해소 | 프레임 동기 | 공학 실무 | 미기재 |
| Destroyed leak 기준 | Destroyed 카운트가 0을 향해 트렌드로 지속 상승 = leak 신호 | 미기재 | 리포트 수치 | 보집합 3 스냅샷법으로 특정 |
| GOAP 파라미터 상한 | 원자 상태 수 ≤64 (long 비트마스크). A* maxNodeSize default 200 | 미기재 | 공학 실무 | 미기재 |

## 6. 애니메이션

최적화 대책은 anim.md / physics.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| 애니메이션 CPU 시간 (4 지표) | clip 수 peak / Animator.Update / Animation.Update / SkinnedMeshRenderer 갱신——5%–95% 주범위 확인, 전부 <3ms | 미기재 | 모바일 실측 | 평균 단일 점이 아니라, 롱테일이 평균에 숨는 것을 방지. 먼저 Legacy/Mecanim 분리 |
| AnimationClip 메모리 기준 | BlobSize (= Inspector Size)가 실기 신뢰 참조. Editor 읽값 = 직렬화 + 소스파일 2 부로 신뢰 불가 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 메모리 결론은 실기로 재테스트해야 함 |
| AnimationClip 압축 옵션 | Optimal vs None: 92KB vs 409KB (10 AB 실측) | 미기재 | 모바일 실측 | 미기재 |
| 애니메이션 AB 압축 포맷 | LZ4 vs LZMA 사이즈 10 배 (800K+ vs 60K) | 미기재 | 모바일 실측 | 미기재 |
| 정밀도/KR 압축 편익 | 133s 애니메이션 31MB→KR 8MB→더-low 정밀도로 3MB (합계 ~90% 절감) | FBX 임포트 애니메이션 | 모바일 실측 | 자체 clip은 생략 가능. Humanoid는 편익이 작음 (Muscle 공간은 이미 컴팩트) |
| 포스트 처리 f3 정밀도의 추가 편익 | Optimal 기반으로 scale 커브 제거 + f3 정밀도로 추가 ~40% | 상동 | 모바일 실측 | OnPostprocessModel로 구현 |

## 7. 물리

최적화 대책은 anim.md / physics.md 참조.

| 지표 | 참조 threshold | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| Physics.Simulate CPU 평균 | < 3ms (5%–95% 주범위도 확인. 사례 0.1–3.5ms로 이미 높음) | 카드 턴제 모바일 게임, 저사양기 예 | 모바일 실측 | 평균 정상 ≠ 문제 없음 |
| Rigidbody 수 (모바일) | < 50 | 모바일 | 모바일 실측 | 미기재 |
| 정적 collider 수 | < 100 (적을수록 좋음) | 미기재 | 모바일 실측 | Rigidbody 있는 Collider = 동적 |
| 동적 collider 수 | < 100 (적을수록 좋음) | 미기재 | 모바일 실측 | 미기재 |
| Rigidbody 100 개 상호 충돌 벤치 | 저사양기 < 10 프레임 = 초과 신호 | 저사양기 | 모바일 실측 | 먼저 Profiler로 물리가 진짜 bottleneck인지 확인 |
| FixedTimestep 파라미터 | default 0.02 / Maximum Allowed 0.333 (1 프레임 최대 17 회). 물리 전무 → 0.05 또는 0.1. 가벼운 물리는 0.033/0.05 시도 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 스텝 변경은 FixedUpdate 빈도에도 영향 |
| MaxTimestep 수렴 호출 수 | 333→100ms로 물리 호출 17→5 회 | 미기재 | 리포트 수치 | 캐치업 증폭이 "물리가 hitch될수록 hitch"의 구동원 |
| ContactOffset | Unity 5.x default 0.01. 2 collider가 Offset 합 이내면 접촉 판정 | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 작은 값은 접촉 경계를 좁힘 |
| 2D 파괴 Subshatter Steps | ≤ 2 (보통 1). 런타임 실시간 파쇄 금지 (사전 생성) | 미기재 | 모바일 실측 | 실시간 생성은 SendMouseEvent hitch + UnloadUnusedAssets 시간을 초래 |
| Deform 동일 화면 상한 | 기기 의존: Mi 8은 45 개로 안정 ~59fps. Galaxy S6은 30 개부터 하락, 45 개로 ~27fps | 기기 실측 | 모바일 실측 | N 데폼 = N 메시 복사, 메모리 확인 |
| Gauss-Seidel 반복 | 10+ | 크로스 | 공학 실무 | 미기재 |
| PhysicalQuery 파라미터 | Bucket1 과대 threshold 100m. 리프 용량 8. Dirty Grid Cell 1000/커버 16/중복 32. shape 효율 Sphere>Capsule>Box>>Convex>>>>TriangleMesh | 미기재 | 엔진 버전 거동 (타깃 버전으로 확인) | 미기재 |

## 8. 리포트 판독 red line

실기 리포트 / Profiler 판독의 범용 red line. baseline 채취와 자체 측정  플로우는 profiling.md. GPU측 결정 규칙 (GPU Bound / Fragment Shaded / Read&Write Stall / particle 수)는 §2.

| 지표 | 참조 threshold/기준 | 플랫폼/티어 | 성질 | 재검증 메모 |
| --- | --- | --- | --- | --- |
| Jank 프레임 정의 (프레임레이트 추적) | >83.33ms (30fps 프레임 시간 baseline) 이고 직전 3 프레임 평균의 >2 배 | 미기재 | 리포트 수치 | 도구 간 threshold는 교환 불가 |
| 중점 hitch 지점 | Jank 프레임 내 함수 총 호출 시간 > 41.67ms | 미기재 | 리포트 수치 | 미기재 |
| Jank 티어 정의 | Jank = 프레임 시간이 직전 3 프레임 평균의 2 배를 넘고 83–125ms. BigJank > 125ms | 미기재 | 리포트 수치 | UI hitch는 400–700ms의 별도 threshold |
| CI 릴리스 게이트 | FPS≥28 · jank 비율≤5% · 메모리≤3GB · Mono heap≤300MB. 불합격 = 제출 차단 | 미기재 | CI 릴리스 게이트 | CI 직접 차단 |
| CI 회귀 알림 | FPS 하락 >5% / jank 비율 상승 >3% / Mono heap이 고정 기간 내 수렴하지 않고 지속 증가 → 알림 | 미기재 | CI 릴리스 게이트 | leak 순회: N 일 연속 비수렴 → 티켓 개설 |
| PSS−Reserved 이격 | 지속 확대 = 엔진층 미추적 메모리 (Native Heap/드라이버 캐시/SDK/파일맵) 증가 | 미기재 | 라이브 모니터링 수치 | 크로스 디바이스 PSS 비교는 오해를 부름 (16GB기가 6GB보다 PSS 수십 MB 높은 것은 정상) |
| PSS VRAM 단 함정 | Android 10/11은 부팅 후 5 분마다 PSS 갱신 → 큰 점프는 5 분 전으로 소급 | Android 10/11 | 라이브 모니터링 수치 | 샘플링 타이밍: 수동 덤프만 풀 프레임 상세 |
| 업계 overhead 점유율 (2018) | 렌더링 + UI + 로직이 80%의 코스트 | 업계 벤치마크 | 업계 벤치마크 | 연도 벤치마크 |
| 업계 DC/삼각형 벤치마크 (2018) | DrawCall P95<200. Triangle<20 만 (MMO peak 25 만+) | 업계 벤치마크 | 업계 벤치마크 | §1의 ≤250 권장과 다른 기준 |
| 업계 leak율 (2018) | 55% (Lua 참조가 주원인) | 업계 벤치마크 | 업계 벤치마크 | 미기재 |
| 텍스처 렌더링 사용률 (2018) | 50 개의 심층 최적화 프로젝트 평균: 18% 실패. 40%는 로드됐지만 미렌더링 | 업계 벤치마크 | 업계 벤치마크 | 렌더링 밀도 지표: 정점/픽셀 낭비가 정량화 가능 |
| 아트 에셋 사양 threshold 표 | 씬 총 삼각형 5–6 만/최대 10 만. 단일 모델 300–1500 삼각형. DC 씬별 ≤50, 총 ≤250. 주인공 ≤1500 / 보스 ≤2000 / 에리트 ≤1000 / 일반 ≤800 삼각형. 본 30–35, 40 초과 신중히. 텍스처는 중위 RPG 씬 256, 캐릭터 128–256. 파티클 이미터별 ≤50, 동일 화면 ≤500 | 중위기 RPG | 아트 사양 | 검출가능성 원칙: 프로그램 검사가 안 되는 사양은 빈칸 사양. 6000 프레임 baseline이 700 프레임 기기를 커버 |

## 9. 합류와 중복 제거 메모

동일 threshold가 복수 절에 나타날 때는 1 행만 남기고, 성질을 곁적음. 주요 합류 항목:

1. **Mono peak <40MB**: §4 (내역)와 §5 (첫 행)에 수록, §5 첫 행에 남김. ≤80MB (심층 테스트선)와 CI ≤300MB (해제선)은 **다른 기준**으로, 별행 유지.
2. **GC ≥1000 프레임/call**: 공학 실무와 2018 업계 벤치마크 (합격률 23.2%뿐)에 수록, §5의 1 행에 남김.
3. **단일 확보 2MB/8MB**: 두 번 수록, §5의 1 행에 남김.
4. **Top10 <50MB/1 만 프레임**: 두 번 수록, §5의 1 행에 남김.
5. **Particle 수**: 동일 화면 <400 (§4), system 수 peak ≤600 저사양 / ≤1000 중고급 (§2), Playing/Active ≤50 (§2), 아트 사양 이미터별 ≤50 (§4/§8)——규모가 각기 다르고, §2 (system 수 peak/Playing)와 §4 (동일 화면 400/500)으로 나눠 유지. "파티클 렌더링 <3ms"는 §1에 남김.
6. **DC threshold군**: 업계 권장 ≤250 (§1), 저사양기 주범위 [0,150] (§1), UI <40 red line / 20–30 건전역 / 전투 40–50 (§3), 아트 사양 ≤50/250 (§8)——기준이 다름 (총 씬 DC vs UI DC vs 사양), 각각 통일하지 않고 유지.
7. **폰트 <10MB**: §3/§4에 수록, §3에 남김. 중국어 폰트 50MB→<10MB의 편익 벤치마크는 §4에 남김.
8. **설정 테이블 ≤20MB**: 동소스 2 행, §4의 1 행에 남김.
9. **Streaming Budget 티어**: 동값 두 번, §4의 1 행에 남김.
10. **asset 수 peak >1**: 동일 기준 두 번, §4의 1 행에 남김.
11. **Overdraw**: fill 배율 >3 / 단일 프레임 >5 (실측 기준) vs 리포트 수치 ≤5——동계통·이기준, §2에서 2 행으로 유지.
12. **WebStream 팽창 4–5 배 / ×1.33 Mipmap / 중복 2%**: §4 내에서 크로스 수록, 각 행 1 개.
13. **물리 4 평가치** (Simulate<3ms / Rigidbody<50 / 정적+동적 collider<100): 물리 파라미터 튜닝군 (MaxTimestep 수렴 호출 수 등)과 함께 §7의 2 행으로 유지 (평가치 vs 파라미터 튜닝).

**미수록**:

- Unreal측 threshold 표 (중위기 사용 가능 메모리, incremental GC 프레임당 소프트 예산, TaskGraph 스레드 수 등)은 UE 프로덕트 수치——Unity 표에서 제외.
- 단일 사건의 수치 (소프트 그림자 점유율 벤치, SSR 시간, Deform/Cloth 기기 비교, 단점 GC 실험 등)은 대부분 1 회 측정이며 인용 가능한 threshold가 아님. 기기 의존 행 (Deform 동일 화면 상한)을 제외하고 제외.

## 10. 보충 threshold

| 지표 | threshold | 기준과 조사 방향 |
| --- | --- | --- |
| Texture L1 Cache Miss | **< 15%** (권장 상한) | GPU 텍스처 캐시 hit율 평가. 초과 시 조사 순서: 텍스처 필터링 (anisotropic/trilinear 무효화) → Mipmap 활성 → 압축 포맷 (ASTC는 hit율이 높음, memory.md §②). 관련 함정: TextureArray에서 인접 픽셀의 texture ID가 다르면 L1 Miss가 77%까지 (cache-miss-and-simd.md §2 TextureArray 무효화 메커니즘). |

> 수록 메모: §2의 렌더링 GPU threshold군과 나란히 추가. 출처는 UWA GOL GPU Counter 실측 기준이며, Unity 공식 문서값이 아님.