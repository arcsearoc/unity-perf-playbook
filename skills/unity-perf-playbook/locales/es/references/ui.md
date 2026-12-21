# Playbook de Performance de UI Unity

> Un playbook de optimización de performance de UI para Unity, cubriendo problemas de performance comunes en UGUI / NGUI / FairyGUI. Todos los thresholds son referencias empíricas — re-verifica contra la tier de dispositivo objetivo (alta/media/baja) del proyecto antes de adoptar.

## 1. Métricas de performance de UI y thresholds de referencia

La performance de UI no tiene una línea roja única — léela en grupos por base de medida. Los valores abajo son referencias empíricas y **deben re-verificarse por medición en la tier de dispositivo del proyecto (alta/media/baja)** recién volverse estándares de proyecto.

### 1.1 CPU / DrawCall

| Métrica | Valor de referencia | Notas |
|---|---|---|
| UI DrawCall (pico en el momento de switch de pantalla) | < 40 (línea roja) | valor de experiencia medido en móvil |
| UI DrawCall (objetivo steady por pantalla) | 20–30 | dentro de 30 usualmente mantiene el rendering de UI bajo 3ms |
| Total scene DrawCall | 0–200 solo referencia (rango principal de baja-end 0–150) | correlaciona fuertemente con el tipo de bottleneck, no es un valor seguro |
| Tiempo de CPU de UI (SendWillRenderCanvases + BuildBatch etc.) | 0–5ms preferido | rango medido en móvil; el baja-end necesita su propio tope |
| Share de overhead de Culling de UI | 10%–20% | anormalmente alto → chequea profundidad de jerarquía de UI y conteo total de elementos |

**Notas de base de medida DC**: al comparar entre tools, defiere a Frame Debugger / estadísticas de Batch del engine; el conteo de DrawCall en el Unity Profiler aproxima el conteo de llamadas glDrawElements y no es directamente convertible a la base de medida Batch. Al localizar DCs excesivos, mira cómo CanvasBatchIntermediateRenderer.RenderSubBatch particiona.

### 1.2 Magnitudes de memoria

| Métrica | Valor de referencia | Notas |
|---|---|---|
| Heap de memoria UGUI (módulo UI) | ≤ 3MB | muestra sana medida en móvil a escala ~1.3MB |
| Heap de memoria NGUI | Total ≤ 30MB (empuja a 20MB) | base de medida de asignación acumulada durante testing; los mesh buffers de NGUI corren inherentemente más grandes, relaja por ~un orden de magnitud |
| Memoria de font texture | < 10MB | contra-ejemplo: dos sets de font chino en +50MB cada uno; evita atlases de font dedicados para texto artístico/impacto |

### 1.3 Anclajes estructurales

- Vértices por Canvas: **< 1000 no necesita split** (nivel de feature-panel típico); **2000+ necesita split** (nivel de panel complejo multi-página). Calibra con los paneles típicos del proyecto por medición.
- Vértices por elemento de texto: **> 300 rompe dynamic batching** (Outline/Shadow multiplican vértices; una regresión medida de 2→7 DC se ha visto).

**Principio de lectura**: cada threshold es solo un punto de partida para "localizar → confirmar con Profiler → atribución a nivel de frame"; el veredicto final regresa a la medición en el dispositivo objetivo.

## 2. Mecánica de rebuild: Rebuild y dirty flags

El costo de rebuild de UGUI se parte en dos fases con bases de medida de observación distintas y remedios distintos:

- **Fase Rebuild** (`Canvas.SendWillRenderCanvases`): por elemento de UI. Cambiar Color, ancho/alto, Alpha, Enable o escala todos lo disparan, y refresca el estado de Transform de todos los elementos del Canvas como efecto lateral. **Un move puro no dispara SendWill.**
- **Fase Rebatch** (`Canvas.BuildBatch`): por Canvas. **Cualquier cambio de elemento (incluyendo moves de posición)** dispara re-mergear el mesh entero del Canvas, acompañado de SortJob/GeometryJob en la era del sub-thread.

Localización: seleccionando Canvas.BuildBatch en el Profiler muestra la lista de Canvases rebatcheados ese frame a la derecha, pero *quién lo causó* es invisible — afíñalo con estático/dinámico separado.

### Conceptos núcleo

1. **Mesh update ≠ mesh rebuild**: reescribir los atributos de vértices de un elemento single es barato; re-mergear el mesh entero del Canvas es caro.
2. **Una UI fully static aún submitea DrawCalls cada frame** — DC es una base de medida de submission, no "solo en cambio". Esta es la base teórica de la separación estático/dinámico.
3. **El costo de rebuild es no-lineal**: a medida que los meshes dentro de un Panel crecen, el tiempo de rebuild sube superlinealmente — controlar la escala de elementos por Canvas es la primera palanca.
4. **Signatura de espera de rebuild sub-thread**: `PutGeometryJobFence` + `WaitingForJob` apareciendo como un pair con tiempo alto → la UI está esperando rebuild sub-thread (más obvio en Android); un share pairado > 80% es básicamente atribuible a rebuild UGUI.

### Trampas comunes de dirty flag

- **Animator conduciendo RectTransform.Scale dirtyea en la asignación**: dispara SendWill cada frame; el "hiding fake" estilo Scale=0 no ahorra rebuild y en realidad cuesta más (ver §4) — la única salida es parar el Animator o el GameObject entero.
- **Reescribir el mismo valor**: escribir el mismo Color/valor de vuelta a un componente cada frame aún corre el flow de dirty flag — quita la update redundante primero.
- **ScrollRect.LateUpdate** dispara SendWill temprano vía EnsureLayoutHasRebuilt — chequea aquí primero cuando el rebuild de una pantalla scrolleando es alto.

### Correspondencia NGUI

NGUI lleva el rebuild en cuatro funciones: `UIPanel.LateUpdate` (update de estado + mesh rebuild + merge de DC, el principal), `UICamera.Update` (durante detección de click), `UIRect.Update` (modo anchor OnUpdate), `UIRect.Start` (en la instantiación). **Tiempo alto de CreateVBO = señal de rebuild NGUI**; los rebuilds de TextMesh no-UI también aparecen en CreateVBO.

## 3. División de Canvas y separación estático/dinámico

La separación estático/dinámico es la primera ley de optimización UGUI (premisa: Unity 5.2+), pero primero clarificationa qué gobierna y qué no.

### Qué gobierna el split: BuildBatch, no Rebuild

- La separación estático/dinámico apunta a **BuildBatch (la fase Rebatch)**: cuando un elemento dinámico cambia, solo los elementos en el mismo Canvas re-mergean su mesh — aislar elementos dinámicos achica el blast radius.
- **El recómputo de UV/layout dentro de SendWillRenderCanvases no se ahorra con el split** — solo el control de frecuencia de update ayuda (throttling, quitar writes redundantes).
- **No linealidad del mesh**: a medida que los meshes dentro de un single Canvas crecen, el tiempo de rebuild sube superlinealmente — controlar la escala de elementos por Canvas es el motivo primario del split (anclajes en §1.3: < 1000 verts no split, 2000+ split).

### Principios de split

- Los batches son por-Canvas, re-ordenados por material + render order; las pantallas complejas (multi-tab, multi-subpanel) reciben su propio Canvas.
- **Splitea de nuevo por frecuencia de update**: los elementos de alta frecuencia (countdowns, health bars, piezas animación-conducidas) reciben su propio Canvas para no arrastrar elementos estáticos.
- **No sobre-fragmentes**: over-splitting → DC más alto + gestión de oclusión cross-Canvas más difícil. Cuando hay muchos elementos dinámicos chicos, el endgame es a menudo UI shader-driven (trocar computation del lado GPU/vértices por CPU rebuild — no siempre vale, confirma que el bottleneck es del lado rebuild primero).
- Scopea el split a solo los elementos necesarios; cuando objetos 3D deben intercalarse con capas de UI, nota que `Image.sortingOrder` es sobreescrito por el batching UGUI — splitea el Canvas y setea sortingOrder en el Canvas en vez.

### Localizando el blast radius de un elemento dinámico

- Con contenido estático/dinámico mixto, cualquier cambio de elemento dinámico → el Canvas entero rebatchea.
- Selecciona `Canvas.BuildBatch` en el Profiler para ver la lista de Canvas rebatcheados del frame; combina con modo wireframe de SceneView + el panel UI del Profiler para chequear conteos de vértices por Canvas por Batch, afinando Canvas por Canvas.

### Vertex color vs TintColor (el pair de trade-off para recoloración frecuente)

| Método de recoloración | Costo de rebuild | Costo de DrawCall |
|---|---|---|
| `Image.color` (vertex color) | Dispara Rebuild | Sin DC extra |
| `Material` Tint Color | Sin Rebuild | +1 DC por material |

Cambios de alta frecuencia → vertex color; íconos grandes de baja frecuencia pueden usar Tint.

### Detalles de soporte

- El costo de `EventSystem.Update` = disparo de evento + detección de evento; para detección, engancha un GraphicRaycaster dedicado a sub-Canvases para afinar la búsqueda de raycast, y limpia Raycast Target en elementos no-interactivos.
- ScrollRect con Pixel Perfect también on → OnDimensionChanged mantiene SendWill persistentemente alto (detalles en §7).
- Las cinco leyes de separación estático/dinámico: Unity ≥ 5.2 / estático-dinámico en Canvases separados spliteados de nuevo por frecuencia de update / control estricto del conteo de elementos por Canvas / RectMask2D sobre Mask / lean textures.

## 4. Espectro de estrategia show/hide

No hay un setting gratis para hidear una pantalla/elemento — de lo más barato a lo completo es un espectro: **SetActive → mover off-screen → disable de Canvas → hide de Layer/Culling Mask → esquema completo Canvas dedicado + Culling Layer**. Escoge un tier por frecuencia de switch y escala de elementos.

| Tier | Método | Notas |
|---|---|---|
| Más barato (una ilusión) | `SetActive(false)` | En hide: OnDisable para todos los hijos + cadena de rebuild mismo-frame; en show: la cadena entera en reversa — "ocultar es barato" es una ilusión |
| Mover off-screen | Mueve el RectTransform fuera del viewport | Un move no dispara SendWill pero sí Rebatch; y **DC puede no bajar** — el CPU aún hace submission, el lado GPU es indiferente |
| Disable de Canvas | Para el rendering del Canvas | Ahorra rendering pero el Profiler deja de verlo, y los vértices aún cuentan hacia el mesh compartido — **la memoria sigue en los libros** |
| Hide de Layer | Switcha el Culling Mask | Solo efectivo combinado con un Canvas dedicado |
| Esquema completo | Canvas dedicado + hide de Culling Layer + deshabilita GraphicRaycaster + para explícitamente Animator/Tween | SendWill/BuildBatch genuinamente bajan tras hidear |

### El contra-ejemplo Scale=0

"Scale a 0 como hide" no funciona: los vértices seclearean → el bloque entero rebuilderia al re-showear, costando más que quedarse visible; y si el Scale es Animator-conducido, la asignación dirtyea cada frame → SendWill cada frame, peor aún. La única salida es parar el Animator o el GameObject entero.

### Criterios

- Para checar si una estrategia de hide fue bien escogida, mira si `SendWillRenderCanvases` / `BuildBatch` bajan tras el switch.
- La UI poolada solo desprende overhead cuando genuinamente se SetActive-hidea o switchea de layer; disablear el Canvas solo no ahorra memoria.
- Mover off-screen solo conviene a las pocas pantallas de switch de alta frecuencia (el costo ongoing permanece).

### Diferencias del lado NGUI

- El Panel es la unidad de rebuild de NGUI: mover un UIPanel standalone no lo rebuilderia, así que "hidear moviendo" funciona.
- El hiding es a granularidad UIPanel (el Layer de los elementos hijos es force-followed al Panel en runtime), combinado con mover off-screen como "switcha el Layer del Panel".
- Pero el costo ongoing de `UIPanel.LateUpdate` permanece — de nuevo, pantallas de switch de alta frecuencia solo.

## 5. Atlases y formatos de textura

### El mecanismo shell de SpritePacker

- **Un Sprite es un shell; el Atlas es lo que entra al paquete**: dos AssetBundles cada uno referenciando un Sprite con el mismo Packing Tag → cada uno buildea su propio Atlas (una causa principal de redundancia de AB). La regla anti-redundancia: las textures fuente compartiendo un Packing Tag van al mismo nombre de AB.
- Solo sprites con el mismo Packing Tag packean juntos; el Packer Mode decide el timing de merge (merge al pack time / merge de Editor runtime).
- **Semántica de Include in Build**: checado, el atlas entra al paquete de la app (no al AB); cuando el atlas ya es administrado por un AB, **no lo chequees**, o el asset existe dos veces.
- Late bind de SpriteAtlas: checar Include in Build quita el binding manual pero pareja con issues de redundancia de Bundle; el callback `atlasRequested` habilita binding async.
- Pantallas usando pocos sprites pueden usar textures standalone directo (sin atlas); splitea atlases por convención solo cuando muchos sprites comparten pantalla.

### Convenciones de división y tamaño

1. Los atlases deben ser cuadrados con tamaños potencia de 2 (hard requirement de PVRTC, ver abajo).
2. No mezcles ETC2 con ETC1 (la mezcla co-existe dos formatos para transparente/opaco).
3. Estandariza el naming de imágenes; los planners asignan la propiedad del atlas vía tablas de config para que los artists no tengan que preocuparse.
4. Tier de atlases comunes persistentes + atlases por feature; las pantallas llevan un índice de referencia de atlas; limita el scope de uso.
5. Tiers de tamaño: atlases comunes persistentes 2048/4096; por feature ≤ 1024; sube a 2048 solo tras acumular 3×1024.
6. Costo-efectividad de mover sprites chicos a un dynamic atlas: vale solo cuando mata 20+ DCs; no por debajo de 10 (10–20 es zona gris de juicio).
7. MeshType: **Full Rect** (la detección de outline de Tight puede costar memoria extra); Clamp sampling + píxeles de padding transparentes en los bordes del atlas para prevenir bleed.

### Cadena de decisión de formato de textura

- **iOS PVRTC**: debe ser cuadrado + potencia de 2. La mala distorsión de transparencia es un issue del lado decode → puede splitear el canal Alpha (cargar un alpha atlas separado en runtime, o escribir Sprite.alphaTexture en preprocesamiento de pack-time — el último es consistente cross-platform y preferido). PVRTC RGB y RGBA tienen memoria idéntica — splitear canales tradea calidad de decode por distorsión; cuenta ambos lados como "distorsión vs memoria".
- **Android**: ETC1 no tiene alpha; las imágenes transparentes pueden usar 2×ETC1 (RGB + Alpha separados) ≈ 1/4 la memoria de RGBA32. Cuando un device carece de ETC2, fallback a RGBA32 (~4×); ASTC necesita GLES 3.2, los devices viejos caen a ETC2.
- **Dither565 downscale**: difusión de error Floyd-Steinberg de 32-bit a RGB565, distorsión casi invisible; el pipeline es triggered por convenciones de file-name para post-procesamiento, **un nombre faltante = skipeado silenciosamente**; remata comprimiendo a RGB565.
- **Estándar de verificación**: confía en el formato final mostrado en el panel de preview de compresión, no en los import settings (las toolchains de compresión de distintas versiones de Unity tienen trampas de fallback).
- Si el AB de una bitmap font referencia un Atlas causa redundancia — fix seteando AssetBundleName explícitamente.

## 6. Texto y fuentes

El texto es uno de los tres hotspots de UI (un costo en cada uno de CPU, GC y memoria).

### GC: la cadena de instantiación y la cadena de refresh

- **Mesh arrays en OnEnable**: instantiar un Prefab que contiene Text a menudo pico-ea el GC en asignación de mesh array de texto — para creación de alta frecuencia, pool-ear objetos / reusar vía SetActive en vez de Instantiate.
- **Zero-GC refresh chain**: tres fuentes de asignación = concatenación de strings / número-a-string / boxing de formato. Usa los `SetText(StringBuilder / char[] / overloads numéricos)` de TMP para bypassear el string, rework-eando la lógica de formateo para escribir directo en un buffer reusable. Nota: **el Editor a menudo deja bloques de debug code asignando** — juzga zero-GC en device.
- Principio de refresh: actualiza solo cuando el valor mostrado realmente cambió — quita los write-backs redundantes de mismo valor primero.

### Memoria: expansión de FontTexture

- Un solo text mesh cache tomando > 2s (`Font.CacheFontForText`) = una expansión de FontTexture en progreso.
- Muchos sets de font y cobertura ancha de glifos → inflado de font texture; dos sets de font chino en +50MB cada uno es un contra-ejemplo medido, objetivo < 10MB (ver §1.2). Evita atlases de font dedicados para texto artístico/impacto — prefiere imágenes bakeadas.
- Dos causas de corrupción de font NGUI: expandir muchos caracteres a la vez (un FontTexture grande desde el inicio) y chocar con el rendering multithread.

### Vértices y efectos

- **Más de 300 vértices por elemento de texto rompe dynamic batching**; Outline/Shadow multiplican vértices (una regresión medida de 2→7 DC).
- Downgrade de outline en cuatro pasos: confirma necesidad → switch a font estática con outline bakeado → baja la frecuencia de update → swap a Shadow en baja-end.
- **Pérdida de variante TMP**: outline/shadow faltantes en un build suelen ser un shader_feature keyword no-colectado — añade a Always Included Shaders o colecciona vía IPreprocessShaders.
- La verdad del bold: bold en dynamic fonts = glifos estirados simulados desde los faltantes; el bold verdadero requiere shipear el peso bold.
- Dos causas de blur: píxeles/texturas desalineados, y el scaling global de Canvas Scaler forzando sampling no-entero en dynamic fonts.

### Texto-imagen y texto HUD

- Títulos grandes/texto de impacto a escala → usa **texto-imagen**: renderiza imágenes por idioma/contenido, con Textures cargadas por idioma para variantes de idioma; convención en el diseño de que el texto-imagen queda fuera de atlases.
- Los nombres de texto TextMesh en world-space cuestan 1 DC por nombre → calcula la posición de pantalla y pliégalos en un Canvas HUD para rendering unificado.

## 7. ScrollRect y listas virtuales

### Tres fuentes de jank

1. **Muchos elementos moviéndose en un frame** → el Canvas entero rebatchea.
2. **Pixel Perfect** → OnDimensionChanged mantiene SendWill persistentemente alto.
3. **Mask** → DCs stencil por elemento (switch a RectMask2D, ver §8).

### Esenciales de reuso (lista virtual)

- El sizing exacto de celda es el núcleo: ContentSizeFitter/LayoutElement debe incluir padding — sizes imprecisos causan jitter o saltos.
- Añade/quita entradas por threshold de área visible + buffer; **tras inserciones/remociones de cabeza, corrige content.anchoredPosition para prevenir saltos**.
- Object pool + refresh de datos/estado de selección vía callbacks de índice en el reuso; en casos extremos llama a `Canvas.ForceUpdateCanvases()` tras add/remove.
- No mutés propiedades de elementos a mitad de un rebuild de Canvas.
- Puntos de re-test: tiempo de primer-open, frame-time p95 durante scroll continuo, asignaciones por frame; scroll-back rápido, tap-para-seleccionar, y estabilidad de posición bajo insert/remove dinámico.

### Anclajes de tiempo

Cuando las celdas llevan animaciones Animator, **el estado scrolling y el estado idle son dos cuentas separadas**: mediciones móviles muestran ~1.9ms `Animators.Update` + ~1.6ms `SendWillRenderCanvases` scrolleando vs solo 0.3ms / < 0.05ms idle — varias veces de diferencia. Usa este anclaje para distinguir "jank scrolleando" de "jank residente" primero; las celdas Animator-conducidas solo conviene a escenas con bastante headroom de CPU — mantén los state machines simples.

### Espectro de soluciones

- Patches básicos estilo LoopScrollRect: clona un ScrollRect y parchéalo para reuso en loop.
- Soluciones basadas en componentes (p. ej. librerías estilo FancyScrollView): las Cells proveen fases de update de contenido/posición, un Scroller drivea los totales y el fetching de valores, con soporte de Loop y snapping.
- Trampa de loop-list NGUI: no dependas de selectedIndex para posicionamiento (misalignment por módulo).
- Tres moves para listas chicas de alta frecuencia estilo overhead-name: deshincha los vértices de Outline/Effect → splitea grupos de Canvas → throttlea updates por threshold de distancia de movimiento.

## 8. Mask y clipping

Un Mask tiene tres cuentas: **DC** (stencil de dos pasadas), **rebuild** (el alcance de cambios de región de clipping) e **implementación** (Mask real / RectMask2D / fake de forma / Shader).

### RectMask2D primero

RectMask2D sobre Mask es consenso cross-escena (recurre en las leyes de separación estático/dinámico, la optimización de ScrollRect y el consejo de listas scrolleadas): sin stencil, más barato en DC y rebuild. Trade-offs:

- El Mask golpea el DC de cada elemento enmascarado; con muchos elementos el impacto de rebuild también es grande — escoge por la forma de pantalla.
- RectMask2D solo soporta clipping rectangular; círculos y otras formas regulares → aproxima con **fakes Filled/polígono** (muchos vértices, deben vivir en un Panel estático).
- Un UI Shader custom bajo RectMask2D no se recorta automáticamente — añade `UnityGet2DClipping` manualmente.

### Inverse masking

"El área fuera del mask es visible" — dos approaches: copia UI-Default.shader y cambia el `Comp` del Stencil a `NotEqual`; o deriva una subclass de Image y overridea `GetModifiedMaterial` para setear CompareFunction a NotEqual.

### UI sobre partículas

Tres métodos: UI-ización pura de secuencia de frames / RenderTexture + rendering de cámara / stencil Shader + SortingLayer.

### Trampas de material

- Asignar un material custom directo a un Image dentro de un Mask es sobreescrito por el material del Mask — el approach de material debe encajar con la técnica stencil.
- Transparent blending + Clamp sampling + píxeles de padding transparentes en los bordes del atlas para prevenir bleed.

## 9. FairyGUI / NGUI: esenciales y troubleshooting

### FairyGUI

Posicionamiento: un "post-optimización dinámica" con batching automático de runtime (layout libre en el editor, re-sort de batches en runtime), complementario al "disciplina de authoring alta, desastre sin optimización" de UGUI.

- **Criterios de selección**: con un render pipeline builtin ambos funcionan; FairyGUI tiene mayor eficiencia de dev/refactor (una ventaja clara bajo refactors frecuentes de UI); **en URP sin un equipo dedicado de optimización de UI, escoge UGUI** — las reglas de sort del SRP batching difieren de las del dynamic batching y son difíciles de tunear; sin batchear, puede rendir peor que UGUI. Costos: un editor extra, los componentes no son MonoBehaviours (el debugging es una capa indirecta), y el caching builtin puede crear una "ilusión de memory leak".
- **Superficie de re-trigger de rebatch** (la lista de invalidación de FairyBatching): añadir/quitar nodos hijos, visibilidad, cambios de blend-mode, un Image swappeando Texture, playback de animación, clipping/masking, draw modes, etc. — ante anomalías de batch, camina esta lista primero.
- **Cadena de troubleshooting**: fallo de batching de imagen + texto → chequea la etapa de editor primero (residuo de placeholder/region spec) → el interleaving de efectos es un caso conocido no-solucionable → Frame Debugger hintea "over 300 verts, no dynamic batching" → chequea el dobleo de vértices de Shadow/Outline; si necesitas todos los efectos, acéptalo.
- Trampas: las loop lists no deberían usar selectedIndex (misalignment por módulo); un COLOR_FILTER en cada Image genera nuevos materiales que destruyen el batching; el batching por capas puede splitear título/fondo/ícono en múltiples List scrolls sincronizados con solo una capa recibiendo touches.

### NGUI

- **División de rebuild en cuatro funciones**: ver §2 "Correspondencia NGUI" — `UIPanel.LateUpdate` es el principal; tiempo alto de `Mesh.CreateVBO` = señal de rebuild (los rebuilds de TextMesh no-UI también aparecen aquí).
- **DC es por Panel**: los sprites del mismo Atlas en diferentes Panels no mergean; el crecimiento del mesh de un Panel hace que el costo de rebuild suba no-linealmente — el agrupamiento de Panel es la primera palanca.
- **Dirección de reducción de heap**: pool-ear vertex buffers, usar unmanaged lists para IndexBuffers dinámicos, pre-asignar List.capacity; el heap medido puede caer de 23.5MB a la escala de 9.7MB.
- **Multi-resolución**: UIRoot Scaling Style + anchors + imágenes de fondo con márgenes de crop; tres fixes para UI torcida = scaling Flexible, sprites sizeados sobre la resolución objetivo, Mipmaps.
- **Ilusión del editor**: el GC de UICamera en el Profiler del Editor (asignaciones de proxy MissingComponent) no existe en device — una muestra clásica Editor-vs-device.
- Adaptación de safe-area (notches): prefiere ajustes de anchor de RectTransform con lecturas nativas de SafeArea; cambiar el ViewPort de cámara o el scale global vía Tween/switch tiene trampas.

## 10. UI 3D y UI shader-driven: el endgame de la separación estático/dinámico

Splitear elementos dinámicos chicos en Canvases eventualmente backfirea (DC más alto + oclusión cross-Canvas difícil) — el endgame entonces es trocar las animaciones de alta frecuencia de "mesh de UI + rebuild" a **material/shader-driven**, trocando computation del lado GPU/vértices por CPU rebuild. Confirma que el bottleneck es del lado rebuild primero (señalado en §3).

- **Mask de minimap → RawImage + UV offset**: haz el UV offset dentro del vertex shader para movimiento de viewport (zero rebuild); mergear el frame en el mismo material ahorra más DC.
- **Animación de rotación → matriz de rotación vs UV**: usa fmod sobre `_Time.y` para prevenir drift de precisión; nota que worldPosition es Canvas-local (calcula el centro vía ScreenPointToLocalPointInRectangle).
- **Progress bar → alpha cutoff en PS**: bar/ring (atan2) switcheados por macro; Clamp sampling + padding de borde transparente para prevenir bleed.
- **Costos de soporte**: la UI shader-driven camina su propio render path, accounted separadamente del sistema de batching UGUI; el uso de canales de vértice como `mesh.uv2 = null` afecta directamente los conteos de Batch (ver la lista de trampas de §11); los shaders custom bajo RectMask2D necesitan 2DClipping añadido.
- **Lectura**: registra un par "tiempo de rebuild + DC" antes/después — el payoff debería mostrar SendWill/BuildBatch bajando con un ligero uptick de GPU; un rise noticeable de GPU significa que la cobertura en pantalla se fue de las manos — rein in en granularidad y cobertura.

## 11. Checklist de malentendidos comunes

Búsqueda rápida por "síntoma → causa raíz":

**Rebuild / CPU**

- Estático y dinámico mezclados en un Canvas: una animación dragea un rebuild grande → splitea Canvases por frecuencia de update.
- Mismo Color/valor reescrito cada frame → dirty flags por nada; quita los updates redundantes primero.
- Animator conduciendo RectTransform.Scale: la asignación ensucia el flag, SendWill cada frame.
- ScrollRect + Pixel Perfect: SendWill persistentemente alto; deshabilita Pixel Perfect por ahora.
- `PutGeometryJobFence` + `WaitingForJob` pairados y altos: la UI espera rebuild sub-thread (más obvio en Android) — atribuye a rebuild UGUI.
- Chequeando SendWill pero no BuildBatch: una base de medida poco clara significa la dirección de remedio equivocada (splitting vs throttling).

**Show/hide**

- Scale=0 como hide: el rebuild del bloque entero en el restore cuesta más.
- Asumiendo que mover off-screen baja DC: el CPU aún submitea, DC no baja.
- Asumiendo que disablear Canvas ahorra memoria: los vértices aún cuentan hacia el mesh compartido.
- La cadena completa de SetActive: OnEnable + cadena de rebuild mismo-frame — "ocultar es barato" es una ilusión.

**DrawCall / batching**

- Un elemento de texto sobre 300 vértices rompe dynamic batching; Outline/Shadow doblan los vértices.
- `Image.sortingOrder` sobreescrito por el batching — setea la layer en el Canvas en vez.
- Recoloración frecuente vía Material Tint: +1 DC por material — switch a vertex color.
- Material custom en un Image dentro de un Mask falla silenciosamente; un shader custom bajo RectMask2D sin 2DClipping.
- FairyGUI COLOR_FILTER en cada Image generando nuevos materiales.
- En experimentos de shader-ización `mesh.uv2 = null` incluso bajó un Batch — mira el uso de canales de vértice.

**Atlases / memoria**

- Dos ABs cada uno referenciando un Sprite same-Tag → redundancia de Atlas duplicado.
- Un atlas administrado por AB también checado Include in Build → assets duplicados.
- ETC2 mezclado con ETC1 → dos sets de formato coexisten; naming de Dither faltante → skipeado silenciosamente.
- Un AB de atlas común frecuentemente Load/Unload-ado → dos copias de assets huérfanos.
- Cinco chequeos para memoria de UI que no libera: cadenas de referencia sin resolver (un conteo Destroyed persistentemente subiendo es early warning) / HideFlags equivocado / el AB del atlas no completamente unloaded / RenderTexture no Released / fragmentación por asignación byte[] de alta frecuencia.
- Dos sets de font chino en +50MB cada uno: sets de font texture sin control.

**Listas / texto**

- Lista virtual con insert/remove de cabeza olvidando corregir anchoredPosition → saltos.
- NGUI/loop lists posicionando vía selectedIndex → misalignment por módulo.
- Instantiate de alta frecuencia de Prefabs conteniendo Text → picos de GC de mesh-array; switch a reuso.
- TMP perdiendo outline/shadow en un build → shader_feature keyword no-colectado.
tado.
