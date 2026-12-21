# Playbook de Optimización de Memoria Unity

> Metodología agnóstica de motor, sin atadura a un proyecto concreto. Todos los umbrales son valores referenciales empíricos y deben re-validarse con mediciones del proyecto.

## ① Taxonomía de métricas de memoria

### 1.1 Las cuatro capas

Unity es un motor corriendo sobre un sistema: los cuerpos de assets viven del lado Native/gráfico, mientras el heap Mono solo sostiene objetos "concha" ligeros (los datos de píxeles de una Texture no están en Mono — lo está el Class header). Lee la memoria separando primero las cuatro capas, recién ahí habla de optimización:

1. **Heap Mono (asignaciones managed)**: objetos del lado C#/Lua. Vigila Total / Used / Reserved: Reserved escalando constantemente = señal de fuga; el GC solo agranda el espacio libre, nunca devuelve el total. Si el heap puede achicarse depende del backend (conclusión empírica): Mono 2.x solo crece; .NET 4.x e IL2CPP pueden achicarse pero no a menudo, y la capa de sistema (PSS) no necesariamente sigue bajando de inmediato.
2. **Memoria nativa**: asignaciones C++ del motor y de plugins third-party — Mesh, Font, audio, copias CPU de texturas R&W, Materials, cuerpos de Shaders, etc.
3. **Recursos gráficos (GfxDriver)**: mayormente texturas + buffers de vértices/índices, excluyendo RenderTargets y buffers a nivel driver; asignados por el driver GPU en dispositivo, con vendors partiendo convenciones distinto (GL mtrack / Gfx dev varían por chip y versión de OS; algunas versiones doblan el conteo, inflando lecturas).
4. **Memoria de sistema**: iOS lee Footprint (= Dirty + Compressed, la métrica recomendada por Apple); Android lee PSS (páginas compartidas prorrateadas; VSS ≥ RSS ≥ PSS ≥ USS). La capa de sistema es el juez final.

### 1.2 Conversión entre convenciones y reglas de lectura (valores referenciales empíricos)

- El crecimiento de PSS es ~**1.5–2×** el crecimiento registrado por el motor: una textura de motor +4MB puede ser PSS +6–8MB, decidido por OS y driver.
- **Profiler plano mientras PSS sigue subiendo** → fugas fuera del motor (libs third-party / VM Lua / plugins nativos) — el Profiler no ve sus asignaciones.
- PSS por encima del Reserved es normal; acercándose a 2× sugiere librerías third-party sobredimensionadas.
- Lectura de la vista detallada: **Assets grandes = mucho loading/referenciación; Scene Memory grande = mucha instanciación/new** — direcciones de optimización distintas (un asset puede ser referenciado sin instanciarse, así que Mesh apareciendo en ambos lados es normal).
- Vista de migración de memoria de Shaders: en CreateGPUProgram el cuerpo nativo se vuelve data GPU-side — Shaders bajando en la lista de recursos mientras el GFX de la capa de sistema sube es migración normal, no fuga.

### 1.3 Distinguir pico, residencia y fuga monótona

- Tres formas: **pico** (una asignación grande one-off empujándolo sin bajar), **residencia** (residencia/reutilización/caché de carga legítima), **fuga monótona** (una curva de ciclo de vida que solo sube).
- Dos malentendidos de juicio: ① memoria sin bajar completamente entre entradas/salidas de escena (+40 volviendo a 30MB) ≠ fuga; ② Profiler bajando normalmente pero PSS sin bajar ≠ fuga (política de caché del OS y mecánica LMK).
- Método recomendado: curvas de **ciclo de vida** del asset + **comparación por pares de escena** (misma escena: compara deltas; escenas distintas: ¿los assets comunes son todos residentes intencionales?) + **switching ida y vuelta** entre dos escenas para ver si la fluctuación de PSS se asienta; sospechas de crecimiento sostenido apuntan a fugas de plugins third-party (más probable que el motor mismo).
- **Una caché de contenedor manual nunca limpiada** es la causa principal de curvas "siempre crecientes" — una vez referenciado por un contenedor, cada API de unload se vuelve no-op.
- **Pico de conteo > 1** significa redundancia sospechada (el mismo asset presente múltiples veces en un frame); en práctica 2–3 copias son altamente sospechosas — aunque el impacto de memoria sea chico, ralentizan la carga.

### 1.4 Presupuesto y tiers de riesgo OOM (valores referenciales empíricos; verificar en dispositivo)

Los dispositivos mid-range tienen ~4–6GB de memoria utilizable, pero un proceso único aún tiene techos duros:

- **iOS**: Footprint acercándose a la línea de Limit → memory warnings → killed tras warnings repetidos sin alivio (política opaca; la única palanca es bajar Dirty). Línea de crash medida ~1.8GB en dispositivos 4GB+ (subible vía entitlement). La cuota de crashes dentro del mismo tier de RAM es ~50%–80%, más alta con más RAM — fija red lines por el tier más bajo de modelo soportado.
- **Android**: LMK mata procesos por prioridad oom_adj; los requisitos de canales a menudo exigen PSS <200MB.
- **Red lines del lado motor**: Reserved Total <150MB (así el paquete entero se queda <200MB tras las libs del sistema); referencia de sub-asignación: texturas 50 / meshes 20 / clips de animación 15 / clips de audio 15 / **heap Mono 40** / otros 10 (MB); pico Total Mono móvil <40MB. Err estricto durante el desarrollo.
- Asignaciones de heap individuales **>2MB merecen cautela, >8MB deben evitarse** — inflan el pico y no vuelven.

## ② Memoria de texturas & audio y compresión

### 2.1 Por qué comprimir: la doble factura de memoria y banda

La compresión de texturas resuelve dos cosas: **memoria** (RGBA32 son 4 bytes/píxel; 2048² son 16MB) y **banda** (el culpable del calor, el cuello de botella del bus). La esencia algorítmica es "cuantización vectorial con pérdida a tasa fija": bloques de píxeles 4×4 encodificados en bloques de bytes fijos (comúnmente 2–8bpp); el encoding puede ser lento (una vez al empaquetar) pero el decoding debe soportar acceso aleatorio a cualquier píxel — por eso PNG/JPG no pueden usarse directo como formatos de textura.

### 2.2 Familias de formato y decisiones de selección

- **Familia ETC** (standard Android): ETC1 4bpp sin alpha; ETC2 necesita ES3.0/GL4.3+, RGBA 8bpp, cutout alpha 1-bit 4bpp; dispositivos viejos (GLES2.0) sin ETC2 caen a RGBA32 en runtime — perdiendo **4× tanto en memoria como en carga**.
- **Familia DXT/BC** (PC/Windows): BC1/BC3 comunes; BC7 mejor calidad pero decoding más pesado.
- **PVRTC** (tradición Apple/PowerVR): no block-based — mezcla low-frecuencia + modulación, desde 4bpp; su naturaleza de baja frecuencia lo hace **adecuado para mapas de detalle de alta frecuencia**; soporte NPOT limitado (una regla de Apple).
- **ASTC** (default universal moderno): bloques de 128-bit, bloques de píxeles variables 4×4–12×12 (3:1–27:1), soporta alpha/HDR/NPOT, sin carga de patentes; cobertura alta en Android 5.0+, iOS A8+. Tiempo de decode algo más largo.

**Reglas de selección (referencia medida en móvil)**:

| Uso | Recomendación |
|---|---|
| Color sin alpha | ASTC 8x8 (~45% más chico que 6x6, calidad aún sobre ETC2 4bpp) |
| Normal maps | ASTC 5x5 (4x4 para casos exigentes; nota: algunas mediciones favorecen ETC2 4bpp — auto-test) |
| Caras/suelo, alta demanda | ASTC 6x6 |
| Con alpha (efectos/UI) | ASTC 5x5 (4x4 para casos exigentes; canales alpha dispersos pueden caer a ETC2 8bpp) |

- **Disciplina de alpha**: pon Import Alpha Source en None en imágenes sin alpha necesaria — la calidad iguala entonces a 24-bit; cuida el fill default — con default "negro", ETC lee A=0 mientras **ASTC lee A=1**; los defaults del Shader deben matchear.
- **Empaquetado por plataforma**: envía formatos iOS y Android por separado; mezclar compromete ambos extremos; cuando la calidad es cercana, elige compresión de hardware sobre RGBA16.
- **Prefiere POT**: potencias de dos son mejores para block storage; NPOT funciona en formatos con soporte de hardware pero estira/padded internamente.

### 2.3 El patrón de la factura de banda ASTC

Una lectura ASTC de 16 bytes cubre más texels (RGBA32 al mismo ancho cubre solo 4), y los hit rates de caché saltan — **comprar bandwidth con tiempo de decode es buen trato**, especialmente en SoCs móviles sensibles a banda. Advertencia de contraejemplo: algunos modelos low-end soft-decodeen cierto ASTC y crashean o degradan — testing de cobertura de dispositivo requerido.

### 2.4 Ganancias de Mipmap > compresión: calcula antes de elegir

- El mipmapping cuesta **×1.33** de memoria (el recargo), pero el muestreo con salto de nivel recorta la banda y sube los hits de caché — **para texturas de escena 3D, la ganancia combinada de Mipmap usualmente excede un formato de compresión más agresivo**.
- **Las texturas de UI raramente necesitan Mipmaps**: activarlos desperdicia 1/3 de memoria y ralentiza la carga; ordena por Mipmap en auditorías para encontrar imágenes de UI.
- **Esenciales de Texture Streaming** (avanzado; muchas trampas): debe habilitarse **en código** (el checkbox del Editor falla en dispositivo); el Budget default es 512MB pero configúralo dentro de ~200MB en mid/low-end — y el Budget no es un tope; **Max Level Reduction toma prioridad sobre el Budget** (poner 2 baja Mip0/1 como máximo); solo afecta assets Gfx-side cargados de inmediato desde AB/Resources (las copias CPU R&W no se ven afectados); desactívalo para UI y engancha los controllers solo a cámaras de escena; el unload se dispara pasivamente (sacar la cámara no baja de inmediato — fácil de leer como bug); la adopción tarde-proyecto es arriesgada — evalúa con cuidado.

### 2.5 Definición de densidad de píxel y gobernanza de texturas over-spec

- **Definición de densidad de píxel**: el tamaño de textura que un Cube de un metro cúbico debería usar — **defínela temprano en la producción de escena**, escrito a la spec de arte, evitando bomberos por-textura después.
- Orden de gobernanza: **redundancia primero, formatos segundo**. Primero chequea picos de conteo de 2–3 (packing duplicado), recién formatos: RGBA16 de alta resolución → compresión de hardware cuando la calidad lo permita; una textura 2048² sola llega a 16MB mientras un mesh de escena de 60.000 triángulos a menudo se queda bajo 10MB — las texturas son el peso pesado de memoria (memoria de assets 70%+ del total, por convención).
- Objetivo empírico: sub-asignación de texturas móvil ≤50MB (un caso medido gobernado de 87MB hacia abajo de 50MB).
- **Read/Write duplica las texturas** (copia CPU); apágalas globalmente solo cuando no se necesiten; Crunch achica disco pero R&W igualmente añade una copia descomprimida.

### 2.6 Trampas de NPOT y degradación (convenciones de dispositivo)

- **ASTC + Mipmap + NPOT** degrada a RGBA32 en algunos dispositivos — memoria **×4** (conclusión asentada); los límites NPOT de PVRTC son reglas de plataforma.
- Doble trampa de Alpha8/R8: sin soporte en versiones bajas → fallback RGBA32 ×4; problemas de misdetección de Swizzle en algunos modelos Mali también ×4.
- Aritmética extrema: un 300² subido a 512² ETC2-RGBA puede exceder un 300² RGBA16 — haz la cuenta antes de subir.
- El Cubemap = 6 Texture2Ds para contabilizar; la memoria es independiente del tamaño del archivo fuente, determinada solo por **conteo de píxeles × formato**.
- La memoria de texturas del Profiler de Editor corre ~2× la del dispositivo — toda la aritmética de formato se lee en dispositivo.

### 2.7 Memoria de audio y trade-offs de formato

El audio es una sub-asignación fija dentro del Reserved Total (~15MB referencia empírica), con el grueso en samples decodificados y banks del middleware:

- **Tiers de Load Type de audio built-in**: **Streaming** = memoria diminuta pero CPU más alta; **Decompressed On Load** = efectos cortos reproducidos con frecuencia en combate (cuando la memoria no es el cuello de botella, protege la CPU primero); default general = desmarcar Preload Audio Data, Override por plataforma Android + Streaming. Música (BGM) no reproducida de inmediato: marca Load In Background.
- **Dicotomía de formato**: WAV apto para efectos cortos (memoria más chica bajo las opciones Compressed in Memory y Vorbis); MP3 apto para música de fondo más larga (paquete más chico) — **tamaño de paquete y memoria no se ganan ambos**; troca entre tamaño de paquete / memoria / velocidad de carga / presión de runtime.
- **FMOD**: en Android, LoadBank con un path de bank que no empieza con `file:///android_asset` toma carga bloqueante y asigna heap pesado — carga vía paths de streaming; sin loadSampleData la metadata del bank misma es chica (las asignaciones de heap de audio del proyecto entero se comprimen a escala 1–2MB), con samples streameados. El unload con reference counting del RuntimeManager no necesariamente descarga todos los banks — antes de hot updates, clearbank todo, recién load.
- **Wwise**: tres determinantes del crecimiento de memoria — versión (disponibilidad de gestión dinámica de memoria), modo de lectura de assets (cuentan cargados en memoria; las lecturas stream pasan por IO y no), elección de codec; los tres visibles en su Profiler incluido. Alta frecuencia de disparo / respuesta rápida necesita: PCM/ADPCM; Vorbis puede añadir latencia por tiempo de procesamiento CPU; el streaming de archivos largos puede usar Zero Latency + prefetch más grande para recortar latencia (prefetch sobre-largo en archivos cortos da error de hecho).
- **Lectura**: la memoria de audio se lista aparte bajo la entrada FMOD en la vista Simple del Profiler y cuenta en la fórmula de sub-asignación del Reserved Total (1.4); el lado Lua/managed no la oye — para crecimiento de audio, chequea primero convenciones de sistema y el Profiler del middleware.

## ③ Ciclo de vida de assets y reference counting

### 3.1 Identidad de tres capas y el modelo de rompimiento del link

- Tres capas de identidad: **GUID** (archivo en disco) → **LocalID** (posición dentro del paquete) → **InstanceID** (objeto en runtime).
- `AssetBundle.Unload(false)` rompe el link LocalID→InstanceID: los objetos sobreviven pero pierden su casa — **re-cargar el mismo asset reconstruye un segundo InstanceID** — dejando objetos viejos sin limpiar produce "texturas fantasma / assets duplicados".
- Un AB de dependencia y sus usuarios deben estar en memoria juntos (los assets dependientes se direccionan vía el SerializedFile del paquete de dependencia) — "cargar y luego Unload(false) inmediato del paquete de dependencia" es incorrecto; el síntoma clásico son efectos perdiendo texturas tras unos cuantos ingresos de vista.

### 3.2 Selección de unload: false / true / RUUA

- **Unload(false)**: rompe links, mantiene objetos. Ahorro de memoria limitado, duplicados por re-load fáciles, y una referencia C# lo vuelve "filtrado" (RUUA no salva objetos referenciados).
- **Unload(true)**: destruye los objetos también — caro (cada objeto vivo recibe Destroyed); los paquetes de escena no pueden unload-inmediatamente.
- **El flip de consenso de la era LZ4**: bajo LZ4 la memoria que Unload(false) retiene es diminuta (solo lecturas de cabecera, sin descompresión completa), así que false ahorra poco mientras suben los costos de duplicado y hitch — **recomendado: reference counting auto-administrado + Unload(true)**.
- Orden de release: `Destroy objetos → AB.Unload → UnloadUnusedAssets`.
- **Los paquetes de dependencia no se descargan de inmediato**: carga todas las escenas → LoadLevelAsync → Unload unificado, provisto de que nada más dependa de ellos después.

### 3.3 Esenciales del framework de reference counting

- Una entrada unificada de load/unload + reference counting (gobierna incluso sitios de carga dispersos); **el mismo asset se carga exactamente una vez, punto**.
- **Retarda el release unos segundos tras que los conteos lleguen a cero** para prevenir thrash de borde (load/unload repetido a través de transiciones de escena).
- Los sistemas con direccionamiento (estilo Addressables) deben pairar Release/Handle: las referencias que nunca pasaron por el flujo Load (p. ej. un Sprite referenciado directo dentro de un Prefab) hacen que Release reporte "not previously aware"; ReleaseInstance sobre instancias a fin de cuentas solo Destroys.
- Dos patrones de timing de unload: poll de una cola de frame-spread; o barrido activo X segundos tras que los conteos lleguen a cero.

### 3.4 El costo verdadero de RUUA (Resources.UnloadUnusedAssets)

- En el flujo de cinco etapas, "scan de referencias estáticas + marcado de dependencias" juntos toman ~90% del tiempo; una llamada única corre **300–2000ms**.
- **"Async falso"**: el frame-spreading solo parte la etapa Cleanup; la etapa de marcado sigue un pesado de frame único.
- Timing: LoadScene lleva uno internamente — llamarlo manualmente justo después lo duplica; una vez tras descargar una escena additive vieja es razonable; estilo MMO cada **5–10 minutos** basta; llamadas regulares de alta frecuencia (hasta la mitad de un frame) son un culpable común de tiempo de carga.
- **Llamar RUUA dentro del callback de lowMemory es un error común** (asignar más objetos temporales de vuelta hace backfire) — usa UnloadAsset / Unload(true) dirigidos para emergencias de low-memory.

### 3.5 La familia de semánticas de unload y la lista de "no se descarga"

- Borrar un GameObject **no borra** sus materiales y texturas; igual con DestroyImmediate — Destroy manual o espera a RUUA.
- `UnloadAsset` solo actúa sobre **assets crudos en disco**: descargar un Sprite no toca su Texture; las texturas sactx generadas dentro de un SpriteAtlas no se pueden descargar (únicos modos: limpiar referencias recién RUUA, o packear el atlas standalone y Unload(true)).
- Texture/Mesh/Material neweados por código no mueren con el GO — Destroy explícito requerido.
- Los meshes temporales de partículas mesh-emitting no tienen referencias — solo RUUA.
- **No es un fix por default**: sube la memoria → recurre a `GC.Collect + UnloadUnusedAssets` — el GC no baja el total de Mono, solo agranda el espacio libre; RUUA puede tomar segundos por llamada y no salva objetos referenciados; ambos tratan síntomas — haz análisis de referencia y ciclo de vida primero.

### 3.6 Gestión de residencia y localización de fugas

- Legitimar la residencia: assets de escena de login/fuentes/Shaders y otros residentes necesitan gestión **consciente**, no dejados pudrir — los assets de escena de login a menudo viven tanto en un AB como bajo referencia directa del flujo de startup, naturalmente duplicados.
- Tres sondas de fuga: tendencia de ciclo de vida / delta de misma clase, identidad de distinta clase / comparación de samples cross-frame; tests largos al menos tan largos como sesiones reales de jugadores.
- No descartes fugas como "chicas"; la localización del lado Mono usa diffing de snapshots + stacks de llamadas en reversa (frames top 1–3 mapean directo a código).

## ④ Object pooling y gestión de instancias

### 4.1 Dos leyes de hierro de los pools

- **Tope de pool**: los pools deben tener límites de capacidad (p. ej. Mesh de escena gobernado desde 200MB — regla uno);
- **Limpieza por timeout**: las instancias ociosas con timeout se rescinden a memoria, no varadas para siempre (regla dos).
- Un pool que solo admite es un pool de memoria disfrazado de pool de objetos.

### 4.2 Reset completo

- Volver al pool ≠ solo desactivar el GameObject: suscripciones de eventos/delegate, coroutines, referencias cross-objeto, y campos de caché temporales deben limpiarse todos en la ruta de retorno — si no, el pool también es fuente de fuga.
- La ruta de toma también debe inicializar completamente — no dependas de "el estado en que se dejó".

### 4.3 Referencias cross-escena

- Cuando los objetos del pool sobreviven cross-escena, los **assets in-scene** que referencian (texturas/Mesh/materiales) se vuelven squatters tras que la escena se descarga — o suéltalos al retorno del pool, o whitelístealos como residentes del lado del asset.
- Las referencias static / singleton / DontDestroyOnLoad que lockean el heap son fuentes comunes de "Mono solo crece"; cuando los pools viven en contenedores static, dale al contenedor un timing de Clear.
- UI pooled que solo se oculta sin SetActive aún cuenta sus vértices hacia el Mesh compartido de UI — controla vía SetActive (o desactivando el Canvas).

### 4.4 Instanciación vs referencias compartidas vs instancias de Material

- Assets referenciables (Mesh/Texture/Material) renderizados muchas veces solo necesitan más Renderers compartiendo una copia; **Instantiate y new son lo que produce deltas de Scene Memory**.
- Cambiar una propiedad de Material en runtime auto-instancia el material — cuando se necesita, **pre-buildea varios Materials y swap-éalos en runtime** en vez de cambiar propiedades; mantén el conteo de materiales instanciados <10 — cientos arrastran hacia abajo la eficiencia de marking/unloading.
- Buffers grandes (clase byte[]/MemoryStream) deberían ir en pool: son pesados de GC Alloc y propensos a fragmentación a la vez.

## ⑤ Auditoría de assets y checks pre-build

### 5.1 Solo reporte, no auto-fix

Las herramientas de auditoría existen para **producir reportes + pistas de localización**; las decisiones de fix quedan en humanos:

- El auto-rewrite (reseteando BundleName, cambiando referencias, limpiando meta) es arriesgado — bajo agrupación de atlas, Prefabs anidados, colección SVC etc., el auto-Fix puede hacer daño; los cambios de herramienta deben ser enumerables y revertibles.
- Reportes ordenados por "sospecha": picos de conteo, ciclos de vida sin bajar, listas sobre-presupuesto, contaminación de dependencias — cada uno con localización de cadena de referencia.

### 5.2 Checklist (correr en cada build)

- Lado asset: redundancia de pico de conteo >1; fugas que no bajan entre switches de escena; texturas over-spec (tamaño × spec de densidad, formato, Mipmap mal habilitado, R&W); riesgo de degradación NPOT/canal-único; tamaño y trimming de fuentes; residencia de tablas de configuración (≤20MB); redundancia de ShaderLab/Shader built-in (materiales default de Import Materials, anclas Default-Material).
- Lado empaquetado: análisis del árbol de dependencias (¿los assets comunes están standalone, ¿los assets de alto fan-in quedan en la línea de fuego, inventario de packing implícito); conteo de ABs y distribución de tamaño por paquete; estimaciones de memoria de cabeceras.
- Lado escena: totales de Lightmaps y planes de carga segmentada; ¿RT/Depth textures de cámaras todas habilitadas?; conteos de triángulos de Max Particle y Mesh embebidos de partículas.

### 5.3 Ideas de gates de CI

- **Corre una comparación de detección con cada build** (las cifras de industria muestran ABs con redundancia pueden llegar a ~1/5 — los humanos perderán algunos); los gates mantienen pocos métricas duras: nueva redundancia > umbral avisa, cuota de capacidad de redundancia >2% bloquea, Reserved Total / pico Mono sobre la red line bloquea.
- Las specs de arte necesitan un **principio de detectabilidad**: una spec que no se puede chequear programáticamente no es spec — densidad de píxel, tiers de tamaño de textura, specs de atlas (cuadrado + potencia de dos) todos validados por script.
- Las baselines mantienen margen: escoge el tier objetivo desde los scores de dispositivos benchmark, y fija las red lines 10%–20% por encima de él.

## ⑥ Checklist de trampas comunes

**Lightmaps & iluminación**

- Mundos abiertos bakeando **cientos de Lightmaps no pueden cargarse todos** (la memoria explota directo) — **carga por segmentos** por coordenadas, con caché LRU en cruces de borde (capacidad dimensionada por los bloques entrantes/salientes a la vez del peor caso).
- Con múltiples chunks en una escena, los índices de cada chunk empiezan en 0: se necesita una tabla de índices global (un ScriptableObject sosteniendo un array de paths, subíndice = índice global), reseteando los arrays de Lightmaps en load/unload del chunk.
- Trampa uno: asignar `LightmapSettings.lightmaps` directo no surte efecto — **newea un array**; trampa dos: **un slot de índice vacío en 0 oscurece la escena entera** — llena el slot 0 con cualquier textura existente y chequea en cada load/unload.
- Al gestionar Lightmaps manualmente, nota: la data de mesh mergeada del Static Batching vive en LightingDataAsset — solo parámetros de Renderer dan UVs erróneos; Combine manual recomendado.
- Banding de color de Lightmaps en Android: EXR auto-convierte a baja precisión sin warning; causa raíz = texturas de baja luminancia + bake de alta luminosidad; fix = bakear a luminancia standard (~187).
- Los Lightmaps soportan Streaming pero regenerar la iluminación resetea los settings; el marking de Static Batch genera data mergeada extra inflando el AB — el batching manual post-load troca tiempo por espacio.

**Medición & lectura**

- Inflación de memoria del Editor (una entrada grande de "Unity" es normal), memoria de texturas del editor ~×2, convenciones de Streaming Editor 300MB vs dispositivo 30MB — **todo se lee en el shipping build en dispositivo**.
- Para fugas, lee **ítems de conteo**, no solo tamaños de memoria: una vez un total de Sprites de solo 20MB con conteos disparados enmascaró al verdadero culpable de 300MB en GfxDriver.
- Mnemotecnia: **GfxDriver subiendo mientras Textures/Meshes se quedan planos → la capa de código sigue creando** (investiga Auto Graphics API → GPU Instancing → condicionales clase runtime Sprite.Create).
- El mismo bug se muestra distinto entre GPUs (una disparada, otra plana) — las apariencias de dispositivo no son confiables.
- El tamaño del Mesh compartido de UI = **conteo total de vértices de todos los elementos UI activos**; amplificadores: imágenes Tiled, texto Outline (×5), estilos RichText; un componente Canvas deshabilitado desaparece del Profiler pero sigue contando.
- Las partículas mesh-emitting están limitadas por exactamente tres cosas: conteo de componentes de partícula, Max Particle, conteo de triángulos del Mesh; el crecimiento puede exceder "conteo × memoria por Mesh", sin API de unload dirigida.
- Contabilidad de RT: depth24 en realidad contiene 8-bit Stencil — cuenta (4+4) bytes/píxel; el triple play de RT = deshabilitar Color/Depth Texture de cámara sin uso, ARGB32→R11G11B10, downsample de Bloom.

**Misceláneos de runtime**

- `Debug.LogWarning` es un "mayor memory leak" común: los strings de log se acumulan en un índice global.
- El RUUA dentro del callback de lowMemory hace backfire; usa unloading dirigido.
- **Las fuentes de fallback sin uso en la cadena TMP Fallback todas entran a memoria** — tras confirmar que la fuente primaria basta, limpia las tres configuraciones de Fallback.
- Fuentes dinámicas buildeando Font Textures por carácter con hitch: crece la textura de fuente al startup con los caracteres reales del proyecto (usa la lista de caracteres del proyecto, no miles de caracteres comunes).
- Los assets de escena de login y las dependencias in-AB se duplican naturalmente (las fuentes más típicas): recorta los sets de caracteres por escena.
