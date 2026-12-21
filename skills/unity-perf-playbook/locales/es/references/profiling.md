# Playbook de Profiling e Interpretación

> Este documento define un protocolo agnóstico de herramienta para captura, interpretación y aceptación de datos de performance. Aplica a Unity Profiler, Frame Debugger, RenderDoc, Systrace/perfetto, Instruments, herramientas de frame-capture de vendors GPU y la toolchain general. Sin dependencia de diagnósticos comerciales.

## 1. Clasificación del propósito de captura y checklist de comparabilidad

### 1.1 Dos propósitos de captura

| Dimensión | Captura diagnóstica | Captura de aceptación |
|---|---|---|
| Objetivo | Encontrar la cadena de llamadas y la causa raíz | Decidir si el problema mejoró y si se cumplen los objetivos |
| Build | Development Build + Profiler + stacks de llamadas de asignación + ProfilerMarkers custom | Un build Release cercano al ship real, con calidad y carga de gameplay reales |
| Autoridad numérica | Los valores absolutos no son evidencia de aceptación (la instrumentación trae overhead) | Válido como evidencia de aceptación y gate |
| Disciplina | Deep Profile off por default; añade unos cuantos markers cuando se necesitan cadenas de llamadas finas; registra el overhead de instrumentación — no confundas costo de captura con costo de juego | Mide primero con la configuración de ship; las capturas uncapped (frame-rate cap quitado) son solo para margen extra de análisis o separación de cuello de botella, no reemplazo de los resultados de ship-config |

Durante la captura diagnóstica, mantén samples pareados de frame normal/malo con números de frame, timestamps, escena e interacciones registrados, para comparación lado a lado. Los resultados del Editor son solo para localización; cuando el objetivo es Player móvil/consola/standalone, re-mide en el entorno correspondiente.

### 1.2 Checklist de comparabilidad (debe matchear antes/después y escribirse en el registro)

- Dispositivo: modelo, SoC/GPU, memoria, versión de OS, refresh rate, energía y modos de battery-saver.
- Build: versión de Unity, render pipeline y versiones de paquetes clave, tipo de build, backend de scripts (Mono/IL2CPP), ABI objetivo/graphics API.
- Carga: escena, save data, semilla aleatoria o script de replay, secuencia de interacción, ruta de cámara, conteos de objetos.
- Calidad: resolución, Render Scale, tier de calidad, VSync, targetFrameRate, toggle de resolución dinámica.
- Estado: cold/hot start, caché de assets, caché de Shader/PSO, estado de red y downloads.
- Captura: módulos de captura, método de conexión del Profiler, toggles de Deep Profile/allocation-call-stack.
- Entorno: temperatura ambiente, estado térmico del dispositivo, tareas en background, nivel de batería, debugger adjunto o no.

Cuando cambia cualquier factor clave, no computes un porcentaje de mejora directo — o re-captura el baseline o marca explícitamente "no comparable".

## 2. Procedimiento de captura en dispositivo y convenciones estadísticas

### 2.1 Procedimiento standard

1. **Escribe el test case y los criterios de paso primero**: un script de interacción repetible o replay, escena y estado inicial fijos, convención explícita de presupuesto y criterios de paso. P. ej. "replay de combate A, frame interval p95 ≤ el presupuesto para el frame rate objetivo, sin regresión funcional". El presupuesto viene del proyecto; sin presupuesto de proyecto usa `1000 / targetFrameRate` para convertir la baseline de frame-interval.
2. **Fija el entorno del dispositivo**: cierra apps en background no relacionadas y auto-updates del sistema, fija brillo, red, energía y modo battery-saver; registra batería inicial y estado térmico.
3. **Warm-up**: corre la ruta de gameplay para calentar cachés de assets, cachés de compilación JIT/driver y PSO. Prueba los problemas de cold-start como cold starts — los datos calientes no sustituyen.
4. **Captura formal**: cada round capturado de forma independiente; al menos 3 runs independientes por versión/candidato; cada round lo bastante largo para cubrir el ciclo completo del síntoma (un combate, un segmento de carga, un tramo sostenido de gameplay) — unos pocos frames no representan una sesión entera.
5. **Registra el mismo set de métricas cada round**: frame interval, memoria (convenciones de plataforma en §3), costo de CPU, opcionalmente energía y temperatura; los tests térmicos también necesitan tiempo suficiente de steady-state y estados térmicos iniciales matched.
6. **Principio de variable única**: cambia una variable mayor a la vez; cuando varias deban cambiar juntas, etiqueta el resultado como cambio combinado y no atribuyas ganancias a ítems individuales.
7. **Archiva**: conserva CSVs/traces crudos, frame captures, números de build y commits de código — no solo tablas resumen.

### 2.2 Convenciones estadísticas

Los datos por frame deben reportar al menos: **avg, mediana, p95, p99, peak (max)**, más el **ratio de frames sobre presupuesto** y el ratio de frames sobre 2×-presupuesto. Los percentiles usan interpolación lineal; chequea unidades (segundos vs milisegundos) antes de computar.

Header CSV recomendado (adapta a los nombres de columna de la herramienta, pero las columnas de frame number y frame interval son obligatorias):

```csv
scenario,frame,time_s,frame_ms,managed_bytes,unity_allocated_bytes
```

Disciplina de interpretación:

- **Una mejora de avg no debe enmascarar una regresión de p99**; a la inversa, mejoras de p95/p99 no prueban que todo el stutter se fue. Los problemas de stutter lideran con percentiles; los de throughput usan avg como secundario.
- Resume múltiples runs por separado y observa la estabilidad run-to-run; **runs con conteos de samples distintos splicados no pueden disfrazarse de réplicas independientes**.
- Los frame intervals vienen del timing de frame completo (incluye esperas y scheduling), no del costo unitario de CPU o GPU — no los leas directo como costo de renderizado.
- Los tests largos (10+ minutos repitiendo la misma carga) chequean si las curvas de memoria y frame-interval suben monótonamente, para investigación de fugas y acumulación térmica; los tests cortos de steady-state no sustituyen.
- Las estadísticas prueban el cambio en ese test case únicamente — no automáticamente la causa raíz, ni extrapoladas a todas las escenas y dispositivos.

### 2.3 Captura ligera de frame interval

Sin conectividad de Profiler, un colector mínimo en runtime (arrays pre-asignados, CSV volcado al final) soporta reproducción y comparación antes/después. Apta para regresión rápida y **no reemplaza** al Profiler, Frame Debugger, RenderDoc ni las herramientas GPU de captura de plataforma.

## 3. Convenciones de métricas por plataforma (iOS vs Android)

Alinea convenciones antes de la comparación cross-platform, o los números no son comparables.

### 3.1 Convenciones de memoria

- **iOS: Footprint es la autoridad**. Footprint = Dirty + Compressed, la métrica recomendada por Apple; tocar el Limit dispara memory warnings hasta el kill OOM; Resident = Footprint + Clean, y las páginas Clean se rescinden primero — así que lee la presión desde Footprint, no Resident. En el VM tracker, las regiones clase IOKit corresponden a memoria del driver gráfico (RT/texturas/meshes); las grandes regiones anónimas de asignación aproximan el heap managed. Nota: los cambios de convención por versión de sistema (si cuenta el espacio kernel) hacen que las lecturas de "la misma máquina" salten.
- **Android: PSS es la autoridad**. Cuatro métricas, VSS ≥ RSS ≥ PSS ≥ USS; PSS proratea las páginas compartidas — no perfectamente exacta pero la convención más balanceada. Del lado Unity, Profiler Reserved/Used es la vista del motor; el PSS del sistema es la vista del proceso.
- **Referencia de conversión de convención motor ↔ sistema**: el incremento en convención de sistema es ~1.5–2× el incremento registrado por el motor (p. ej. cargando una textura de 4MB: motor +4MB, sistema +6–8MB); el sistema excediendo el Reserved del motor es normal, y acercarse a 2× sugiere librerías nativas third-party sobredimensionadas; **memoria del motor plana mientras la métrica del sistema sigue subiendo → caza fugas fuera del motor** (libs third-party, VMs de scripts, plugins nativos).
- Trampas conocidas del sistema: Android nuevo throttlea los queries de memoria de proceso (muestreando ~una vez cada 5 minutos por default); en algunos modelos el PSS resulta anómalamente bajo el Reserved del motor — en tales dispositivos confía en la convención del motor.

### 3.2 Disponibilidad de GPU timing

- **iOS**: el framework GPU de Instruments de la plataforma y Metal System Trace dan tiempo de GPU y contadores directo; una toolchain de frame-capture madura; el GPU timing es generalmente obtenible.
- **Android**: el GPU timing depende de extensiones del vendor — Arm/Mali, Qualcomm/Adreno, PowerVR/Vivante cada uno con contadores y herramientas de captura, ninguno portable entre SoCs; en algunos modelos el Profiler no obtiene tiempo de GPU confiable y solo las herramientas de plataforma o vendor pueden. **En Android sin evidencia de GPU-timing, escribe siempre "GPU pendiente de confirmación"** (ver §5).
- Las lecturas de contadores/clock de GPU solo significan dentro del mismo dispositivo y arquitectura — distintas arquitecturas GPU tienen distinto throughput por ciclo; sin comparación directa cross-device.

### 3.3 Frame rate y semántica de VSync

- **Dónde aterrizan las esperas de VSync difiere**: bajo renderizado multihilo suele aparecer como marker de espera de Present en el render thread/Gfx; single-threaded o ciertas configuraciones lo pliegan en la etapa de submission/BuildBatch. Con valores de espera altos, primero separa herramienta y configuración de pipeline, luego mira el "siguiente eslabón" de la espera.
- **VSync usualmente no es desactivable en la mayoría de dispositivos Android**, así que las esperas se mezclan en los frame intervals; la captura uncapped en Android a menudo necesita medios extra (switches de driver/APIs específicas) — cuando no es obtenible, analiza con la configuración de ship.
- En dispositivos de alto refresh (90/120Hz), un targetFrameRate desalineado con el refresh real causa caídas regulares de frame — confirma la semántica de la combinación VSync/targetFrameRate antes de llamarla "frame perdido".
- Los callbacks de low-memory de iOS son poco confiables: los warnings se difieren cuando el main thread está ocupado, y el sistema puede matar antes del callback; Android 14+ las apps foreground ya no reciben algunos callbacks de low-memory. Las señales de low-memory en ambas plataformas son pistas, no criterios.

## 4. Checklist de trampas de medición

| # | Trampa | Síntoma | Disciplina |
|---|---|---|---|
| 1 | **Markers de espera ≠ trabajo** | Tiempo alto en WaitForTargetFPS, Gfx.WaitForPresent, PresentAndSync, WaitForGPU etc. solo significa espera | Las esperas son "dedos", no "lesiones": WaitForTargetFPS alto → chequea topes de frame-rate/VSync; Present/WaitForGPU altos → chequea GPU; esperas clase BuildBatch → chequea la submission del frame anterior. Sigue el siguiente eslabón de la espera; no factures la espera misma como costo |
| 2 | **CPU/GPU enmascarándose mutuamente** | Cuando la CPU es pesada, el render thread llega al sync point tras haber terminado la GPU — markers de espera discretos ≠ presión GPU inexistente; con CPU extremadamente pesada las esperas de GPU pueden no ser medibles | Bajo alta presión de CPU añade capturas uncapped o reduce carga y re-mide; las conclusiones de GPU vienen de frame rate + clocks + frame rate objetivo en conjunto, no de un solo valor de espera |
| 3 | **Splicing de números entre tests** | El avg del test A apareado con el p99 del test B, números GPU del build viejo con CPU del nuevo | **Números de dos tests independientes no se mezclan**; la comparación antes/después debe venir de dos capturas completas mismas condiciones — re-captura el lado que falte |
| 4 | **Instantáneo vs steady state** | Picos al entrar a la escena, residencia que nunca baja tras la carga, picos de asignación pre-GC leídos como la norma | Separa tres convenciones: pico, steady state, pico de carga; registra tanto la residencia máxima como el pico de carga en las comparaciones — no optimices el steady state subiendo el pico instantáneo |
| 5 | **Editor ≠ dispositivo** | Cargas completas del Editor / copias de assets de editor duplicadas / memoria inflada (la memoria del Profiler de editor suele ser ~×2) / sin ruta de calidad de dispositivo | **Los resultados del Editor solo localizan**; memoria, carga y conclusiones de GPU se re-miden en dispositivo; algunas estadísticas tienen distorsiones conocidas del Editor (sombras, tamaños de AnimationClip etc.) — chequea el comportamiento de versión antes de citar |
| 6 | **Concluir desde una herramienta/una métrica** | Calificar desde los Batches de una herramienta o un solo marker | Batches/DrawCall/conteos de submission glDraw son tres convenciones (submissions a nivel driver vs conteos de batch pueden diferir varios múltiplos) — sin comparación directa cross-tool; la memoria clase "Other" necesita validación cruzada motor + sistema |
| 7 | **Overhead de Deep Profile como costo real** | Los números se inflan varios múltiplos con Deep Profile on | Off por default en builds diagnósticos; cuando va on, registra el overhead y trata los valores solo como orden de magnitud |
| 8 | **Tiempo de reporte/nodo ≠ duración del hitch de frame completo** | Un módulo pico en 800ms ≠ el jugador sintiendo 800ms de stutter | Compara contra el timeline de frame completo y las fases de juego de ese frame; los headers/áreas resumen del reporte pueden ser remanentes de plantilla — lee el timeline del cuerpo |
| 9 | **Tiering de dispositivo sin estratos** | Un flagship midiendo 60fps y declarar victoria | **Tirea iOS por Device Model, Android por modelo de GPU** (misma GPU en distintos SoCs se comporta similar; no extrapolable entre GPUs); fija un dispositivo de test estándar por tier; **para tiers que pasan por frame rate, toma el tier de calidad más alto que satisfaga la condición** como conclusión de ese tier |

Addendum: al medir performance de scripts (soluciones Lua/hot-update/bytecode), cuida los símbolos de debug y la info de números de línea — bytecode con todos los números de línea en cero hace los stacks no-atribuibles; usa builds con símbolos para tests de performance.

## 5. Árbol de decisión del flujo de interpretación del cuello de botella

### 5.0 Disciplina general

1. **Confirma primero que la medición es válida** (tipo de build, método de conexión, convenciones estadísticas, checklist de comparabilidad), recién confirma si la optimización surtió efecto, y solo entonces tunea parámetros; togglea un ítem a la vez, mismo dispositivo mismo procedimiento, comparación on/off re-medida.
2. En la misma escena, toma **samples pareados de frame normal/malo** y localiza por self time y conteos de llamadas — no un marker solo.
3. Lee los stacks profundos de llamadas **en reversa, frames top 1–3**, para hacer emerger la sub-función profunda más cara.
4. **Sin evidencia de GPU-timing, escribe siempre "GPU pendiente de confirmación"**.

### 5.1 Capa uno: frame interval → tres ramas

```
Frame interval sobre presupuesto
├─ ¿Main thread alto? ──────→ Rama CPU Bound (5.2)
├─ ¿Render thread alto? ────→ Primero separa "trabajando" de "esperando un Job"
│                            (espera de Present → rama GPU; WaitingForJob → buscar el
│                             Job dueño: skinning/cloth/UI rebuild etc.)
└─ ¿Main thread bajo pero FPS bajo? → Rama GPU Bound / VSync / frame-cap (5.3)
```

Regla de fluctuación de la etapa de espera: con VSync on, las esperas aparecen en markers clase Present/WaitForTargetFPS; off, pueden plegarse en la etapa de submission. Que una de las dos esté alta no es en sí el cuello de botella — sigue el "siguiente eslabón" de la espera.

### 5.2 Rama CPU Bound

- Drilla desde el costo de renderizado relacionado a través de Camera.Render en cuatro etapas: **etapa de culling** (cuota de referencia de Culling 10%–20%, ojo sobre 20%) / **etapa de submission** (Batch, SetPass, switches de material; cuida diferencias de convención, ver 4-6) / **etapa de espera** / **etapa de costo fijo** (sombras, post FX, switches de RT).
- Lado de scripts: stacks de llamadas Top de tiempo CPU (orden reverso), separando self time del total.
- Problemas de GC: tasa de asignación y frecuencia de pausa — "asignando cada frame" dispara GC más fácilmente que "un pico grande".

### 5.3 Rama GPU Bound

- **El juicio necesita una cadena de evidencia**: GPU timing (herramientas de vendor/plataforma) o evidencia indirecta (GPU Clocks × frame rate objetivo estimado contra el ratio del techo de frecuencia de la GPU; respuesta de frame rate a través de tiers de calidad). Convención de referencia: cómputo requerido ≥ ~80% del techo de frecuencia es cuello de botella cercano.
- Criterio reverso: una CPU extremadamente pesada enmascara las esperas de GPU; **la optimización de CPU no hace nada para los frames GPU Bound** (valor de espera = total GPU − tiempo CPU; se compensan).
- Evidencia dura vía herramientas de captura primero (Frame Debugger/RenderDoc/captura GPU de plataforma): tiempo por pasada, Overdraw (Blits full-screen/capas transparentes son los sospechosos habituales), conteo de fragments vs resolución.
- Señales de apoyo: multiplicador de fill (conteo de fragments ÷ conteo de píxeles) sobre 3 global o 5 en un frame único necesita atención; una cuota baja de primitivas visibles significa culling insuficiente.

### 5.4 Rama memoria & carga (referencia rápida)

- **La memoria sigue subiendo / crashes**: ① ¿el valle de la métrica de sistema (PSS/Footprint) se levanta ② ¿los conteos de assets realmente bajan alrededor de los unloads (UnloadUnusedAssets sin bajar = no-op) ③ ¿la brecha entre el Reserved del motor y la métrica de sistema se ensancha (ensanchándose = memoria que el motor no trackea está creciendo — chequea third-party/nativo)?
- **Carga / primer hitch**: divide download, lookup de caché, lectura de disco, descompresión, deserialización, creación de objetos, Awake/OnEnable, render del primer frame, preparación de Shader/PSO; mide cada etapa; reporta cold/hot starts por separado.

## 6. Calor, throttling y calidad dinámica

### 6.1 Registro del estado térmico

- Registra cada round: estado térmico inicial (cuánto rato estuvo el dispositivo en frío, temperatura corporal o la API de estado térmico del sistema), temperatura ambiente, brillo de pantalla, estado de energía.
- Los tests largos registran de forma síncrona **frame interval, clocks/frecuencia de GPU, y curvas de energía/temperatura** y observan los cuatro moviéndose juntos; el frame rate cayendo mientras los clocks se mantienen estables es en su mayoría cambio de carga, no throttling.

### 6.2 Carga alta sostenida vs thermal throttling

El mismo "declive de frame rate" tiene dos etiologías completamente distintas con tratamientos opuestos:

| Rasgo | Carga alta sostenida | Thermal throttling |
|---|---|---|
| Timeline | Bajo desde el minuto uno, luego plano | Normal los primeros minutos, declive monótono con el tiempo |
| Clocks GPU/CPU | Estables | Cayendo conforme sube la temperatura |
| Re-test tras enfriar | Sigue bajo | Vuelve al nivel inicial |
| Tratamiento | Reduce trabajo (triángulos/pasadas/Overdraw/scripts) | Reduce energía (resolución, objetivo de frames, brillo, fuentes de calor) |

No escribas correlación como causalidad unidireccional: el calor puede causar carga alta, o acompañar el estado post-throttle.

### 6.3 Margen térmico (presupuesto térmico)

- Práctica de referencia: **una escena con objetivo 30fps debería renderizar alrededor de 40fps en un dispositivo frío**, o sea ~35% de margen de cómputo para absorber throttling (valor de referencia; re-calibra por proyecto). Un proyecto en exactamente 30fps en frío caerá inevitablemente a la zona de 20fps a los minutos.
- Criterio: el ratio del p95 de frame interval del segmento de cola al del segmento de cabeza en tests largos; degradación de cola más allá de ~15% (referencia de criterio de ingeniería; calibra por proyecto) significa margen insuficiente — o corta carga o acéptalo con calidad dinámica como respaldo.

### 6.4 Estrategia de degradación de calidad dinámica

- **Orden de degradación** (lo menos notable, mayor recuperación primero): resolución/Render Scale (puede apilarse con reconstrucción super-resolution, ver rendering.md §3.4) → distancia y resolución de sombras → toggles de post FX → densidad de partículas/tiers de efecto → LOD de modelos/downgrade de texturas.
- **Histéresis**: el umbral de upgrade debe sits por encima del umbral de downgrade (p. ej. caer bajo 28fps dispara un downgrade; volver sobre 34fps por N segundos sostenidos sube), o la oscilación cerca del umbral lastima la experiencia más que un tier inferior estable.
- **Condición de recuperación**: upgrades permitidos solo tras caer la temperatura — no leas el frame rate instantáneo solo; observa un tramo del timeline tras el upgrade para confirmar que no hay un segundo downgrade.
- Registra cada evento de switch de tier (tiempo, valor de disparo, valor de recuperación) y sobreponlo con las curvas de temperatura/frame rate al interpretar.

## 7. Aceptación y gates de regresión

### 7.1 Aceptación antes/después

1. **Re-captura mismas condiciones**: baseline y post-cambio capturados según el checklist de comparabilidad de §1.2 — mismo dispositivo, escena, calidad, tipo de build, estado térmico, ≥3 rounds cada uno; cuando falla la comparabilidad, re-captura el baseline o marca "no comparable" — sin splicing cross-round (4-3).
2. **Juicio de tres métricas**: compara avg, p95, p99 ítem por ítem — una mejora de avg no debe enmascarar una regresión de p99; los tres deben pasar, y cualquier regresión significativa en uno debe explicarse.
3. **Ratio de frames sobre presupuesto**: la cuota de frames sobre presupuesto y sobre 2× presupuesto son las métricas primarias de percepción de stutter; lista por round.
4. **Estabilidad**: chequea la varianza run-to-run — la dispersión post-cambio no debería ser visiblemente peor que la del baseline.

### 7.2 Checks de regresión funcional y de calidad

Pasar los números de performance ≠ pasar la aceptación; confirma dentro del mismo batch de capturas:

- Regresión funcional: la ruta de replay se ejecuta completa, sin errores/congelamientos/saltos de frames de lógica, UI e interacción normales.
- Regresión de calidad: resolución y Render Scale no cambiados en silencio por degradación dinámica, tiers de calidad consistentes, comparaciones de screenshot/frame en frames clave sin degradación visible (especialmente cuando sombras/post FX/partículas se apagaron por performance — confirma que es un downgrade intencional, no una regresión).
- Regresión de memoria: compara ambas convenciones, pico y steady-state — evita "steady state mejoró, pico empeoró".

### 7.3 Ideas de gates de CI

- **Gate de candidato estático**: el primer scan completo establece una lista baseline, revisada y aceptada por humano; después solo los nuevos candidatos pueden fallar; los candidatos nuevos de refactors se revisan y luego se pliegan al baseline, no se esquivan a ciegas.
- **Gate de auditoría de assets**: las herramientas de auditoría del lado editor van por default en modo report-only; habilita el modo "warning = failure" tras que el proyecto confirme los umbrales.
- **Gate de presupuesto de performance**: dispositivo/emulador fijo + script de replay fijo corriendo captura de frame-interval; el CI computa avg/p95/p99 y ratios sobre presupuesto, fallando sobre presupuesto. Establece el rango de varianza en un dispositivo confiable antes de fijar presupuestos; no uses un solo run de Editor ni hits de scan estático como conclusiones de performance de release.
- Output de gate fallido: ruta del CSV crudo + JSON de resumen + diff contra el baseline — trazable hasta el frame.
