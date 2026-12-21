---
name: unity-perf-playbook
description: 범용 Unity 성능 최적화 플레이북——특정 상용 진단 도구에 의존하지 않고, bottleneck 판독 결정 트리, 렌더링 CPU/GPU·UI·메모리·로드·GC/스크립트·애니메이션/물리·Jobs/DOTS·SIMD와 캐시 각 영역의 메커니즘과 최적화 패턴, threshold 참조표, 실기 캡처와 판독 프로토콜을 수록. Unity의 툼/Terrace 드롭, 프레임타임 스파이크, GC 할당과 메모리 leak/증가, UI Rebuild 비용, 로드 지연, 최초 사용 시 Shader hitch, 서멀 스로틀링, 디바이스 티어별 벤치마크, Cache Miss와 SIMD 벡터화 작업, 성능 리뷰·최적화 인수 요청 시 사용. Unreal/Godot 등 타 엔진, 순수 아트측 Shader 제작, 비성능 기능 개발에는 쓰지 않는다.
---

# Unity 성능 최적화 범용 플레이북

> **Locale: 한국어** · translated from `unity-perf-playbook` **v1.1.0** (EN source).
> 이 파일은 언어 entry로, 루트 `SKILL.md`의 Language Routing 절에서 라우팅된다. 내용·`references/`는 미러 구성으로, 절 번호·파일명·표 행수는 EN source와 일치하고 본문 언어만 다르다.

## Overview

**엔진 비종속** 성능 최적화 방법론: 메커니즘·패턴·판독 규칙·참조 threshold만 다루고, 개별 프로젝트 사례와 특정 상용 진단 도구 종속을 배제. 모든 수치는 **참조값**이며, 사용 전에 프로젝트 타깃 디바이스 티어·품질 레벨·Unity 버전으로 반드시 재검증 (후술 "threshold 규율" 참조).

## 언어 라우팅

사용자 언어 (또는 지정된 설정)를 locale 폴더와 대조하고, 존재하면 아래 EN 버전 **대신** 해당 locale의 `entry.md`와 `references/`를 읽는다:

| 언어 | Locale dir |
|---|---|
| English / 언어 불일치 | 이 파일 (default) |
| 简体中文 | `locales/zh/` |
| 日本語 | `locales/ja/` |
| Español | `locales/es/` |
| Português (Brasil) | `locales/pt-BR/` |
| 한국어 | `locales/ko/` (본 entry) |

> **상태 노트**: 이 locale은 완성 — entry + references 11개 모두 EN source v1.1.0에서 번역.

Locale 불변 조건: 파일 집합·절 번호·표 행수·상호 참조 (`xxx.md §N`)가 동일하고 본문 언어만 다르다. 기술 용어——API 이름, profiler marker, threshold——는 전 locale에서 영어 그대로 유지 (저장소 `docs/glossary.md` 참조). Locale entry가 현재 `VERSION`보다 이전 버전을 가리키면 내용이 source보다 뒤처질 수 있으므로, 중요하면 리포트에 주석.

## 핵심 원칙

- **먼저 재현, 다음 분할, 마지막 수정.** DrawCall 수, GC.Alloc, Update 횟수, 단일 profiler marker에서 직접 root cause를 도출하지 않는다.
- **관찰·가설·검증된 결론을 분리해 기록.** 실측치 없이 효과·메모리 절감·프레임레이트 개선을 주장하지 않는다. 프로젝트가 안 돌면 "실기 미검증"이라고 쓴다.
- **Default는 읽기 전용.** 사용자가 허락한 후 코드를 수정. 최소 패치로, 게임플레이나 asset 구성 김에 갈아타는 리팩터 금지.
- **주변수 한 번에 하나.** 디바이스·씬·품질·빌드 종류·캡처 방법·온도 상태를 고정.
- **ms와 bytes를 사용.** sample 수, avg, p95/p99, peak, 예산 초과 프레임률을 보고. FPS는 목표 예산 환산만.
- **CPU 대기 marker만으로는 GPU bottleneck을 증명하지 않는다.** WaitForTargetFPS/Present/VSync는 대기와 처리가 아니다. GPU 결론에는 GPU 타이밍 또는 벤더 프레임 캡처 증거 필요.
- **참조 threshold는 사실이 아니다.** threshold 표는 경험 기반 참조값. 프로젝트 baseline은 자체 측정으로 결정.
- **생 증거를 남긴다.** 실제로 읽은 파일 경로와 줄 번호, trace/스크린샷 이름, CSV 경로, 재현 절차 제시. 요약만 본 자료를 근거로 하지 않는다.
- **버전별로 검증.** Unity·SRP·Adaptive Performance·플랫폼·그래픽 API 거동은 버전별로 변한다. 프로젝트가 실제로 동봉하는 버전의 문서와 패키지 source 우선. 오래된 글은 단서 제공만.

## Iron Laws

아래는 하드 제한으로, "사용자가 충분히 빠르다고 느낌", "명백해 보임", "글에도 적혀 있음"으로는 뒤집히지 않는다. **하나라도 깨지면 프로세스 실패**로 간주하고 리포트에서 명시적으로 인정하며, 조용히 회피하지 않는다.

1. **비동기 API는 메인스레드 비용 0이 아니다.** 로드 경로를 download / disk / decompression / deserialization / `Awake`·`OnEnable` / 첫 프레임 렌더링으로 나누고 각각 개별 측정.
2. **수동 `GC.Collect`, `UnloadUnusedAssets`, import settings 대량 변경, 렌더 파이프라인 글로벌 교체는 default 수정이 아니다.** 개별 근거 제시와 실측 기반 부작용 확인 필요.
3. **풀링으로 메모리 leak를 GC와 트레이드하지 않는다.** 용량 상한, acquire/return 시 리셋, 이벤트 구독 해제, 리소스 참조, 씬 전환 정책을 정의.
4. **프레임타임이 개선되어도 게임플레이가 깨졌으면 실패.** 검증은 기능·품질·메모리·로드 회귀를 동시에 커버. sample 부족이나 씬 불일치는 "통과"가 아니라 "비교 불가"로.
5. **리포트 결측 항목은 명시적으로 쓴다.** baseline·sample·실기 데이터가 없으면 "불명/미검증"이라고 쓰고 보완 절차 제시. 모호한 표현으로 무마 금지.

## 작업 계약

아래를 기록한다. 결측 항목이 다음 수를 바꾸는 경우에만 추가 질문하고, 아니면 가설을 명기해 읽기 전용 분석을 계속.

- 증상과 기대: 만성적 저 FPS, 스파이크, 로드, 메모리, 발열, 소비 전력. 목표 프레임레이트 / 메모리 예산.
- 환경: Unity와 패키지 버전, 렌더 파이프라인, 플랫폼, 디바이스, Development/Release, Editor/실기.
- 재현: 씬, 조작 경로, 발생 시점, 반드시 재현되는지, 콜드 스타트인지 핫 스타트인지.
- 권한: 읽기 전용 분석, 패치 허가, 샘플링 코드 추가 허가, CI 실행 허가.
- 인수: 사용자 체감 문제, 성능 예산, 기능과 품질 제약.

## Bottleneck 판독 결정 트리

```
사용자가 "툼/Terrace/느리다/덥다"고 보고
│
├─ 0. 먼저 세 가지를 확인: 어떤 디바이스 티어? 어떤 씬/조작에서 발생?
│     만성인지 스파이크인지? 재현 안 되면 최소 재현 케이스를 확정한 뒤
│     최적화 얘기로 가지 않는다.
│
├─ 1. baseline 채취 (같은 씬의 정상 프레임 vs 이상 프레임)
│     프레임 간격 avg/p95/p99/peak + 예산 초과 프레임률;
│     디바이스/품질/빌드 종류/온도 상태 고정.
│
├─ 2. 메인스레드 (CPU)가 높은가?
│     ├─ yes → self time으로 드릴다운: 스크립트 Update/이벤트? UI rebuild?
│     │        로드/IO? 물리?
│     │        → 영역 라우팅: rendering(CPU) / ui / memory / loading /
│     │          anim / physics / scripts-gc / jobs-dots
│     └─ 대기계 marker가 높음 (WaitForTargetFPS / Present / Gfx.WaitForPresent)
│           → 처리가 아니라 대기. 3으로 가 GPU측 확인, 또는 목표 프레임레이트/
│             VSync 설정 확인.
│
├─ 3. GPU가 높은가? (GPU 타이밍 또는 벤더 프레임 캡처 필요——
│     CPU 대기에서 추측 금지)
│     ├─ fragment/대역_bound (Overdraw, 투명 레이어, 포스트 이펙트,
│     │     고해상도 RT) → rendering.md GPU 절
│     ├─ vertex bound (정점수, 스키닝, 그림자 캐스터, 중복 pass)
│     │     → rendering.md / anim.md / physics.md
│     └─ Clocks × 목표 프레임레이트가 디바이스 예산 초과
│           → cycles 예산으로 티어 나눠 후 대처 (thresholds.md §2)
│
├─ 4. 메모리/로드형 (OOM, peak, 로드 지연, 첫 hitch)
│     → memory.md / loading.md. GC spike/leak → scripts-gc.md
│
├─ 5. 발열/스로틀링형 ( 놀수록 increasingly 느려짐)
│     → profiling.md 서멀 절: 만성 고하중 vs 서멀 스로틀링;
│       동적 품질 다운그레이드는 순서와 hysteresis 필요.
│
└─ 6. 캡처 후 판독 (측정 → 다음 수. 사용자 불만이 아닌)
      ├─ p99가 예산 초과지만 avg 정상 → 스파이크형: scripts-gc.md GC 절
      │     + loading.md 워밍업 절
      ├─ 프레임 간격이 전반적으로 높음 → 만성 부하형: 2/3으로 복귀해 CPU나 GPU측 드릴
      ├─ GPU Clocks × 목표 프레임레이트가 디바이스 예산 초과 → thresholds.md §2의
      │     cycles 티어 대처
      └─ 예산 초과 프레임률은 높지만 avg/p95 정상 → 산발 이벤트형:
            타임라인 정렬, 단발 비용 (로드/GC/Shader 컴파일) 확인
```

판독 상세, 플랫폼 간 메트릭스 차이, 측정 함정 리스트: [profiling.md](references/profiling.md). 데이터가 묘하게 느껴지면 먼저 Editor·Deep Profile·온도·빌드 종류·메트릭스 정의라는 환경 요인을 제외하고 bottleneck을 단정. 위 분기 밖의 실제 sample은 **프레임워크 외 데이터**로 별도 기록——그 단계의 라우팅 판단에는 쓰지 않되, 납품 결론에 주석으로 남긴다.

## 납품 결론

최적화 작업 후 아래 순서로 납품:

1. 한 문장 root cause 상태: 확인됨 / 고확도 가설 / 후보만.
2.가장 강한 evidence와 그 영향 범위.
3. 실제 변경점과 거동 리스크.
4. 동일 조건 전후 데이터. 데이터가 없으면 "미검증"으로 명기.
5. 다음 최소 한 수——총칭 "최적화 계속"이 아니라.

## 영역 라우팅

| 증상/작업 | 먼저 읽을 것 | 이어서 |
|---|---|---|
| 메인스레드 CPU 높음, Update/스크립트 hotspot | [rendering.md](references/rendering.md) CPU 절 | [scripts-gc.md](references/scripts-gc.md) |
| GPU 높음, Fill Rate/대역, Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) 플랫폼 메트릭스 |
| UI 툼, rebuild, 아틀라스, 스크롤 리스트 | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) 배칭 절 |
| 메모리 증가, leak, 텍스처, 로드 peak | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) GC 절 |
| 로드 느림, AB 분할, 첫 프레임, 워밍업 | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| GC Alloc 높음, Mono heap, Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| 대규모 동질 계산, Job/Burst, IL2CPP 백엔드 | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| 애니메이션 비용, 스키닝, 다수 캐릭터 | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) 배칭과 인스턴싱 |
| 물리 비용, 크로스, 탈것, 넷 동기 | [physics.md](references/physics.md) | — |
| 발열, 스로틀링, 동적 품질 | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| threshold 설정, 벤치마크, 인수 비교 | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| Cache-friendly 설계: AoS/SoA, traversal 순서, prefetch, SIMD 분기 발산과 벡터화 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 | [jobs-dots.md](references/jobs-dots.md) §3.1, §7 |
| 텍스처 cache miss 높음, TextureArray 선정과 실패 모드, cache-miss 도구 선정 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §2, §3 | [thresholds.md](references/thresholds.md) §10 L1 miss threshold |
| 구면 조화: PRT/라이트 프로브/SH 라이팅 원리와 EvaluateSH9의 벡터화 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §4 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 SIMD 층 |

## Threshold 규율

1. [thresholds.md](references/thresholds.md)의 모든 수치는 **경험 기반 참조값**——프로젝트 사실도, 엔진 보증도 아니다.
2. threshold 인용 전 프로젝트의 **타깃 디바이스 티어·품질 레벨·Unity 버전**으로 반드시 재검증. 티어 (low/mid/flagship)별로 적용 행이 다름.
3. threshold는 **가설을 생성하고 체크 순서를 정하는** 것이지 결론이 아니다. 결론에는 프로젝트 자체 측정이 필요.
4. 인수 기준은 프로젝트 자체 측정 baseline에서 결정: 동일 조건 전후 비교로 avg/p95/p99/peak + 기능과 품질 회귀 확인, 평균값만 보지 않는다.

## 리소스 색인

> 상대 경로는 본 디렉터리 (`locales/ko/`) 기준.

- `references/thresholds.md` — 영역 횡단 threshold 참조표 (렌더링 CPU/GPU, UI, 메모리/로드, GC/Mono/Lua, 애니메이션, 물리). 리포트 판독 red line과 CI 게이트 정의, 메트릭스 중복 제거 노트, L1 miss 보완 포함, 각 행에 재검증 요점
- `references/profiling.md` — 실기 캡처 프로토콜, 플랫폼 메트릭스 차이, 측정 함정 리스트, bottleneck 판독 플로우, 서멀 스로틀링과 동적 품질, 인수·CI 게이트
- `references/rendering.md` — 렌더링 CPU/GPU: 4 분할 분해, 카링 체계와 Impostor, 배칭 vs 인스턴싱 트레이드오프, SRP, Overdraw/투명/포스트 이펙트, GPU 아키텍처와 대역, 그림자와 라이팅
- `references/ui.md` — UGUI/FairyGUI/NGUI: rebuild 메커니즘, Canvas 분할, 아틀라스, ScrollRect, Mask, 텍스트
- `references/memory.md` — 메모리 메트릭스 분류, 텍스처 메모리와 압축 포맷, 오디오 메모리 트레이드오프, asset 라이프사이클과 참조 카운트, 오브젝트 풀, asset 감사
- `references/loading.md` — AssetBundle 분할과 의존 관계, 설정 테이블 전략, 로드 파이프라인 분해와 비동기, 오픈월드의 mesh 스트리밍
- `references/scripts-gc.md` — GC/Mono/Lua: 할당 hotspot, leak 패턴, 브리지 overhead, ffi/JIT, GC 스캔의 prefetch와 배치화
- `references/jobs-dots.md` — Job/Burst/DOTS 실행 모델과 결정 전제, cache-friendly 데이터 배치, AoS/SoA 경계 조건, IL2CPP/AOT 엔지니어링
- `references/anim.md` — 애니메이션 비용 구성, 스키닝 patch 레벨 최적화와 3개 아키텍처 노선 (텍스처 스키닝/Instancing/DOTS), Animator 상태 mechanical, 파티클
- `references/physics.md` — 물리 비용 요인, 캐치업 증폭, 크로스/파괴/탈것, 물리×넷 동기
