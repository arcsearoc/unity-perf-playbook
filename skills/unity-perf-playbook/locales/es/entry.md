---
name: unity-perf-playbook
description: Playbook generalista de optimización de rendimiento Unity — sin dependencia de una herramienta de diagnóstico comercial concreta: árbol de decisión para interpretar cuellos de botella, mecanismos y patrones de optimización por área (renderizado CPU/GPU, UI, memoria, carga, GC/scripts, animación/física, Jobs/DOTS, SIMD y caché), tablas de referencia de umbrales y protocolo de captura y lectura en dispositivo real. Úsalo ante stuttering o frames perdidos en Unity, picos de frame time, asignaciones GC y fugas/crecimiento de memoria, costo de Rebuild de UI, demoras de carga, shader hitches al primer uso, thermal throttling, benchmarks por tier de dispositivo, trabajo de Cache Miss y vectorización SIMD, o solicitudes de revisión de rendimiento y aceptación de optimización. No usar para otros motores como Unreal/Godot, shaders puramente artísticos, ni desarrollo funcional no relacionado con rendimiento.
---

# Playbook generalista de optimización de rendimiento Unity

> **Locale: Español** · translated from `unity-perf-playbook` **v1.1.0** (EN source).
> Este archivo es la entrada de idioma; se enruta desde la sección Language Routing del `SKILL.md` raíz. El contenido y `references/` son un espejo: los números de sección, los nombres de archivo y el conteo de filas de tablas coinciden con el source EN; solo cambia el idioma del cuerpo.

## Resumen

Metodología de optimización de rendimiento **agnóstica de motor**: solo mecanismos, patrones, reglas de lectura y umbrales de referencia — sin casos de proyecto concretos ni ataduras a una herramienta comercial. Todos los valores numéricos son **referencias**: re-verify contra el tier de dispositivo objetivo, el nivel de calidad y la versión de Unity del proyecto antes de adoptarlos (ver la "disciplina de umbrales" más abajo).

## Enrutamiento de idioma

Cruza el idioma del usuario (o la preferencia declarada) con la carpeta de locale y, cuando exista, carga su `entry.md` y sus `references/` **en lugar de** los EN de abajo:

| Idioma | Locale dir |
|---|---|
| English / sin coincidencia | Este archivo (default) |
| 简体中文 (zh) | `locales/zh/` |
| 日本語 (ja) | `locales/ja/` |
| Español | `locales/es/` (esta entrada) |
| Português (Brasil) | `locales/pt-BR/` |
| 한국어 | `locales/ko/` |

> **Nota de estado**: este locale está completo — entry + 11 references traducidos del source EN v1.1.0.

Invariants del locale: mismo conjunto de archivos, mismos números de sección, mismo conteo de filas de tablas y mismas referencias cruzadas (`xxx.md §N`); solo cambia el idioma del cuerpo. Los términos técnicos — nombres de API, marcadores del profiler, umbrales — permanecen en inglés en todos los locales (ver `docs/glossary.md` en el repo). Si la entrada de un locale apunta a una versión anterior al `VERSION` vigente, su contenido puede ir retrasada respecto al source; anótalo en el reporte cuando importa.

## Principios centrales

- **Reproduce, luego aísla, luego arregla.** No derives la causa raíz directamente del número de DrawCalls, GC.Alloc, conteos de Update ni de un único marcador del profiler.
- **Separa observado / hipótesis / conclusión verificada.** No afirmes efectos, ahorro de memoria o mejora de FPS sin medición. Si el proyecto no corre, escribe "no verificado en dispositivo".
- **Por defecto, solo lectura.** Modifica código solo con permiso del usuario. Parches mínimos; nada de refactors de paso junto a gameplay o configuración de assets.
- **Una variable mayor a la vez.** Fija dispositivo, escena, calidad, tipo de build, método de captura y estado térmico.
- **Usa ms y bytes.** Reporta conteo de samples, avg, p95/p99, peak y % de frames sobre presupuesto. FPS solo como conversión del presupuesto objetivo.
- **Marcadores de espera en CPU no prueban un cuello de botella GPU.** WaitForTargetFPS/Present/VSync son esperas, no trabajo. Una conclusión de GPU exige timings de GPU o evidencia de frame capture del vendor.
- **Los umbrales de referencia no son hechos.** La tabla de umbrales son valores referenciales empíricos. El baseline del proyecto se establece con medición propia.
- **Deja evidencia en bruto.** Rutas y números de línea de lo realmente leído, nombre del trace/captura, ruta del CSV, pasos de reproducción. No cites material donde solo viste el resumen.
- **Verifica por versión.** El comportamiento de Unity/SRP/Adaptive Performance/plataforma/graphics API cambia entre versiones. Prioriza la documentación y el source de los paquetes que el proyecto realmente embarca; los artículos antiguos solo dan pistas.

## Leyes de hierro

Restricciones duras que no se revierten con "el usuario lo sintió suficientemente rápido", "es obvio" o "el artículo lo dice". **Romper cualquiera es fallo de proceso**: reconócelo explícitamente en el reporte, no lo esquives en silencio.

1. **Las APIs async no tienen costo cero en el main thread.** Divide la ruta de carga en download / disco / descompresión / deserialización / `Awake`·`OnEnable` / renderizado del primer frame, y mide cada parte aparte.
2. **`GC.Collect` manual, `UnloadUnusedAssets`, cambios masivos de import settings y sustitución global del render pipeline no son fixes por defecto.** Requieren justificación individual y verificación de efectos secundarios con medición.
3. **El pooling no cambia fugas de memoria por GC.** Define tope de capacidad, reset al obtener/devolver, desuscripción de eventos, referencias a recursos y política de transiciones de escena.
4. **Si mejora el frame time pero se rompe el gameplay, es un fallo.** La verificación cubre junto a rendimiento: regresiones de funcionalidad, calidad, memoria y carga. Muestras insuficientes o escenas distintas no son "paso": son "no comparable".
5. **Los huecos del reporte se escriben explícitamente.** Sin baseline, sin samples, sin datos de dispositivo → escribe "desconocido / sin verificar" y da el paso de completado. No disfrazes con lenguaje vago.

## Contrato de tarea

Registra lo siguiente. Solo pregunta de nuevo cuando un campo faltante cambie la siguiente jugada; en otro caso declara la hipótesis y continúa el análisis de solo lectura.

- Síntoma y expectativa: FPS bajo crónico, picos, carga, memoria, calor, consumo. Frame rate objetivo / presupuesto de memoria.
- Entorno: versiones de Unity y paquetes, render pipeline, plataforma, dispositivo, Development/Release, Editor/dispositivo real.
- Reproducción: escena, ruta de entrada, momento de aparición, reproducción garantizada, cold start o hot start.
- Permisos: análisis de solo lectura, parches permitidos, código de instrumentación, ejecución de CI.
- Aceptación: problema sentido por el usuario, presupuesto de rendimiento, restricciones de funcionalidad y calidad.

## Árbol de decisión de lectura del cuello de botella

```
El usuario reporta "va a tirones / lento / se calienta"
│
├─ 0. Confirma tres cosas: ¿qué tier de dispositivo? ¿en qué escena/acción
│     aparece? ¿crónico o picos? Si no reproduce, fija un caso mínimo de
│     reproducción antes de seguir con optimización.
│
├─ 1. Toma el baseline (frames normales vs frames anómalos de la misma escena)
│     avg/p95/p99/peak del frame interval + % de frames sobre presupuesto;
│     fija dispositivo/calidad/tipo de build/estado térmico.
│
├─ 2. ¿Main thread (CPU) alto?
│     ├─ sí → drill-down por self time: Update/eventos de scripts? Rebuild
│     │        de UI? Carga/IO? Física?
│     │        → routing por área: rendering(CPU) / ui / memory / loading /
│     │          anim / physics / scripts-gc / jobs-dots
│     └─ marcadores de espera altos (WaitForTargetFPS / Present / Gfx.WaitForPresent)
│           → espera, no trabajo. Ve a 3 y comprueba el lado GPU, o revisa
│             el frame rate objetivo / ajuste de VSync.
│
├─ 3. ¿GPU alta? (necesita timings de GPU o frame capture del vendor —
│     no lo infieras desde esperas de CPU)
│     ├─ fragment/banda (Overdraw, capas transparentes, post-proceso,
│     │     RT en alta resolución) → sección GPU de rendering.md
│     ├─ vertex bound (conteo de vértices, skinning, casters de sombra,
│     │     passes duplicados) → rendering.md / anim.md / physics.md
│     └─ Clocks × frame rate objetivo supera el presupuesto del dispositivo
│           → trata por tier de cycles (thresholds.md §2)
│
├─ 4. Tipo memoria/carga (OOM, picos, demora de carga, hitch de primer uso)
│     → memory.md / loading.md. Picos/fugas de GC → scripts-gc.md
│
├─ 5. Tipo calor/throttling (empeora conforme se juega)
│     → sección térmica de profiling.md: carga alta crónica vs thermal
│       throttling; el downgrade dinámico de calidad necesita orden e
│       histéresis.
│
└─ 6. Lectura tras la captura (medición → siguiente jugada; no la queja
      del usuario)
      ├─ p99 sobre presupuesto pero avg normal → tipo picos: sección GC de
      │     scripts-gc.md + sección de warm-up de loading.md
      ├─ frame interval alto en general → tipo carga crónica: vuelve a 2/3 y
      │     drilla el lado CPU o GPU
      ├─ Clocks × frame rate objetivo superan el presupuesto del dispositivo
      │     → tratamiento por tier de cycles en thresholds.md §2
      └─ % de frames sobre presupuesto alto pero avg/p95 normales → tipo
            evento disperso: alinea la línea de tiempo, busca costos únicos
            (carga / GC / compilación de shader)
```

Detalle de lectura, diferencias de métricas entre plataformas y lista de trampas de medición: [profiling.md](references/profiling.md). Si un número parece raro, descarta primero los factores de entorno (Editor, Deep Profile, temperatura, tipo de build, definición de la métrica) antes de culpar al cuello de botella. Las muestras reales fuera de las ramas anteriores se registran aparte como **datos out-of-framework**: no se usan para la decisión de routing de ese paso, pero sí se anotan en la conclusión con nota.

## Conclusión de entrega

Tras el trabajo de optimización, entrega en este orden:

1. Estado de la causa raíz en una frase: confirmada / hipótesis de alta confianza / solo candidata.
2. La mejor evidencia y su alcance.
3. Qué cambió realmente y el riesgo de comportamiento.
4. Datos antes/después bajo las mismas condiciones. Sin datos: "sin verificar", explícito.
5. La siguiente jugada mínima — no un "sigue optimizando" genérico.

## Routing por área

| Síntoma/tarea | Leer primero | Luego |
|---|---|---|
| CPU de main thread alta, hotspots de Update/scripts | [rendering.md](references/rendering.md) sección CPU | [scripts-gc.md](references/scripts-gc.md) |
| GPU alta, fill rate/banda, Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) métricas por plataforma |
| Stutter de UI, rebuild, atlases, listas scrolleables | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) sección batching |
| Crecimiento de memoria, fugas, texturas, picos de carga | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) sección GC |
| Carga lenta, particionado de AB, primer frame, warm-up | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| GC.Alloc alto, heap Mono, Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| Computación homogénea masiva, Job/Burst, backend IL2CPP | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| Costo de animación, skinning, muchos personajes | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) batching e instancing |
| Costo de física, colliders, vehículos, sync de red | [physics.md](references/physics.md) | — |
| Calor, throttling, calidad dinámica | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| Definición de umbrales, benchmarks, comparación de aceptación | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| Diseño cache-friendly: AoS/SoA, orden de traversing, prefetch, divergencia de ramas y vectorización SIMD | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 | [jobs-dots.md](references/jobs-dots.md) §3.1, §7 |
| Miss alto de caché de texturas, elección de TextureArray y sus modos de fallo, elección de herramientas de cache-miss | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §2, §3 | [thresholds.md](references/thresholds.md) §10 umbral L1 miss |
| Armónicos esféricos: PRT/light probes/SH lighting y vectorización de EvaluateSH9 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §4 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 capa SIMD |

## Disciplina de umbrales

1. Todos los números de [thresholds.md](references/thresholds.md) son **valores referenciales empíricos** — ni hechos del proyecto ni garantías del motor.
2. Antes de citar un umbral, re-verifícalo con el **tier de dispositivo objetivo, nivel de calidad y versión de Unity** del proyecto. Distintos tiers (low/mid/flagship) aplican filas distintas.
3. Los umbrales **generan hipótesis y ordenan los chequeos**; no son conclusiones. La conclusión exige medición del propio proyecto.
4. Los criterios de aceptación salen del baseline propio: comparación antes/después con mismas condiciones con avg/p95/p99/peak + regresión de funcionalidad y calidad; nunca solo el promedio.

## Índice de recursos

> Las rutas relativas son relativas a este directorio (`locales/es/`).

- `references/thresholds.md` — Tabla de referencia de umbrales por área (renderizado CPU/GPU, UI, memoria/carga, GC/Mono/Lua, animación, física). Incluye red lines de lectura de reportes y definición de gates de CI, notas de deduplicación de métricas y el complemento de miss L1, con punto de re-verificación en cada fila
- `references/profiling.md` — Protocolo de captura en dispositivo real, diferencias de métricas entre plataformas, lista de trampas de medición, flujo de lectura del cuello de botella, thermal throttling y calidad dinámica, aceptación y gates de CI
- `references/rendering.md` — Renderizado CPU/GPU: descomposición en cuatro tramos, sistemas de culling e impostors, trade-offs de batching vs instancing, SRP, Overdraw/transparentes/post-proceso, arquitectura GPU y banda, sombras e iluminación
- `references/ui.md` — UGUI/FairyGUI/NGUI: mecánica de rebuild, división de Canvas, atlases, ScrollRect, Mask, texto
- `references/memory.md` — Clasificación de métricas de memoria, memoria de texturas y formatos de compresión, trade-offs de memoria de audio, ciclo de vida y reference counting de assets, object pooling, auditoría de assets
- `references/loading.md` — Particionado de AssetBundles y dependencias, estrategia de tablas de configuración, descomposición del pipeline de carga y async, streaming de meshes en mundo abierto
- `references/scripts-gc.md` — GC/Mono/Lua: hotspots de asignación, patrones de fuga, overhead del bridge, ffi/JIT, prefetch y batching en el scan de GC
- `references/jobs-dots.md` — Modelo de ejecución de Job/Burst/DOTS y prerequisitos de decisión, disposición de datos cache-friendly, condiciones límite de AoS/SoA, ingeniería IL2CPP/AOT
- `references/anim.md` — Composición del costo de animación, optimización de skinning a nivel de patch y las tres rutas de arquitectura (texture skinning / instancing / DOTS), máquina de estados de Animator, partículas
- `references/physics.md` — Factores del costo de física, amplificación por catch-up, colliders/destrucción/vehículos, física × sync de red
