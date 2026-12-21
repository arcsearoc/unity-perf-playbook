# Tabla de Referencia Rápida de Umbrales de Performance Unity (Valores Empíricos Generales)

> **Regla de uso**: cada entrada es un **valor de referencia empírico, no un hecho del proyecto** — antes de citarlo, re-verifícalo contra la tier de dispositivo objetivo, la tier de calidad y la versión de Unity del proyecto actual, y establece tu propio baseline en el hardware objetivo siguiendo el workflow de baseline de auto-test de profiling.md. La columna "Naturaleza" clasifica cada umbral: medido en móvil / benchmark de industria / cifra de reporte / práctica de ingeniería / regla de decisión.

## 1. Rendering, Lado CPU

Para medidas de optimización ver rendering.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| DrawCall/Batch | ≤250 | No indicado | Umbral recomendado de industria | Juzga la tier junto con la cifra de rango principal DC de baja-end |
| Rango principal DC (escena incluida) | [0, 150] | Device baja-end | Medido en móvil | Lee el rango principal del reporte, no el pico |
| DC total (escena incluida) | [0, 200] solo referencia, no un valor seguro | No indicado | Referencia medida | Correlaciona con el tipo de bottleneck, no absoluto |
| Pico de triángulos de escena | < 100k (tasa de aprobación solo 35.6–55.2%) | No indicado | Benchmark de industria | Tasa de aprobación baja = un "ítem frecuentemente pasado por alto" |
| Share de tiempo de Culling | Mantener dentro de 10%–20% | No indicado | Práctica de ingeniería | Anormalmente alto → chequea jerarquía/conteo de elementos |
| Overhead de escucha CullingGroup | 4000 instancias ≈ 2ms | Device rango medio | Medido en móvil | La extrapolación lineal por conteo de instancias necesita medición |
| Triángulos por mesh skinned | < 1500 tris | No indicado | Práctica de ingeniería | Vinculado al costo de skinning de animación |
| Conteo de SkinnedMesh clase MOBA | 90–110 como la frontera | No indicado | Referencia medida | Específico de género, referencia clase MOBA solo |
| Tiempo de rendering de partículas | < 3ms; ≤10 DC por skill | No indicado | Medido en móvil | Umbral de conteo de particle systems ver §2 |
| Límite de vértices de static batching | 65535 (split arriba) | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Los índices 32-bit son un caso aparte |
| Capas de splat (terrain) | < 3 | No indicado | Práctica de ingeniería | No indicado |
| Límite UBO de GPU Instancing | 16KB → 128 instancias | Devices clase rango medio | Medido en móvil | El tamaño UBO varía por device |
| Costo runtime de visibilidad dPVS | 2–3ms e inestable | No indicado | Referencia medida | No indicado |
| Tiempo de rendering transparente/opaco | Transparente 1–6ms; opaco 2.7–4.4ms | No indicado | Medido en móvil | El transparente oscila ampliamente, correlaciona con Overdraw |
| Share de tiempo ShadowMap/post-proceso | Sombra ≈ 7% del rendering, post 13% | No indicado | Cifra de reporte | Cifras basadas en share |
| Pico de chunk único de Shader.Parse | 200ms+ | No indicado | Medido en móvil | Múltiples fuentes coinciden en la magnitud |
| Invocación única de Shader.Parse | 22.5–56.5ms | Benchmark de industria (2018) | Benchmark de industria | Benchmark anual, re-verificar por versión actual |
| Llamadas a FixedUpdate.PhysicsFixedUpdate | 1–3 por frame preferido; 17 en un frame = tope de catch-up default | No indicado | Cifra de reporte | Cuanto más laggea el proyecto, más llamadas de física — el tiempo de física es un resultado, no una causa |

## 2. Rendering, Lado GPU

Para medidas de optimización ver rendering.md; reglas de lectura de reportes ver §8 y profiling.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Overdraw (multiplicador de fill) | Multiplicador de fill promedio >3 necesita atención (relaja a 4 con un skybox); frame single >5 serio | No indicado | Medido en móvil | Cifra de reporte en la fila siguiente |
| Overdraw | ≤ 5 | No indicado | Cifra de reporte | Misma familia, medida distinta a la fila de arriba |
| Decisión GPU Bound | GPU Clocks × framerate objetivo ≥ frecuencia máxima GPU × 80% → juzga GPU Bound | No indicado | Regla de decisión | Alta presión de CPU enmascara la presión de GPU; un wait marker ausente ≠ sin presión |
| Presupuesto de cycles GPU | Frecuencia nominal × framerate objetivo = techo teórico, luego ×80% para presupuesto térmico (p. ej. Mali-G76 720MHz@30fps = techo 24M cycles/frame, luego ×80% por calor; 902MHz@120fps ≈ 7.5M → ×80% ≈ 6M cycles/frame) | Devices móviles (no pueden sostener la frecuencia nominal) | Regla de decisión | Clocks no comparables cross-device/arquitecturas; fija un device de test estándar por tier |
| Lectura de Fragment Shaded | 35M–50M/frame ÷ 2.5M píxeles (1080×2400) ≈ 14–20 pantallas → chequea draws repetidos y fullscreen passes | No indicado | Regla de decisión | Convierte a conteos de pantalla a la resolución real |
| Conversión de conteo de pantalla con upscaling on | Convierte por resolución de render (no resolución de output); cuenta el pass de reconstrucción + bandwidth de history RT por separado, no evalúes por píxeles de output | No indicado | Regla de decisión | Selección e interacciones ver rendering.md §3.4 |
| Read Stall / Write Stall | Cada uno < 5% | No indicado | Cifra de reporte | Read alto → presión de bandwidth; Write alto → encoge meshes/controla framebuffer |
| Pico de conteo de particle systems | ≤ 600 (baja-end) / ≤ 1000 (media/alta-end) | No indicado | Benchmark de industria (la cifra de reporte coincide) | Conteo de partículas misma pantalla ver fila de partículas en §4 |
| Playing particle systems (pico de frame) | ≤ 50 (media/baja-end, base Active) | No indicado | Cifra de reporte | Lee junto con "particle rendering <3ms" |
| Ratio de primitivas visibles | Escenas 3D idealmente ≥50% (alrededor de la mitad de las caras de la mayoría de los modelos se culean por orientación); muy por debajo = meshes grandes de terrain/edificio sin splitear | No indicado | Regla de decisión | No indicado |
| Tope convencional de spec de RT | 1920×1080, ~2M píxeles, 32-bit | No indicado | Práctica de ingeniería | Clocks normales pero bandwidth alto → chequea textures (payoff de Mipmap > compresión) y RTs |
| Reserva de headroom térmico | Reserva 35% de performance (un objetivo de 30fps debe poder renderizar 40) | Devices móviles (el bottleneck de bandwidth varía por modelo de GPU, sin umbral universal) | Práctica de ingeniería | Convierte objetivos de framerate para escenarios de thermal throttling |

## 3. UI / UGUI

Para medidas de optimización ver ui.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Latencia de apertura de pantalla UI (tap → interactivo) | < 200ms (baseline de predicción) | No indicado | Práctica de ingeniería | Espera end-to-end incluyendo instantiación + data binding + rebuild de primer frame; sobre presupuesto → descompón la cadena de carga por loading.md primero, recién chequea tiempo de rebuild (tiempo de CPU de UI, filas siguientes) |
| UI DrawCall (pico de UI móvil) | < 40 (línea roja) | Móvil, momento de switch de pantalla | Medido en móvil | La base de medida DC usa Total Batches; no compares contra DrawCall del Profiler |
| Objetivo DC de pantalla única UI | 20–30 (<3ms alcanzable yendo 64→30) | No indicado | Práctica de ingeniería | Más allá chequea CanvasBatchIntermediateRenderer.RenderSubBatch |
| UI DrawCall de combate | 40–50 mejor | No indicado | Cifra de reporte | Tier relajado para escenas de combate |
| Vértices por Canvas | < 1000 no necesita split; 2000+ splitea | No indicado | Medido en móvil | Calibra con instancias de skill-panel/quest-panel |
| Tiempo de CPU de UI | Rango preferido 0–5ms (caso 0–8.9ms) | No indicado | Medido en móvil | PutGeometryJobFence + WaitingForJob altos como un pair = espera de rebuild sub-thread |
| Share de overhead de Culling de UI | 10%–20% | No indicado | Práctica de ingeniería | Anormalmente alto → chequea jerarquía/conteo de elementos |
| Heap de memoria UI (UGUI) | ≤ 3MB | No indicado | Medido en móvil | Heap de 1.3MB sobre 29000 frames es una muestra sana |
| Heap de memoria UI (NGUI) | Total ≤ 30MB, empuja a 20MB | Asignación acumulada durante testing | Medido en móvil | Los mesh buffers de NGUI son inherentemente más grandes, relaja por un orden de magnitud |
| Memoria de font texture | < 10MB (dos sets de font en +50MB cada uno es un contra-ejemplo) | No indicado | Medido en móvil | Evita atlases de font dedicados para texto artístico/impacto |
| Vértices por elemento de texto | > 300 verts rompe batching (caso DC 2→7) | No indicado | Medido en móvil | Tope de 300 vértices de dynamic batching; Outline/Shadow multiplican vértices de texto |
| Costo-efectividad de mover sprites chicos a dynamic atlas | Vale a ~20 DC de interleave; no por debajo de 10 DC | No indicado | Práctica de ingeniería | P. ej. interleave de teamfight clase MOBA de 10 jugadores |
| Tiers de tamaño de atlas | Persistente/común 2048/4096; por feature ≤1024; sube a 2048 solo a 3×1024 | No indicado | Práctica de ingeniería | Parte de las convenciones de división de atlas; cuadrado + potencia de 2 (hard requirement PVRTC) |
| Conteo de Atlas misma pantalla | ≤ 2 | No indicado | Cifra de reporte | No indicado |
| Utilización de atlas | > 65% | No indicado | Práctica de ingeniería | Share bajo de píxel efectivo = memoria/bandwidth de sampling desperdiciada; mergea atlas chicos o aprieta las convenciones de atlas |
| Estimación GC Alloc de Text vacío | Contado a 50 caracteres | No indicado | Cifra de reporte | Base de estimación de reporte |
| Updates de texto de alta frecuencia HUD NGUI | 600 texts en pantalla, updates al 1%–5% de frames tras throttling aceptable | No indicado | Medido en móvil | Throttlea updates por threshold de distancia de movimiento |

## 4. Memoria y Carga de Assets

Para medidas de optimización ver memory.md / loading.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Reserved Total | 150MB (sub-asignaciones: textures 50 / meshes 20 / animation clips 15 / audio clips 15 / heap Mono 40 / otro 10, MB) | Juegos Unity mainstream (contando 512/768MB Android baja-end) | Benchmark de industria (cifras 2016) | Excluye fonts complejos y Text Assets, cuenta por separado por proyecto |
| Límite PSS de canal | < 200MB | Canales Android | Benchmark de industria | Los requisitos de canal cambian a través de los años |
| Presupuesto de texture | 50MB (caso 87MB→50MB) | No indicado | Práctica de ingeniería | Preferir estricto sobre laxo durante desarrollo |
| Benchmark de payoff de memoria de font | Assets de font chino 50MB→<10MB (umbral de font texture <10MB ver §3) | No indicado | Medido en móvil | No indicado |
| Memoria de tablas de config | ≤ 20MB (residencia de heap) | No indicado | Práctica de ingeniería | Estrategia: elección de serialización + object pool + deep capture en modo Mono |
| Streaming Budget | Default 512MB; media/baja-end real ~200MB; tiers: alta 512MB–1GB / media 200–300MB / baja 100–150MB | Por tier de device | Práctica de ingeniería | Mismos valores que la fila de tier de device |
| Memoria de web-game WebGL | ≤ 256MB (tope de asset single ≤1MB) | WebGL | Medido en móvil | Tier específico de WebGL |
| Memoria de device ES2.0 vs ES3.0 | ~200MB vs ~600MB (medido) | No indicado | Medido en móvil | Brecha de tier de graphics API |
| Línea de crash de device iOS 4GB+ | 1.8GB (el entitlement Increased Memory Limit sube a 2.3GB) | iOS | Benchmark de industria | os_proc_available_memory |
| Share de crash de todos los devices iOS | Macro: RAM 256MB→49–51%, 512MB→53–63%, 1GB→57–68%, 2GB→68–69%, 4GB→77%, 6GB→81%; excepciones iPhone X=50%, XR=63%, serie 11=54–55% | Modelos de device iOS | Benchmark de industria (stats históricas) | Data histórica, retestear en modelos nuevos |
| Umbral de crash Jetsam iOS | Usualmente <3GB y preciso al trigger; stress-test con presupuesto 3–4GB durante desarrollo | iOS | Medido en móvil | Complementa la tabla de modelos de arriba |
| Páginas 16KB Android | Desde 2025-11-01 Google Play mandate soporte de páginas 16KB para apps 64-bit de Android 15+ | Android 15+ | Política de plataforma | Engines viejos: adaptación menor de .so, sin upgrade necesario |
| Tope de granularidad AB | ≤1MB (cifra pre-5.3, relajable tras LZ4) | No indicado | Práctica de ingeniería | Basado en la inflación 4–5× de WebStream |
| Archivo single de mini-game | 2–5MB recomendado (tope teórico 100MB); 10 downloads concurrentes | WeChat mini-games | Límite de plataforma | El overflow se encola |
| Overhead fijo de SerializedFile Android | 512KB/archivo; 160 archivos = 80MB | Android 5.3–5.5 | Medido en móvil | No indicado |
| Objetivo de merge de AB | Promedio 100KB, ~10k archivos (1GB / 20k archivos mergeados es aceptable) | No indicado | Práctica de ingeniería | No indicado |
| Memoria de header LZ4 | 2.5MB (un bundle con 7000+ materials) | No indicado | Medido en móvil | No indicado |
| Piso de redundancia AB | 2% (del tamaño real, criterio Diff Patch) | No indicado | Práctica de ingeniería | No indicado |
| Pico de conteo de asset | Conteo máximo del mismo asset en el mismo frame >1 → sospecha de redundancia; 2–3 en práctica = redundancia sospechada | No indicado | Regla de decisión | Convergente de dos fuentes |
| Share de bundles con redundancia | 1/5 (across 411 inspecciones) | No indicado | Medido en móvil (baseline estadístico) | No indicado |
| Llamada single de RUUA (UnloadUnusedAssets) | 300–2000ms; aceptación de optimización 200→50ms (Snapdragon 865) | No indicado | Medido en móvil | Intervalo de trigger manual clase MMO 5–10 minutos; llamadas regulares de alta frecuencia son un culpable común de tiempo de carga |
| Inflación de descompresión WWW WebStream | 4–5× (1MB AB → WebStream 5–6MB, ratio LZMA 20–25%); memoria iOS WWW vs LoadFromFile difiere 2× | No indicado | Medido en móvil | Mitigación = LoadFromCacheOrDownload/CreateFromFile |
| Brecha de memoria LZ4 vs LZMA | ~200MB (medido) | No indicado | Medido en móvil | No indicado |
| Overhead extra de Mipmap | ×1.33 | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Mipmaps en UI son puro desperdicio; ordena por Mipmap para encontrar UI |
| Read&Write habilitado | Memoria de texture ×2 | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | No indicado |
| Decode ETC2(GLES2)/ASTC+NPOT | Degradar a RGBA32, memoria ×4 | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Costo de una elección de formato errónea |
| Gobernanza de Mesh de escena | Escala 200MB triggera dos reglas de Memory Pool (tope de pool + limpieza por timeout) | No indicado | Práctica de ingeniería | No indicado |
| Heap Mono desperdiciado | Idle = Reserved − Used; divergencia a largo plazo de las líneas azul/morado = heap desperdiciado residente (caso 40MB) | No indicado | Medido en móvil | Evita asignaciones grandes one-shot inflándolo |
| Payoff de fix manual de redundancia de texture UI | 50–60MB → 20–30MB | No indicado | Medido en móvil | Referencia de magnitud de payoff |
| Línea de seguridad PSS | RAM≤4GB → PSS≤2GB; devices 4GB con PSS>2000MB carry riesgo de crash; share de sesión PSS≥2000MB >30% = warning | Live monitoring Android | Cifra de live-monitoring | Cifra de monitoreo de nivel de producto |
| Línea roja de power | Promedio de teléfono ~3000mW, pico <4500mW (caso máximo 12115mW); bandwidth GPU 7–9GB/s significa calor significativo | Live monitoring de teléfono | Cifra de live-monitoring | Referencia de atribución de calor |
| Conteo de partículas misma pantalla | ≤ 400 (recomendación misma pantalla); spec de arte: ≤50 por emitter, ≤500 misma pantalla | No indicado | Práctica de ingeniería | Un single prefab con 100–200 particle systems ya es inadecuado (Update ~5ms de escala) |
| Planos de clipping de cámara | 0.1–2000 destroza la precisión de depth de baja-end | No indicado | Práctica de ingeniería | No indicado |

## 5. GC / Mono / Lua

Para medidas de optimización ver scripts-gc.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Pico de heap Mono total | < 40MB | Juegos móviles | Umbral de alta frecuencia de industria | El umbral de alta frecuencia de toda la tabla; también ver fila de sub-asignación en §4 |
| Tope recomendado de heap Mono (línea de deep-test) | ≤ 80MB (arriba → deep-test en modo Mono) | No indicado | Cifra de reporte | Una medida distinta a la línea roja de 40MB |
| Línea de release de heap Mono (CI) | ≤ 300MB | No indicado | Gate de release CI | Gate de lanzamiento, no la línea roja diaria |
| Intervalo de trigger de GC | ≥ 1000 frames/llamada (abajo = asignando demasiado a menudo) | No indicado | Benchmark de industria (tasa de aprobación 2018 solo 23.2%) | GC manual no recomendado; semántica de doc = devuelve al OS solo tras seis scans que no encuentran nada |
| Asignación de heap single | >2MB vigilar / >8MB evitar (fatal); prioriza asignaciones chicas por frame | No indicado | Práctica de ingeniería | Las asignaciones grandes inflan el pico sin volver |
| Top10 asignaciones combinadas | < 50MB / 10k frames (promedio por 10k frames) | No indicado | Umbral recomendado de industria | No indicado |
| Tasa de fragmentación GC | ~51% (casos 112/219, baseline de ratio residente/Reserved) | No indicado | Medido en móvil | Un baseline, no una línea roja |
| Conversión de tasa de asignación | 1KB/frame@60fps = 3.6MB garbage/minuto | No indicado | Base de conversión | No indicado |
| Asignación de coroutine | 10 coroutines@60fps = 9.6KB/s (`new WaitForSeconds` tipo) | No indicado | Medido en móvil | No indicado |
| Asignación de closure lambda | 104B/llamada | No indicado | Medido en móvil | Magnitud medida a nivel IL |
| Asignación de closure Find | 2.5KB/llamada | No indicado | Medido en móvil | Callback capturando una variable de loop |
| Asignación de concatenación de string | 5KB/frame (caso con otras asignaciones acumulando >90MB/10k frames) | No indicado | Medido en móvil | Hotspot de alta frecuencia |
| Conversión UsedHeapSize | ≈ 10× ManagedObjectSize | No indicado | Cifra de reporte | Base de estadísticas de ToLua |
| Parámetros generacionales SGen | Nursery 4MB / umbral de object grande 8KB / >1MB pedido al OS y devuelto tras limpieza | Mono 3.2+ (SGen) | Comportamiento de versión del engine (verificar contra versión objetivo) | Contrasta con Boehm para explicar "el heap Unity no devuelve memoria" |
| Caso de inflado ReservedUnUsedSize | Escala 2GB (Mono no devolviendo tras una asignación grande inflar el pico) | No indicado | Medido en móvil | Común durante carga de config/navmesh de terrain |
| Punto ciego de fragmentación de reporte de memoria | Los reportes excluyen fragmentación; la brecha vs el heap real puede llegar a 400MB | No indicado | Cifra de reporte | Juzga umbrales con Profiler.GetTotalReservedMemoryLong |
| Rework de método de export y ffi | 903→304ms (~66% ahorrado por rework de export); llamadas ffi directas hasta 200ms | PC (i7-4770) | Medido en PC (re-verificar en device) | Llamadas Lua→C# de millón; el payoff de ffi depende del estado de JIT (ver scripts-gc.md §6); params ≤4 |
| Modo LuaJIT Interpreter | 3–8× más rápido que Lua vanilla; degradación 100× en fallo de JIT | No indicado | Medido en móvil | Referencia de selección de hot-update |
| il2cpp.so vs libmono | 40MB vs 3MB | Android | Medido en móvil | Brecha de tamaño de backend |
| Overhead de cómputo IL2CPP | Promedio 1.5–2× (medido 3×+, misma magnitud) | No indicado | Medido en móvil | Trade-off de backend |
| Magnitud de speedup Burst/Job | Lookup 16× (2.89→0.045ms); Burst hasta 30% más rápido que C++ | No indicado | Medido en móvil | No indicado |
| Comparación de tamaño de tabla vacía | Lua Table 56B vs object Il2Cpp 72B | No indicado | Medido en móvil | Costo de object de runtime mixto |
| Tablas de config Lua | Tres estructuras 95/65/24KB; <1/2 tamaño tras compresión; MAXVARS=200 tope local por scope | No indicado | Medido en móvil | Ratios de parseo de serialización 10:4:3 vs Parse |
| Tiempo de lógica por battle de server | ≤20ms/battle (50ms→13 battles/8 cores modelo de costo) | Frame sync de server | Práctica de ingeniería | No indicado |
| Determinismo de frame sync | Corre 10k veces con inputs idénticos; ≥5 desyncs (0.05%) deben fijarse | Frame sync | Práctica de ingeniería | No indicado |
| Criterio de fuga Destroyed | Conteo Destroyed trending a 0 mientras sube persistentemente = señal de fuga | No indicado | Cifra de reporte | Localiza vía el método de tres snapshots del complemento |
| Topes de parámetros GOAP | Conteo de atomic state ≤64 (long bitmask); maxNodeSize de A* default 200 | No indicado | Práctica de ingeniería | No indicado |

## 6. Animation

Para medidas de optimización ver anim.md / physics.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Tiempo de CPU de animación (cuatro métricas) | Pico de clip count / Animator.Update / Animation.Update / update de SkinnedMeshRenderer — chequea el rango principal 5%–95%, todos <3ms | No indicado | Medido en móvil | No un punto single de promedio, guarda contra colas largas escondiéndose en promedios; separa Legacy/Mecanim primero |
| Medida de memoria de AnimationClip | BlobSize (= Inspector Size) es la referencia confiable de device; lectura del Editor = serializado + source file doble, no confiable | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Toda conclusión de memoria debe retestearse en device |
| Opción de compresión de AnimationClip | Optimal vs None: 92KB vs 409KB (medición 10-AB) | No indicado | Medido en móvil | No indicado |
| Formato de compresión AB de animación | LZ4 vs LZMA tamaño 10× (800K+ vs 60K) | No indicado | Medido en móvil | No indicado |
| Payoff de compresión Precision/KR | Animación 133s 31MB→KR 8MB→corte adicional de precisión 3MB (~90% ahorro total) | Animación importada FBX | Medido en móvil | Los clips auto-construidos lo saltan; Humanoid gana poco (Muscle space ya compacto) |
| Payoff extra de precisión f3 post-proceso | Sobre Optimal, dropping scale curves + precisión f3 ahorra otro ~40% | Igual que arriba | Medido en móvil | Implementado en OnPostprocessModel |

## 7. Physics

Para medidas de optimización ver anim.md / physics.md.

| Métrica | Umbral de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Promedio CPU de Physics.Simulate | < 3ms (también chequea el rango principal 5%–95%; caso 0.1–3.5ms ya alto) | Juego móvil de cartas turn-based, ejemplo de device baja-end | Medido en móvil | Un promedio normal ≠ sin problema |
| Conteo de Rigidbody (móvil) | < 50 | Móvil | Medido en móvil | No indicado |
| Conteo de collider static | < 100 (menos es mejor) | No indicado | Medido en móvil | Un Collider con un Rigidbody = dynamic |
| Conteo de collider dynamic | < 100 (menos es mejor) | No indicado | Medido en móvil | No indicado |
| Benchmark de colisión mutua de 100 rigidbody | Baja-end < 10 frames = señal sobre presupuesto | Device baja-end | Medido en móvil | Confirma con el Profiler que la física es el bottleneck real primero |
| Parámetro FixedTimestep | Default 0.02 / Maximum Allowed 0.333 (hasta 17 llamadas por frame); sin física del todo → 0.05 o 0.1; física ligera prueba 0.033/0.05 | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Cambiar el step afecta la frecuencia de FixedUpdate |
| Llamadas de convergencia MaxTimestep | 333→100ms cortó llamadas de física 17→5 | No indicado | Cifra de reporte | La amplificación de catch-up es el driver de "la física se laggea → más laggea" |
| ContactOffset | Default Unity 5.x 0.01; dos colliders dentro de la suma de Offsets cuentan como touching | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | Valores más chicos angostan la frontera de contacto |
| Subshatter Steps de destrucción 2D | ≤ 2 (usualmente 1); sin shattering realtime en runtime (pre-genera) | No indicado | Medido en móvil | La generación realtime causa hitches de SendMouseEvent + tiempo de UnloadUnusedAssets |
| Tope misma pantalla de Deform | Dependiente de device: Mi 8 45 units stable ~59fps; Galaxy S6 cae desde 30, ~27fps a 45 | Medición de device | Medido en móvil | N deformers = N copias de mesh, chequea memoria |
| Iteraciones Gauss-Seidel | 10+ | Cloth | Práctica de ingeniería | No indicado |
| Parámetros PhysicalQuery | Bucket1 oversized threshold 100m; leaf capacity 8; Dirty Grid Cell 1000/coverage 16/overlap 32; shape efficiency Sphere>Capsule>Box>>Convex>>>>TriangleMesh | No indicado | Comportamiento de versión del engine (verificar contra versión objetivo) | No indicado |

## 8. Líneas Rojas de Lectura de Reportes

Líneas rojas generales para reportes de device / lectura del Profiler; recolección de baseline y workflow de auto-test en profiling.md. Reglas de decisión del lado GPU (GPU Bound / Fragment Shaded / Read&Write Stall / conteos de partículas) ver §2.

| Métrica | Umbral/medida de referencia | Plataforma/tier | Naturaleza | Notas de re-chequeo |
| --- | --- | --- | --- | --- |
| Definición de frame jank (tracking de framerate) | >83.33ms (baseline de frame-time de 30fps) y >2× el promedio de los 3 frames previos | No indicado | Cifra de reporte | Los umbrales cross-tool no son interconvertibles |
| Puntos clave de hitch | Tiempo total de llamadas de función dentro de frames jank > 41.67ms | No indicado | Cifra de reporte | No indicado |
| Definiciones de tier de jank | Jank = frame time >2× promedio de 3 frames previos y 83–125ms; BigJank > 125ms | No indicado | Cifra de reporte | Los hitches de UI tienen un umbral separado de 400–700ms |
| Gate de release CI | FPS≥28 · jank rate≤5% · memoria≤3GB · heap Mono≤300MB; fail = bloqueado de submission | No indicado | Gate de release CI | Bloqueo directo de CI |
| Alerta de regresión CI | FPS cae >5% / jank rate sube >3% / heap Mono crece persistentemente sin converger en un período fijo → alerta | No indicado | Gate de release CI | Patrulla de fugas: no-convergencia por N días consecutivos → abre un ticket |
| Brecha PSS−Reserved | Ensanchándose persistentemente = memoria de capa de engine sin trackear (Native Heap/cache de driver/SDK/file mappings) creciendo | No indicado | Cifra de live-monitoring | La comparación PSS cross-device engaña (devices de 16GB pueden mostrar PSS decenas de MB más alto que 6GB — normal) |
| Trampa de escalera PSS VRAM | Android 10/11 refresca PSS solo cada 5 minutos tras el boot → un salto grande debe trackearse 5 minutos atrás | Android 10/11 | Cifra de live-monitoring | Timing de sampling: solo los dumps manuales capturan detalle de frame completo |
| Share de overhead de industria (2018) | Rendering + UI + lógica accountan por 80% del costo | Benchmark de industria | Benchmark de industria | Benchmark anual |
| Benchmark DC/triángulo de industria (2018) | DrawCall P95<200; Triángulo<200k (pico MMO 250k+) | Benchmark de industria | Benchmark de industria | Una medida distinta a la recomendación ≤250 de §1 |
| Tasa de fuga de industria (2018) | 55% (las referencias Lua la causa principal) | Benchmark de industria | Benchmark de industria | No indicado |
| Utilización de render de texture (2018) | Promedio de 50 proyectos profundamente optimizados: 18% falló; 40% cargado pero nunca renderizado | Benchmark de industria | Benchmark de industria | Métrica de densidad de render: el desperdicio de vértice/píxel es cuantificable |
| Tabla de umbrales de spec de asset artístico | Total de escena 50–60k tris / máx 100k; modelo single 300–1500 tris; DC por escena ≤50, total ≤250; hero ≤1500 / boss ≤2000 / elite ≤1000 / normal ≤800 tris; huesos 30–35, más allá de 40 con cuidado; textures escena RPG rango medio 256, personaje 128–256; partículas ≤50 por emitter, ≤500 misma pantalla | RPG rango medio | Spec de arte | Principio de testabilidad: un spec que no se puede chequear programáticamente es un spec en blanco; baseline de 6000 frames cubre devices de 700 frames |

## 9. Notas de Convergencia y Deduplicación

Cuando el mismo umbral aparece en múltiples secciones, solo se mantiene una fila con las naturalezas listadas lado a lado; entradas principales convergidas:

1. **Pico Mono <40MB**: recolectado en §4 (sub-asignación) y §5 (primera fila), mantenido en la primera fila de §5. ≤80MB (línea de deep-test) y CI ≤300MB (línea de release) son **medidas distintas**, mantenidas como filas separadas.
2. **GC ≥1000 frames/llamada**: recolectado en práctica de ingeniería y el benchmark de industria 2018 (tasa de aprobación solo 23.2%), mantenido en una fila de §5.
3. **Asignación single 2MB/8MB**: recolectado dos veces, mantenido en una fila de §5.
4. **Top10 <50MB/10k frames**: recolectado dos veces, mantenido en una fila de §5.
5. **Conteos de partículas**: misma pantalla <400 (§4), pico de conteo de systems ≤600 baja-end / ≤1000 media-alta-end (§2), Playing/Active ≤50 (§2), spec de arte ≤50 por emitter (§4/§8) — magnitudes distintas, mantenidas en §2 (pico de conteo de systems/Playing) y §4 (misma pantalla 400/500) respectivamente; "particle rendering <3ms" se queda en §1.
6. **Familia de umbral DC**: recomendado de industria ≤250 (§1), rango principal baja-end [0,150] (§1), UI <40 línea roja / 20–30 zona sana / combate 40–50 (§3), spec de arte ≤50/250 (§8) — medidas distintas (DC de escena total vs DC de UI vs spec), cada una mantenida sin merge.
7. **Font <10MB**: recolectado en §3/§4, mantenido en §3; el benchmark de payoff de font chino 50MB→<10MB se queda en §4.
8. **Tablas de config ≤20MB**: dos filas de la misma fuente, mantenidas en una fila de §4.
9. **Tiers de Streaming Budget**: mismos valores dos veces, mantenidos en una fila de §4.
10. **Pico de conteo de asset >1**: misma medida dos veces, mantenida en una fila de §4.
11. **Overdraw**: multiplicador de fill >3 / frame single >5 (base medida) vs cifra de reporte ≤5 — misma familia, medidas distintas, mantenidas como dos filas en §2.
12. **Inflación WebStream 4–5× / ×1.33 Mipmap / redundancia 2%**: cross-recolectados dentro de §4, una fila cada uno.
13. **Cuatro valores de assessment de física** (Simulate<3ms / Rigidbody<50 / colliders static+dynamic <100): mantenidos como dos filas de §7 junto a la familia de tuning de parámetros de física (llamadas de convergencia MaxTimestep etc.) (valores de assessment vs tuning de parámetros).

**No recolectados**:

- La tabla de umbrales del lado Unreal (memoria utilizable de rango medio, presupuesto suave por frame de incremental-GC, conteos de threads de TaskGraph, etc.) es data de producto UE — excluida de las tablas Unity.
- Números de caso single (benchmarks de share de soft-shadow, timing de SSR, comparaciones de device Deform/Cloth, experimentos GC de punto single, etc.) son mayormente mediciones one-off más que umbrales citables; excluidos excepto filas dependientes de device (tope misma pantalla de Deform).

## 10. Umbrales Suplementarios

| Métrica | Umbral | Medida y dirección de troubleshooting |
| --- | --- | --- |
| Texture L1 Cache Miss | **< 15%** (tope recomendado) | Assessment de hit-rate de cache de texture GPU; cuando excede, chequea en orden: filtering de texture (deshabilita anisotropic/trilinear) → Mipmaps habilitados → formato de compresión (ASTC tiene un hit rate alto, ver memory.md §②). Trampa relacionada: los vecinos de TextureArray con IDs de texture distintos pueden drivinguear L1 Miss a 77% (mecanismo de fallo de TextureArray en cache-miss-and-simd.md §2). |

> Nota de recolección: añadida junto a la familia de umbral rendering-GPU de §2; sourced from mediciones de UWA GOL GPU Counter, no valores de documentación oficial de Unity.
