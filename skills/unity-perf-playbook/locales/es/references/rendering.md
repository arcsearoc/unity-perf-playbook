# Playbook de Optimización de Performance de Renderizado

> Referencia general de performance de renderizado Unity: mobile-first, con PC como contraste. Cubre la composición de costos del lado CPU y del lado GPU de renderizado, el trade-off de batching e instancing, los principios de arquitectura GPU, la interpretación de métricas, sombras/iluminación y las trampas comunes. Sin dependencia de diagnósticos comerciales — el toolkit de medición es Unity Profiler, Frame Debugger, RenderDoc, estadísticas integradas del engine y hardware counters de GPU (cómo leerlos en §5); cada número de este documento es un valor de referencia empírico que debe re-verificarse en el dispositivo objetivo al reutilizarse entre dispositivos/proyectos.

**Principio de triage maestro: localiza primero el lado, después el segmento, recién ahí eliges la ruta.**

1. Primero CPU-bound o GPU-bound: tiempo de Camera.Render en el hilo principal vs esperas tipo WaitForPresent/WaitForGPU (§1.2).
2. Si CPU-bound, divide en cuatro segmentos: culling / submission / espera / costo fijo (§1.1).
3. Si GPU-bound, perfora por capas: fill rate → arquitectura → métricas (§3–§5).

Tres rutas universales para bajar el overhead de submission de CPU (a lo largo de todo el documento):

- **Reducir cantidad**: culling, LOD, control de jerarquía, menos objetos duplicados;
- **Batch**: static batching / SRP Batcher / GPU Instancing / dynamic batching, elegidos por condiciones (§2);
- **Bajar el costo por submission**: simplificar el shader state, recortar Set/Upload repetidos (el SRP Batcher pertenece a esta categoría).

## 1. Composición de Costos del Lado CPU de Renderizado

### 1.1 Desglose en Cuatro Segmentos del Tiempo de CPU de Renderizado por Frame

Bajo Camera.Render en el Unity Profiler, el tiempo de CPU de renderizado se divide en cuatro segmentos — **localiza primero el segmento, recién ahí eliges la ruta de optimización**:

| Segmento | Contenidos | Síntomas típicos y a dónde ir |
|---|---|---|
| Segmento de culling | Determinación de visibilidad, culling de Canvas UI, culling de shadow casters | La cuota de Culling es empíricamente 10%–20%; **por encima de 20% pide atención** (§1.3) |
| Segmento de submission (Batching / preparación de DrawCall) | Static batching, dynamic batching, SRP Batcher, setup de Instancing, state switches | Submission alto → sistemas de batching en §2 |
| Segmento de espera (Wait / Present) | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | Alto acá es a menudo **no un bottleneck de CPU** sino GPU-bound o vsync (§1.2) |
| Segmento de costo fijo (preparación de render) | Overhead fijo por cámara: sombras, post-proceso, gestión de oclusión, switches de RT | La fuente principal cuando un solo modelo/cámara sale caro — recorre cada control y su timing de habilitación |

### 1.2 Dinámica del Segmento de Espera — Juzgar el Bottleneck Real

- **WaitForTargetFPS y BuildBatch se relevean**: con vsync encendido la espera aparece en WaitForTargetFPS, apagado en BuildBatch; que uno de los dos esté alto no es el bottleneck en sí — mira en qué espera la espera a continuación.
- **Gfx.WaitForPresent (renderizado multihilo) / Graphics.PresentAndSync (renderizado monohilo)**: espera de Present en el hilo principal + espera de vsync; **un valor alto = carga GPU pesada** — atácalo por conteo de triángulos, shaders más simples, resolución más baja. El vsync no se puede desactivar en la mayoría de dispositivos Android.
- **WaitForGPU alto = bottleneck de GPU**. Ojo: un WaitForPresent poco llamativo tampoco significa GPU ociosa — cruza con métricas del lado GPU (§5).
- **RenderThread alto ≠ presión de renderizado**: puede estar esperando MeshSkinning, Cloth y jobs similares.
- **WaitingForJob alto**: posiblemente un job de rebuild de Canvas UI sin terminar, haciendo esperar al hilo de render (parte del trabajo de UGUI se movió del hilo principal en versiones recientes).

### 1.3 Leyendo DrawCall y Batches

- Generalmente **DrawCall ≥ Batches**; las dos usan medidas distintas (Batch está más cerca del resultado post-orden de batches).
- **Regla de decisión clave: bajo pipeline SRP, DrawCall en los cientos o incluso ~1000 pero Batches solo 200–300 y tiempo de render sin pena → no persigas DC por su cuenta.** Pocos Batches = pocos state switches; lo que el CPU realmente paga es switching y submission, no el conteo de DC en sí.
- Conteos de submission a nivel de driver (p. ej. glDrawElements) ≠ Batches — medidas distintas, no directamente comparables.
- **La estadística Triangle cuenta triángulos renderizados este frame**, no triángulos de modelos de escena: shaders multipass o cámaras duales cuentan doble.
- En escenas UGUI, lee el pico de Canvas.RenderSubBatch directamente como el conteo de submission de UI (mediciones móviles han visto cientos de submissions costando varios milisegundos; en algunas versiones de Unity el marker se llama CanvasBatchIntermediateRenderer.RenderSubBatch, misma familia de medida).
- Ancla de lectura del lado de culling: drvando en Camera.Render, una cuota de Culling de 10%–20% es la zona sana; por encima de 20% pide atención.

### 1.4 Referencias de Orden de Magnitud (re-verificar en el dispositivo objetivo)

| Métrica | Valor de referencia |
|---|---|
| Rango principal de DrawCall (low-end) | 0–150 (medida total de escena 0–200) |
| Pico de triángulos de escena | < 100k |
| Triángulos por skinned mesh | < 1500 tris |
| Tiempo de renderizado de partículas (Update + Draw) | < 3ms; sistemas de partículas Playing en pico de frame ≤ 50 (base Active, dispositivos de poca memoria) |
| Zona sana de DrawCall de UI (pantallas principales) | 20–30 |

### 1.5 Selección del Sistema de Culling (tras drvlar en el segmento de Culling)

Cuando la cuota de Culling pasa el presupuesto o el volumen de submission está inflado, elige ruta de la familia completa de algoritmos:

| Algoritmo | Etapa | Puntos clave y costos |
|---|---|---|
| Frustum culling | Etapa de aplicación | Test de intersección de volúmenes contenedores, uno de los medios más efectivos, universalmente encendido |
| Distance culling | Etapa de aplicación | Cullea directo por distancia objeto-cámara, necesita tuning por escena; sirve para escenas con mucha vegetación instanciada |
| Occluder software culling | Etapa de aplicación | El CPU arma un Z-Buffer de baja resolución, dibuja los occluders grandes, después testa los bounding boxes de objetos chicos; necesita que arte designe occluders, cuesta CPU, sin GPU stall — úsalo cuando hay occluders grandes |
| Occlusion Query (queries de oclusión por hardware) | Depth test → aplicación | Renderiza bounding boxes/proxies y lee de vuelta conteos de samples; **la lectura vuelve por PCIe y es lenta, la solución universal = leer el resultado del frame anterior para decidir la visibilidad del frame actual** (los bounding boxes son conservadores, el costo del mal juicio es chico) — escenas de escala media |
| Culling custom / PVS | Etapa de aplicación | Precalcular sets visibles por celda de grilla en mundos grandes; casa con streaming por chunks |

- **Los shadow casters son una cuenta de culling oculta**: triángulos de casters × resolución de Shadowmap son los dos multiplicadores de sombra (§6) — en escenas grandes revisa el culling de shadow casters antes que el del render principal.
- **Tensión batching vs culling**: tras fusionar a mano en un mesh enorme, el culling de CPU opera sobre el bounding box del Renderer entero — cualquier intersección manda todos los datos al front end de GPU; conserva la granularidad de partición para que el culling funcione, y deja el batching a SRP Batcher / Instancing (cruza con el contraejemplo de §2.5).
- **APIs de listener tipo CullingGroup** se pagan por conteo de instancias (4000 instancias ≈ 2ms en gama media); objetos con flips de visibilidad frecuentes deben preferirlas sobre SetActive por objeto.

### 1.6 Impostors

El culling decide "qué no dibujar"; los impostors deciden "intercambiar por algo más barato de dibujar": reemplaza modelos completos lejanos o numerosos por direction textures prebakeadas, quads billboard o nubes de puntos (es decir, sustitutos impostor/billboard), llevando el submission de vértices y el costo del PS al piso. Escenas típicas: vegetación/pasto/escombros en vistas lejanas y objetos de "duplicados masivos entrelazados fuera de orden" (la escena del contraejemplo de instancing negativo, cruza §2.5). Costos y límites: las textures de impostor se comen memoria, el cambio de dirección puede popping con la vista, la fidelidad de luz y sombra degrada — otra ruta de LOD a distancia; pécala contra los tiers de distancia objetivo y la tolerancia de calidad, y verifica en dispositivo.

## 2. Trade-offs de Batching e Instancing

### 2.1 Las Cuatro Vías — Tabla de Selección

| Vía | Condición de batching | Pros | Contras / límites |
|---|---|---|---|
| Static batching | Meshes distintos + **mismo material** (marcar Static para fusionar en un mesh combinado, cada uno como SubMesh) | Ahorra vertex binding y transferencia de geometría, elimina switches adyacentes de mismo material | La fusión offline arrastra vértices duplicados → build y memoria más grandes; la fusión en runtime tiene un pico corto de CPU; caras con lightmap no batchean tradicionalmente (lightmapIndex ocupa UV2) |
| SRP Batcher | Meshes distintos + **mismo shader y variante** (diferencias de propiedades de material ignoradas) | Sin CPU Write dentro de un Batch; los datos de material quedan residentes en VRAM sin re-subida | Overhead fijo de VRAM del CBuffer; sin soporte de MaterialPropertyBlock; solo Mesh/SkinnedMeshRenderer; trampa de fallo silencioso en dispositivo (§2.4) |
| GPU Instancing | **Mismo mesh + mismo material**, duplicación pesada | Batching y además ahorra submission por objeto; las diferencias por objeto van por CBuffer/datos instanced | **Puede ser pérdida neta** (§2.5); se desordena fácil por interleaving; shaders multipass necesitan código de instancing en cada pass |
| Dynamic batching | Meshes chicos, < 65536 vértices | Configuración cero | La menos recomendada en los pipelines nuevos; sin skinned meshes; el mesh fusionado se libera tras la subida a VRAM (los mesh fuente quedan residentes) |

**Estrategia de combinación (experiencia de proyecto URP)**: SRP Batcher como fuerza principal (excluyendo fallos de batching por shaders no soportados o interleaving), más static batching en runtime (props chicos no duplicados agrupados) + GPU Instancing (modelos muy duplicados). UI y partículas caminan sus propias rutas de batching y necesitan análisis aparte. Cuando ambos son compatibles, prefiere SRP; MaterialPropertyBlock rompe SRP, así que esos objetos caen a Instancing. Pueden combinarse: escenas 3D en SRP + duplicados en Instancing.

### 2.2 Interior del SRP Batcher

El pipeline tradicional rehace extensa preparación de datos de material antes de cada Draw (cuantos más materiales, más pesado el CPU Setup). El SRP Batcher persiste los datos de material en memoria GPU y re-subee solo cuando el contenido cambia; las propiedades integradas del engine toman una ruta rápida de recolección dedicada. Una captura muestra tres cbuffers:

- cbuffer0 = variables globales de shader (refrescada una vez por frame);
- cbuffer1 = UnityPerDraw (un ring buffer de tamaño fijo reusado una y otra vez, solo se mueve el puntero de rango);
- cbuffer2 = UnityPerMaterial (completamente estable para el mismo material).

Una vez habilitado, los conteos de eventos Draw pueden caer casi a la mitad e incluso objetos únicos pasan por draw instanced. La moraleja: **optimizar submission de CPU significa cazar "Set/Map/Upload repetidos", no el conteo de llamadas de API** — eliminar llamadas redundantes puede mover el framerate apenas, mientras las optimizaciones de subida de buffers pagan claramente.

### 2.3 Checklist de Rompe-Batches (cuando no batchea, revisa ítem por ítem)

1. **Posiciones intercaladas** de objetos con distintos materiales: el orden de intercalado rasga N Batches en N~2N.
2. **Distintos estados de Cull** (cualquier diferencia entre Off/Back/Front lo rompe): unifica el valor de Cull; los objetos transparentes son difíciles de forzar por necesidades de sorting.
3. **Distinto unity_LightmapST**: solución = static batching (unificado cuando las UV van a espacio mundo) o GPU Instancing (una entrada de CBuffer batchea).
4. **Distinto Lightmap index**: no batchea tradicionalmente, salvo el SRP Batcher.
5. **Keywords sobrantes serializados en el material** (un bug del engine que deja keywords excedentes serializados): tras limpiar, mediciones móviles han mostrado costos de render CPU diferenciándose ~20%.
6. **Uniforms declarados en el CBuffer pero ausentes de Properties**: SRP falla en silencio en dispositivos GLES mientras el Editor muestra compatible (§2.4).
7. **MaterialPropertyBlock**: rompe SRP de plano.
8. **RenderQueues no adyacentes**: batches no adyacentes necesitan queues adyacentes para fusionar.
9. **Shaders multipass**: GPU Instancing exige código de instancing en cada pass.
10. Sistemas de partículas: bajo SRP solo el modo Mesh soporta instancing, con payoff limitado.

### 2.4 SRP en Dispositivo vs Editor (trampas que solo se manifiestan en hardware)

- En dispositivos GLES, un shader con un Uniform "declarado en el CBuffer pero ausente de Properties" → el SRP Batcher falla en silencio mientras el Editor sigue mostrando Compatible. Detección: compara declaraciones del CBuffer contra las listas de Properties, shader por shader.
- Los Feature Blocks de SRP custom deben declararse alineados a los tamaños de offset que asigna Unity, si no el cbuffer overlap desordena datos.
- Comportamiento por versión de engine, verificar contra la versión objetivo: las reglas de compatibilidad del SRP Batcher y el comportamiento en dispositivo cambian notoriamente entre versiones.

### 2.5 Instancing Puede Ser Pérdida Neta (chequeo previo a la decisión)

El patrón móvil medido, tras cambiar un lote de objetos instanciados a GPU Instancing:

- Conteos chicos de vértices (docenas de vértices): el submission de CPU baja aproximadamente a la mitad, GPU Present sube levemente, ganancia neta positiva;
- Conteos grandes de vértices (miles de vértices): el submission de CPU sigue bajando, pero **GPU Present casi se duplica y el framerate baja**.

Por qué: Instancing desplaza el costo de submission por objeto al procesamiento de vértices de GPU, y subir datos por instancia en bloque debilita la locality espacial de la que depende el culling fino. **Lección: confirma headroom del lado GPU antes de adoptar Instancing; no traslades ganancias entre problemas CPU-bound y GPU-bound.** La versión con CommandBuffer ahorra además overhead de Update y GC.

Un contraejemplo relacionado — "menos DCs ≠ GPU más rápida": tras fusionar a mano meshes chicos de regiones cruzadas en un mesh enorme, el culling de CPU trabaja sobre el bounding box del Renderer entero, cualquier intersección manda todos los datos al front end de GPU, y el costo de procesamiento de vértices más la transferencia ya fue pagado. **Arreglo: conserva la granularidad de partición para la locality espacial y que el culling de CPU funcione, y deja el batching a Static Batching / GPU Instancing / SRP Batcher.**

### 2.6 Batching Forzado por RenderQueue vs Early-Z

Afinar el RenderQueue para forzar que los opacos se dibujen contiguamente mejora el batching, pero el engine dibuja opacos de cerca a lejos por default para alimentar el Early-Z; **una vez que el sorting forzado rompe el Early-Z, los dispositivos low-end (sin culling por hardware) pasan toda la carga de Overdraw a la GPU**. Pésa "ganancias de Batches de CPU vs presión de fill rate de GPU". El orden recomendado sigue siendo Opaque → AlphaTest → Transparent; el renderizado opaco/AlphaTest intercalado dispara stalls de escritura de profundidad en el pipeline.

### 2.7 Static Batching y el Trade-off de Memoria

- Marcar Static → VBO grande + DC bajo; sin marcar → VBO bajo + DC alto. **Regla empírica: cuando DC ya es bajo (~50 o así), intercambiar algo de DC por VBO es razonable, recortando ancho de banda y memoria.**
- Vértices del mesh fusionado > 65535 → el engine pasa a índices de 32 bits; parte los mesh proactiveente.
- Nunca **combines meshes con distintos vertex attributes** — los attributes se rellenan mutuamente hacia arriba y se desperdician; fusionar modelos con Submeshes exige re-especificar triangles por CombineInstance.
- La carga de AssetBundle puede perder el flag Static (un bug del engine en múltiples versiones): usa objetos prefabizados, o llama la API de static batching a mano tras cargar.
- Cuando muchos objetos chicos se intercalan y rompen batches sin forma de reordenar: cámbiate a un material Texture2DArray que fusione los múltiples materiales; cuando el interleaving semi-transparente rompe SRP: divide queues de material / funde materiales / degrada la distancia lejana a secuencias de frames.

## 3. Costo del Lado GPU: Fill Rate, Overdraw, Transparencia y Post-Proceso

### 3.1 Fill Rate y Overdraw

Fill rate = total de píxeles sombreados (o mezclados) por frame, determinado por "resolución × veces que cada píxel se sombrea repetidamente". El Overdraw no tiene una fórmula de medición universalmente aceptada (la base común es Σ píxeles dibujados / Σ píxeles de pantalla, fácilmente sesgada por frames de alta cuota); **su valor es el ranking y la comparación antes/después dentro de la medida consistente de una misma herramienta**.

Líneas de referencia empíricas (re-verificar):

| Métrica | Valor de referencia |
|---|---|
| Multiplicador de fill promedio | > 3 pide atención (relaja a 4 con skybox) |
| Overdraw de frame pico | > 5, tómalo en serio |
| Overdraw de partículas (gama media/baja) | ≤ 5 |

Rutina de troubleshooting: gráfico de Overdraw + comparación de capturas del mismo frame, cazando fuentes "demasiado grandes de área, demasiadas capas". Los tres ejes de cortar Overdraw: menos partículas y menos en pantalla, desactivar Update de partículas off-screen/lejanas, y reducir la cobertura de pantalla (efectos fullscreen más chicos, octágono en vez de quad, billboards multinanada horneados offline en secuencias de frames).

### 3.2 Capas Transparentes

Alpha Blend no escribe profundidad → no hay stall de pipeline pero todo el Overdraw de capas apiladas se conserva, más sorting por distancia y mezcla por capa. El conteo de capas transparentes es el amplificador primario del fill rate:

- Controla cuántas capas transparentes están visibles simultáneamente (efectos, brillos de UI, agua, vegetación semi-transparente);
- Convierte semi-transparente a opaco donde se pueda (vegetación lo más opaca posible + formas ajustadas);
- Alpha Test escribe profundidad pero "si se renderiza espera a que el PS termine" — GPUs viejas matan el Early-Z de plano, las modernas pueden testear temprano y escribir de vuelta después. Cuál es más rápida, case by case.
- **Downscaling de efectos (renderizar efectos transparentes a resolución media/baja)**: renderiza la capa de efecto a un RT aparte de baja resolución y la muestreas de vuelta para componer (arranca en 1/2 o 1/4), el costo de fill cae cuadráticamente con el área, y el aspecto suave/difuso es casi sin pérdida para efectos; misma idea que el downsampling de Bloom en §3.3. Costos: un Blit extra y el ancho de banda de ida y vuelta del RT (cuenta, §3.3/§4), y los efectos de bordes filosos o alto detalle se ablandan — los efectos suaves de área grande ganan mucho, los de bordes duros necesitan comparación de calidad en dispositivo.

### 3.3 Post-Proceso

- **El costo móvil de OnRenderImage**: hasta un solo Graphics.Blit baja frames de forma medible. Alternativa: asigna un RenderTexture a la cámara en OnPreRender y haz post-proceso en OnPostRender — mismos visuals, medido a recuperar la mayor parte del framerate (más notorio en gama media/baja). Premisa = sin HDR (espacio Gamma con efectos HDR puede regredir); los dos no se mezclan en una misma cámara.
- **Múltiples efectos deben fusionarse**: varios Blits independientes cada uno yendo y viniendo es un incidente de performance — consolida en un Blit/un shader con keywords alternando efectos. Cachea los IDs de propiedades de material usados por frame; no uses keys string.
- **Parámetros sensibles a performance**: el costo de DOF lo fija el tamaño de blur (usa el mínimo en móvil; Bokeh es mucho más caro que Gaussian; para oscurecer bordes usa Vignette en vez de DOF); Bloom con Quality y ScreenPercentage reducidos es más balanceado que apagado, arrancando el downsampling en resolución 1/4 o 1/8; el SSR como post-proceso es básicamente impropio para móvil.
- **Bloom local**: brillo solo en efectos — desenfoca la región brillante con un RT de 1/4–1/8 de lado directamente (no un downsample de la resolución completa), el ancho de banda puede caer 75%–94% (cifra de fuente, re-verificar en dispositivo); apaga el filtrado anisotrópico/trilineal en la texture de glow.
- **Tiempo de Clear alto = síntoma de abuso de post-proceso**: más efectos de post por frame significa más buffers asignados. Separa frecuentes vs esporádicos primero, después bisecta con "todo off, habilita uno por uno".
- **Mezcla de depth texture**: muestrear _CameraDepthTexture en un shader dispara el render de profundidad de esa cámara y puede duplicar DrawCalls; en escenas multicámara prefiere la cadena "color del RT de la cámara posterior contra la profundidad de la anterior".

### 3.4 RenderScale, Resolución Dinámica y Upscaling

El RenderScale **multiplica** con la resolución objetivo — el switch maestro más directo del fill rate. La resolución dinámica depende por debajo del Memory Aliasing de la plataforma (Vulkan/DX12; GLES no tiene API de memoria de bajo nivel y cae a escalado por software), con premisa de estar GPU-bound. El post-proceso multipass encadenado crea fácil un bottleneck de ancho de banda (medido hasta 20%+ del ancho de banda GPU total) — bajar el RenderScale y recortar passes de post-proceso deben hacerse juntos.

El fill rate ahorrado por bajar la resolución se puede recomprar con **super-resolución / upscaling**: renderiza por debajo de la resolución de salida, reconstruye espacial o temporalmente hacia la resolución objetivo (reconstrucción espacial clase FSR/NIS, reconstrucción temporal clase SGSR/TAAU; Unity tiene SGSR entre otras). La reconstrucción temporal depende de jitter de cámara + frames de historial y usualmente supera a la espacial, pero interactúa con TAA/MSAA y la nitidez de UI; el pass de reconstrucción en sí arrastra muestreo de vuelta Blit y ancho de banda del RT de historial que debe contarse (ver las notas de lectura de §3). La ruta de bajar resolución y el upscaling son dos caras de la misma variable — cuéntalos juntos; valida en el dispositivo objetivo.

## 4. Arquitectura GPU Móvil y Ancho de Banda

### 4.1 Tres Arquitecturas y Por Qué Evolucionaron: El Ancho de Banda Es Potencia

El primer asesino de las GPUs móviles no es el compute sino **el ancho de banda — el ancho de banda se convierte directamente en potencia y calor** (regla empírica: 10GB/s ≈ 1000mW, potencialmente 20%+ de la potencia total del dispositivo). Tres arquitecturas existen por el ancho de banda:

- **IMR (mainstream desktop)**: throughput a cualquier costo; el framebuffer fullscreen se lee y escribe muchas veces, pesado en ancho de banda;
- **TBR (mainstream móvil)**: rebanada la pantalla en tiles (mainstream 32×32); Depth/Blend dentro de un tile ocurren todo on-chip, y por eso MSAA es barato;
- **TBDR**: añade un pass diferido (binning) sobre TBR, delayando el sombreado de píxeles hasta conocer la visibilidad, matando aún más Overdraw.

**Las dos trampas de TBR**: los datos de vértices + listas de primitivas aterrizan en VRAM y se leen de vuelta → ancho de banda significativo cuando los conteos de vértices son enormes (la raíz del costo de tessellation/geometry shading en móvil); triángulos grandes cruzando muchos tiles se rasterizan repetidamente.

### 4.2 Culling por Hardware de Cada Vendor: HSR / FPK / LRZ

- **HSR (familia PowerVR)**: renderizado inmediato a nivel de píxel, manteniendo un mapeo "píxel → primitiva" en un Tag Buffer; el orden de draw es irrelevante, teóricamente cero Overdraw.
- **FPK (familia ARM Mali)**: culling de píxeles con lookahead a nivel de quad (2×2) con deduplicación por FIFO de profundidad (~128 entradas); **depende de Early-Z** — Early-Z desactivado desactiva FPK; sin efecto en objetos transparentes.
- **LRZ (familia Qualcomm Adreno)**: culling de primitivas con un Z-Buffer de baja resolución durante la etapa de binning.

### 4.3 Cuándo Fallan HSR/FPK — No Dependes del Culling por Hardware

- **Flushes por capacidad llena**: cuando el Tag Buffer / el FIFO de profundidad no pueden sostener las relaciones de oclusión actuales, flushan proactivamente, perdiendo oclusión incrementalmente → el Overdraw trepa de vuelta. **Las escenas con especialmente muchos triángulos son donde TBDR es más débil.**
- Verificar HSR en dispositivo: apila quads opacos fullscreen capa por capa frente a la cámara (más lejos = RenderQueue más bajo) y mira si el framerate cae con el conteo de capas — los dispositivos HSR se mantienen a framerate completo por muchas capas, los no-HSR caen notoriamente a las dos. Low-end no lo garantiza → **el terrain grande igual debe empujarse tarde en el RenderQueue para que el Early-Z funcione en low-end**; cuando el sorting estricto pelea con el batching, pésalo por proyecto.
- **Conclusión: HSR/FPK son el icing on the cake; el control de complejidad de escena (triángulos, Overdraw, culling) sigue siendo el cimiento.** Los propios vendors de chips no recomiendan a la ligera depender del culling por hardware (FPK necesita Early-Z y una arquitectura más nueva; la guía oficial de Adreno todavía recomienda orden de adelante hacia atrás).

### 4.4 Early-Z y Orden de Renderizado

- El depth test se mueve antes del PS; los fragmentos que fallan nunca corren el PS. **Escribir profundidad dentro del PS lo desactiva**; el hardware viejo sin soporte en realidad ralentiza.
- Orden recomendado: **Opaque → AlphaTest → Transparent**; la decisión de render de AlphaTest espera al PS, las GPUs viejas matan el Early-Z de plano, las modernas pueden "testear temprano sin escribir profundidad, escribir de vuelta tras el PS" a costo de bloquear primitivas posteriores en el mismo píxel.
- La forma correcta de hacer deferred rendering ahorrativo de ancho de banda en móvil: los SubPasses + InputAttachments de Vulkan dentro de un RenderPass mantienen el GBuffer on-chip con una sola escritura de vuelta; Metal logra el equivalente con almacenamiento memoryless + storeAction=Don'tCare.

## 5. Leyendo Métricas de GPU

> Cómo leerlas: Clocks, ancho de banda y cycles son todos hardware counters de GPU **no expuestos por el Unity Profiler** — necesitas las herramientas de captura/trace del vendor de GPU o las interfaces de counters de la plataforma; la disponibilidad depende del dispositivo/driver, así que primero confirma que los counters son legibles en el dispositivo objetivo antes de discutir cómo leerlos.

### 5.1 Clocks como Presupuesto Cuantitativo

- **Clocks = el trabajo de GPU para renderizar un frame**, sin efecto del framerate (invariable mientras el contenido del frame no cambie).
- **Regla de decisión: Clocks por frame × framerate objetivo > frecuencia máxima de GPU del dispositivo → el framerate no puede cumplirse.**
- Para evitar calor de throttling en la banda de alta frecuencia, **regla empírica: mantén Clocks dentro del 80% de la frecuencia máxima**. El objetivo de optimización = bajar Clocks a "justo lo suficiente para sostener el framerate objetivo".
- **Ejemplo de presupuesto 120fps**: con frecuencia máxima de GPU del dispositivo de 902MHz, 902÷120 ≈ 7.5M cycles/frame, ×80% ≈ una línea de presupuesto de **6M cycles/frame**. Deriva 60fps/30fps igual.

### 5.2 Drvlar Dos Dimensiones: Primitivas y Fragmentos

- **Primitivas totales** ≈ triángulos totales submission-side del engine; **primitivas visibles** = triángulos realmente sombreados tras el clipping GPU-side.
- **Cuota de primitivas visibles, empíricamente ≥50%** (alrededor de la mitad de las caras de la mayoría de modelos se cullean por orientación). Una cuota muy baja = modelos de área grande (terrain/edificios) mal particionados — pocos triángulos entran al frustum pero todo el dataset se sube al front end de GPU. **El procesamiento excesivo de primitivas pega duro al ancho de banda y la potencia; haz culling program-side donde sea posible.**
- **Fragment Shaded = total de ejecuciones de Fragment Shader por frame**; conviértelo a "pantallas" usando la resolución de render: medido 35M–50M en móvil ≈ 14–20 fullscreen — más allá es presión alta de fill rate; combínalo con el gráfico de Overdraw para localizar.

### 5.3 Métricas de Ancho de Banda

- **El ancho de banda no golpea el framerate directamente pero golpea fuerte la potencia y el calor**; los bottlenecks de ancho de banda varían por modelo de GPU, sin umbral universal.
- **Los vendors colectan parámetros distintos → las métricas de ancho de banda solo se comparan longitudinalmente en el mismo dispositivo** (antes/después de optimizar), nunca entre dispositivos.
- Orden de troubleshooting para ancho de banda alto: **payoff de Mipmaps > compresión de texturas** (primero revisa que los Mipmaps funcionen: una cuota de samples Non-Base Level muy baja = todo el muestreo pega a Mip0) → resolución y formato de RT son los principales sospechosos → verifica desactivando ítems uno por uno.
- Reserva empírica: **un objetivo de 30fps debe poder renderizar 40 (reserva 35% de performance)** para que el throttling aún cumpla el objetivo.
- Siete componentes del ancho de banda de escritura GPU: MRT, formatos HDR, escrituras de RT grandes, Clear por frame, Pre-Z redundante, escrituras en bloque de ComputeShader, múltiples cámaras.

### 5.4 Recursos Renderizados y Utilización

- El análisis de recursos renderizados puede destapar recursos "residentes en memoria pero nunca usados en renderizado" (renderers invisibles, estrategias de packing/carga pobres).
- Acoplamiento térmico: los chips de CPU y GPU quedan cerca, **la carga CPU pesada también arrastra el calor de GPU** — juzga el calor de GPU junto con la carga de CPU.
- Tope convencional de RT: **resolución 1920×1080, ~2M píxeles, 32 bits**; más allá es un consumidor de ancho de banda.

### 5.5 Shader Cycles: Cuatro Desgloses

Divide los Cycles totales en **Arithmetic / Interpolator / LoadStore / Texture** para localizar rápido la unidad bottleneck. Familias sospechosas de alta complejidad: post-proceso, terrain grande, agua, modelos de personaje de alta precisión, efectos de partículas. Direcciones: Texture/LoadStore altos → baja precisión, menos samples, considera media precisión; Arithmetic altos → simplifica instrucciones y branches; Interpolator altos → menos varyings de salida; re-mide con la misma base tras arreglar.

## 6. Costo de Sombras e Iluminación

### 6.1 Composición de Costos

- **Shadowmaps en dos etapas**: renderiza profundidad en espacio de luz (casters × resolución de Shadowmap × conteo de cascadas) → transforma a espacio de luz durante el render principal y compara profundidad (costo de sample × cobertura de receptores × taps de PCF). Las sombras ≈ un "re-render de escena" oculto; los triángulos de casters y la resolución de Shadowmap son los dos multiplicadores.
- **Cascadas (CSM)**: más cascadas = más precisión, con DrawCalls y memoria de Shadowmap creciendo multiplicativamente. Práctica común: partición exponencial + blending de proporción manual; **Stabilize CSM** (AABB de espacio de luz calculado desde la esfera contenedora del frustum bajo rotación) viene encendido por default, a costo de rango efectivo menor y precisión ligeramente menor; **caché de CSM** — bajar la frecuencia de actualización en cascadas lejanas (las primeras cada frame, las últimas round-robin) amortigua el costo claramente.
- **Sombras suaves**: PCF ensancha el rango con una distribución de Poisson precomputada + ruido rotativo por píxel (el muestreo de grilla muestra artefactos de banding). La penumbra de PCSS se ensancha con la distancia, con muchos samples inestables — raramente usado en juegos.
- **Experiencia de selección (conclusiones de comparaciones de dispositivos móviles)**: Close Fit (alta resolución, leve temblor) se ve bien pero el CPU sube notoriamente y de forma inestable; **baja resolución + un pass de blur (Shadowmap 512² + dos Gaussianos en un RT de baja resolución) ya alcanza las expectativas del arte — el sweet spot**; subir la resolución de Shadowmap solo es casi inútil. El Blur es esencialmente un Blit extra — cuéntalo en ancho de banda.
- **Shadowmaps filtrables (VSM/ESM etc.)**: las sombras suaves arrastran costo fijo de la etapa de blur, escenas de sombra dura regredisan, y existen bleeding de luz y bordes de overflow — no recomendadas sobre PCF en móvil; las sombras estáticas horneadas pueden probar blur preprocesado.

### 6.2 Bias y Precisión

- Tres abordajes: Constant Bias (error residual en pendientes); Slope Scaled (diverge cuando θ→90°, debe clamparse); Normal Offset (offset a lo largo de la normal, sin divergencia). Unity en realidad usa Constant + NormalOffset.
- Bias demasiado grande → Peter Panning (luz filtrando); premisas = modelos cerrados, caras frontal/trasera correctas, evitar objetos finos.
- Empacar profundidad en RGBA usa 255, no 256 (peor precisión y comportamiento de hardware inconsistente).

### 6.3 Abordajes Baratos en Móvil

- **El espectro de técnicas de sombra**: quad de blob shadow (costo-efectividad altísimo) → proyección planar → proyección Shadow Atlas (reusable frame a frame cuando la luz y los casters son estáticos) → Shadowmap. Escenas estáticas: hornea primero en el Lightmap.
- **Sombras en tiempo real con Projector + RT** (generalizadas en juegos móviles): RT en **formato R8** (2048² es solo 4MB), AA off, Clamp, sin DepthBuffer; CommandBuffer.DrawRenderer submission con mejor batching que SetReplacementShader; cull casters por frustum + visibilidad, ambas condiciones.
- **PerObject/Modulated Shadow**: un Shadowmap chico por personaje cubriendo a la vez el auto-sombreado y la proyección al suelo, mezclado con DstColor Zero. Contras: teñido multiplicativo en vez de oclusión real, copias múltiples se apilan mal, y artefactos de ángulo de vista.
- **Contact Shadow**: raymarching en espacio de pantalla de corto alcance (0.1–0.5m) suplementando la precisión cercana de CSM (la precisión de Shadowmap es impropia para auto-sombras finas de hojas/pelo).
- Recepción de sombra en translúcidos: Transparent salta el path de sombra → un shader custom muestrea el Shadowmap para forzar la cuenta, y **la sombra se oscurece donde se apilan**.
- Culling de shadow casters: el contenido dibujado vía ComputeShader/GPU Instancing (árboles/pasto) no es culleado como caster por el engine — arma tu propio clipping AABB de espacio de luz (cuida el miss "cuerpo fuera del frustum pero la proyección cae dentro").

### 6.4 El Lado de Iluminación

- Costo de iluminación per-píxel ≈ conteo de luces × cobertura de pantalla × conteo de samples; para muchas luces usa Forward+ / clusters, o degrada a per-vertex.
- Ruta de baking: Stationary/Mixed hornea sombras estáticas y luz indirecta en Lightmap/Shadowmask, dibujando solo la delta dinámica; múltiples tipos de sombra apilándose → hornea Shadowmask primero, después capa las dinámicas.
- Aplicabilidad de PBR: PBR solo en héroe/NPCs usualmente es aceptable (cuota de pantalla chica, duración breve); **cuida con PBR en objetos de área grande como terrain en low-end**. Un tier de shader de baja specs puede caer entero a Blinn-Phong.

## 7. Checklist de Trampas Comunes

**Trampas de medición**

1. En un build de renderizado multihilo el hilo principal solo muestra el job RenderLoop, ocultando el tiempo real de submission — **usa un build no-multihilo para QA/localización**.
2. Un BuildBatch alto puede ser un desalineamiento de estadística ("esperando el Present del frame anterior"), no que el submission de este frame sea lento.
3. Un WaitForPresent sin pena ≠ GPU ociosa; el Deep Profiler infla; los datos de memoria/render del Editor ≠ dispositivo.
4. La estadística Triangle cuenta triángulos renderizados este frame; multipass/cámaras duales la duplican — cuando discrepa de los conteos de triángulos del DCC, revisa aquí primero.

**Batching e instancing**

5. SRP Batcher fallando en silencio en dispositivo: un Uniform declarado en el CBuffer pero ausente de Properties (específico de GLES; el Editor muestra compatible).
6. Keywords sobrantes dejados en materiales serializados rompen el batching; tras limpiar el costo puede diferir ~20%.
7. MaterialPropertyBlock rompiendo SRP; olvidar el código de instancing en un pass de un shader multipass; la carga de AssetBundle perdiendo el flag Static.
8. Instancing en pérdida neta: CPU baja, GPU Present sube, framerate baja — confirma headroom de GPU primero en escenas de conteos grandes de vértices.
9. Afinar RenderQueue para batching forzado rompe el Early-Z, pasando Overdraw a la GPU en low-end; fusionar a mano un mesh enorme destruye la locality espacial y desactiva el culling de CPU.

**Lado GPU**

10. Un shader muestreando _CameraDepthTexture disparando un re-render de profundidad, duplicando DrawCalls.
11. R11G11B10 no tiene canal alpha → la cadena de post-proceso pierde alpha; el post-proceso multipass encadenado se come ancho de banda.
12. Las métricas de ancho de banda no son comparables entre dispositivos — solo longitudinal; Mipmaps inefectivos (todo el muestreo en Mip0) es un consumidor oculto de ancho de banda.
13. Depender del culling por hardware HSR/FPK: flushes por capacidad llena, Early-Z desactivado, sin efecto en transparencia — el control de complejidad de escena sigue siendo el cimiento.
14. CommandBuffer no siempre es más rápido: los copy-backs Blit pueden spikear el Present, el thrash de RT es case-dependent — verifica cada ítem en dispositivo.

**Reglas generales de decisión**

15. DC alto pero Batches bajos y tiempo sin pena → no persigas DC.
16. Cuota de primitivas visibles < 50% → parte modelos grandes para conservar granularidad de culling.
17. Antes de optimizar, localiza el segmento (culling/submission/espera/costo fijo) y el lado (CPU/GPU); un segmento de espera alto → mira primero métricas de GPU.
18. Cada umbral es un valor de referencia: corre el dispositivo objetivo por el método de verificación "desactiva ítems uno por uno" para establecer tu propio baseline.