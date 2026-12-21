# Playbook de Optimización de Animación

> Playbook agnóstico de motor. Todos los números son valores referenciales empíricos; re-valida en los dispositivos objetivo antes de fiarte de ellos.
> Este archivo cubre solo mecanismos, reglas de decisión y patrones de optimización; los pasos de investigación concretos siguen la toolchain del proyecto.

## 1. Composición del costo de animación

### 1.1 Desglose por tipo de costo (ver a qué etapa se va el dinero)

El costo de animación CPU/GPU por frame se divide en al menos seis etapas, cada una mapeando a una entrada distinta del Profiler — empareja antes de investigar:

| Etapa | Contenidos | Características de costo |
|---|---|---|
| Sampling/evaluación | Muestreo de curvas del clip sobre el tiempo, evaluación de la máquina de estados, blending de layers | Correlaciona con conteo de clips, huesos, layers, Animators; Mecanim puede ser multihilo |
| Rebinding | Animator.Initialize / RebuildInternalState: carga de clips + creación de estructura interna | Pico one-off en Instantiate / SetActive; la instanciación frecuente lo amplifica a costo sostenido |
| Skinning | SkinnedMeshRenderer transformando vértices por matrices de huesos | Costo ≈ triángulos del skinned-mesh × conteo de huesos — el pesado de CPU en escenas de "muchos personajes" |
| Constraints | Constraints padre-hijo, solving de Aim/Constraint | Un solve de matriz por constraint; escala lineal con el conteo de cadenas |
| IK | Solving de IK de pies/manos | Conteo de personajes × conteo de cadenas IK; los personajes off-screen pagan completo salvo culling |
| Culling | Culling de visibilidad del Animator (Cull Update Transforms / Cull Completely) | La política de culling decide si los off-screen siguen evaluando/skinneando |

Los dos sistemas de animación se listan aparte en el Profiler: `Animator.Update` (Mecanim) y `Animation.Update` (Legacy) son módulos distintos — confirma cuál usa el proyecto antes de atribuir costo.

### 1.2 Qué leer y qué cuenta como sobre-presupuesto

- **Cuatro lecturas core del módulo de animación** (convención de Profiler en dispositivo / reportes de performance): pico de conteo de clips de animación, media CPU de Animator.Update, media CPU de Animation.Update, media CPU de MeshSkinning.Update.
- **Lee los umbrales por el rango corporal, no la media**: toma valores del rango corporal 5%–95%; la referencia empírica es media del rango corporal CPU de cada lectura < 3ms. Una media normal no significa ausencia de problema — la cola larga se promedia.
- **Responsabilidad del costo de skinning**: MeshSkinning.Update se mueve por triángulos × huesos; el conteo de huesos afecta principalmente a ProcessAnimationsJob, mientras que Optimize Game Object (OGO) afecta la etapa de objeto sucio/write-back — sin correlación necesaria entre las dos; la medición en dispositivo es la autoridad, no infieras todo el costo de animación del conteo de huesos.
- Los avisos estilo "demasiados skinned meshes" afectan principalmente a MeshSkinning.Update y Animator.Update; si la cuota de CPU de la página de animación no es alta, no te preocupes.

### 1.3 Métricas de memoria de AnimationClip (no agarres la regla equivocada)

| Lectura | Significado | Conclusión |
|---|---|---|
| FileSize | Tamaño de archivo en disco | Irrelevante en runtime |
| MemorySize (Profiler) | Lectura de memoria en runtime | Bajo Editor incluye serialización + archivo original, dos copias — **no confiable**; en dispositivo aproxima a BlobSize |
| BlobSize (Size del Inspector) | Tamaño binario deserializado | **La referencia confiable de memoria en dispositivo** |

Regla: re-mide en dispositivo antes de sacar cualquier conclusión de memoria de animación; bajo Editor, lee el tamaño mostrado en el Inspector para la huella en dispositivo.

**Mecanismo de compresión de memoria**: la compresión de animación esencialmente pone a cero los valores demasiado cercanos a cero, volviendo las curvas en curvas constantes — no solo reduce decimales. Por eso:

- La compresión de animación genérica paga claramente; la info de animación Humanoid ya vive en espacio de Muscle (ya recortada, pocos valores cerca de cero), así que reducir precisión paga poco — para achicar más, sube el Error de compresión.
- Referencia empírica: reducción de keyframes + compresión de precisión sobre animación importada de FBX ahorra ~80%–90% de memoria; el post-procesado de import sobre la mejor compresión del motor (strip de curvas de escala, truncado de precisión de float) ahorra otro ~40%. Los AnimationClips hechos a mano ya son pequeños — sáltalo.
- El error de compresión de rotación va en grados; el de Position/Scale es porcentaje de desviación, nominalmente 1–100 pero puede ser mayor en práctica y aún funcionar. Criterio de ajuste: el tamaño más chico con desviación visualmente aceptable.

### 1.4 Mecánica de carga y empaquetado

- La carga de assets Unity = deserialización; el archivo de serialización AnimationClip del FBX ya contiene la data de curvas y carga directo; **los archivos .anim standalone no guardan data de curvas y apuntan al archivo fuente**, pasando por parseo del fuente + conversión de formato al cargar.
- Consecuencia (referencia empírica): bajo serialización de texto, la carga de .anim standalone puede costar 50×+ el caso embebido en FBX (peor si se editó y guardó), ~2–3× bajo binary. Daña principalmente el play mode del Editor; impacto limitado tras empaquetar.
- Destruir un AnimatorController no libera sus Clips referenciados — necesitas reference counts a cero + UnloadUnusedAssets.
- Timing de eventos de animación: los eventos disparan tras la evaluación — un Animator instanciado dentro de un callback de evento solo se evalúa el frame siguiente; para efecto en el mismo frame llama `Animator.Update(0)` al Animator nuevo.

## 2. Skinning y muchos personajes homogéneos: tres rutas

Todas las rutas parten de la misma fórmula: costo de skinning ≈ triángulos del skinned-mesh × huesos, más la multiplicación de jerarquía Transform y write-back por frame. La optimización se divide en dos capas: **nivel de parche (optimización de skinning CPU — haz esto primero)** y **nivel de arquitectura (mover skinning y evaluación de animación fuera del pipeline regular)**. Las tres rutas de arquitectura son reworks mayores, no parches mínimos — **prototipa y mide antes de decidir**; no despliegues en bloque.

### 2.1 Optimización de skinning CPU (nivel de parche)

| Técnica | Mecanismo | Magnitud de referencia |
|---|---|---|
| Optimización de update de Transform | Lecturas/escrituras globales de Transform (multiplicación recursiva de matriz local, sin ruta de caché) pueden tomar ~30% del CPU de frame de huesos dinámicos/skinning; cachea matrices locales, reduce multiplicaciones, fusiona write-backs | ~30% de cuota = es objetivo de optimización |
| Batching de matrices con SIMD | Batch-computa los productos matriz de hueso × BindPose con instrucciones SIMD, reemplazando la multiplicación elemento a elemento | Ahorra 40%–50% (referencia medida en dispositivo) |
| Job-ificación + dispatch temprano | Mueve el loop por hueso del LateUpdate del main thread a Worker threads; el script de dispatch usa execution order para despachar Jobs lo antes posible, maximizando la utilización de worker threads | El costo del main thread puede caer a dígitos únicos de porcentaje del original |
| Baking y compresión | Saca las partes estáticas de las cadenas dinámicas; reduce huesos; baja la influencia de huesos por vértice (2 huesos bastan en low-end) | Cae linealmente con triángulos × huesos |

- Alternativa de vertex-animation: efectos mínimos de banderas/pasto/ondulación se pueden buildear a meshes de secuencia de frames vía BakeMesh (memoria por cómputo); el bake tarda, hazlo durante la carga; unidades de cientos × few-hundred-triangles corren suaves en low-end.

### 2.2 Animación GPU: tres rutas (nivel de arquitectura)

| Dimensión | Ruta A: texture skinning | Ruta B: Instancing + ComputeBuffer | Ruta C: deformación DOTS/ECS |
|---|---|---|---|
| Portador de matrices de hueso | Matrices de huesos del frame entero escritas a una textura (packing 3×4 ahorra banda) | Textura (filas de huesos / columnas de keyframe) | ByteAddressBuffer, parseado por el Shader |
| Submission | El Shader muestrea la textura y skinne | Submission DrawMeshInstancedIndirect | Submission instanced mixta |
| Data de vértice | Skinned mesh regular | boneIDs + pesos buildeados en UV2/UV3, solo 2 huesos por vértice; ComputeBuffer de data por-instancia del orden de few dozen bytes por vértice | Máximo 4 huesos por vértice |
| Barra gráfica | Compatible GLES 2.0 | GLES 3.x Instancing | **SM5 requisito duro** |
| Batching y escala | Salta el tope de huesos del uniform-array; Android mid/low-end con 2600 tris / 24 huesos × 300 personajes gana claramente a Mecanim (medido en dispositivo) | Submission instanced; los demos llegan a miles y decenas de miles de personajes | 200+ personajes en un solo Batch |
| Costo | Más banda/fill de GPU; eventos y blending de animación necesitan trabajo custom | Pipeline custom | Todo el sistema de animación desde cero (formato de clip, layers, blending) |

Notas de ruta:

- **Ruta A**: tras escribir las matrices de huesos de todos los frames a una textura, distintos personajes muestrean rangos de frame distintos — el desync multi-personaje se resuelve naturalmente; la última fila de la matriz es siempre (0,0,0,1), así que la transmisión 3×4 ahorra banda. Trampa: extraer rotación de un clip — confirma euler vs quaternion; los quaternions de rotación deben tener norma unitaria.
- **Ruta B**: índices y pesos de hueso por vértice buildeados a canales UV, data de instancia comprimida a few dozen bytes por vértice; los draws Indirect dibujan miles de personajes en una llamada.
- **Ruta C**: el lado CPU computa SkinMatrix = (inversa de la matriz world del hueso root × LocalToWorld del hueso) × BindPose en Jobs Burst en paralelo, luego lo envía a GPU; convención de layers "solo se reproduce el layer superior"; Cross Fade vía interpolación lineal de curvas viejas/nuevas; Additive sin implementar; aún no hay componente Animator DOTS general — todo el sistema hay que construirlo.

### 2.3 Batching y cambio de outfits (problema adyacente)

- Precondición del batching skinned = **huesos compartidos + material idéntico**; SkinnedMesh no soporta batching estático/dinámico — la única salida es reconstruir el mesh.
- Cambio de outfits: matchea por nombre de hueso, luego CombineMeshes para reconstruir el SkinnedMeshRenderer — contabiliza las ganancias de batching junto con el costo de rebuild del mesh.
- Sobrescribir sharedMesh surte efecto directo (SkinnedMeshRenderer no tiene función de "refresh"), pero dispara un rebuild interno del renderer — analiza caso por caso bajo uso intensivo de alta frecuencia.

## 3. Máquinas de estados y blending de Animator

### 3.1 Evaluación con frame-skipping e interpolación de huesos

- El costo de evaluación de animación = sampling + multiplicación de jerarquía — esencialmente independiente del conteo de frames de render. Un patrón de optimización a nivel de motor (práctica madura en los módulos de animación de otros motores): corre la evaluación a baja frecuencia fija (p. ej. 30Hz), y deja que el lado de render haga **interpolación LerpBoneTransforms con frame-skipping** sobre los transforms de huesos, desacoplando las combinaciones de cuatro estados de la máquina de estados de la frecuencia de evaluación — el CPU de evaluación ya no crece proporcionalmente con el conteo de frames de render.
- Conclusión transferible: en dispositivos Unity de alta tasa de frames (60/120fps), las ganancias del lado de animación están principalmente en skinning/Transform; la evaluación se puede bajar de reloj y amortizar; al construir un framework de animación custom, diseña frecuencia de evaluación y frecuencia de submission como knobs separados.

### 3.2 Simplificación de la máquina de estados = ahorro de memoria + carga dinámica

- Un Controller gigante cargando cada Clip: residente en memoria, inicialización lenta (Initialize/RebuildInternalState). Patrón de split: mantén solo un pequeño set core de Clips en la máquina de estados; los Clips de acción periféricos se cargan/reemplazan dinámicamente bajo demanda — **la simplificación de la máquina de estados es en sí una optimización de memoria e inicialización**.
- **Final del reemplazo en runtime**: el costo de `override[name]=clip` por item crece con el conteo de Clips del Controller (escala 50ms en dispositivo con 70+ clips); `ApplyOverrides` no es bala de plata — sigue lento y produce asignaciones de heap. Final = **pre-buildea N AnimatorOverrideControllers terminados y swap-ea la referencia runtimeAnimatorController entera en runtime**, esquivando el doble costo del override por item + ApplyOverrides.
- Regla de timing: el AddClip / reemplazo dinámico ocurre en cambios de escena, no frecuentemente en combate.
- Memoria de escena NPC: el retargeting Humanoid deja a múltiples personajes compartir un set de Clips (idle/saludo etc. comunes), reduciendo el volumen de animación mantenido de "personajes × acciones" a "acciones".

### 3.3 Trampas de comportamiento de blending y máquina de estados

- **Peso del BlendTree** = promedio ponderado sobre Clips normalizados por tiempo; blendear **Clips de longitud variable** hace que la duración de salida derive con los parámetros — la lógica que depende de eventos de animación o lee Duration debe cuidar.
- **Animaciones de open/close de UI**: estado vacío que no hace nada + OnStateExit desactivando componentes; trampa = la re-entrada pasa de nuevo por el estado vacío, y **Write Defaults viene chequeado por defecto → las propiedades animadas no se restauran**; flash del primer frame → guarda el Prefab en el estado totalmente abierto.
- **Chequeo de update off-screen**: Cull Update Transforms / Cull Completely deciden si los off-screen siguen evaluando/skinneando; **Cull Completely congela a los personajes con RootMotion off-screen** — cualquier política de culling debe verificar el comportamiento "off-screen → de vuelta en vista"; updateWhenOffscreen también afecta los updates de Bounds SMR por frame.
- Lado de herramientas: al editar Transitions en lote vía UnityEditor.Animations API, las sub-máquinas de estados y BlendTrees necesitan traversal recursiva.

## 4. Partículas

### 4.1 Desglose de costo por métrica

| Etapa | Contenidos | Características de costo |
|---|---|---|
| Emisión | rate × lifetime, startCount, Burst | La fuente de los conteos de partículas; vigila los picos de frame único de Burst aparte |
| Simulación | Updates por partícula + módulos (color/tamaño/UV/respuesta de colisión) | Lado CPU, lineal con el conteo de partículas en pantalla; el conteo de módulos apila |
| Colisión | Colisión con el mundo / partícula-partícula | Cara — actívala bajo demanda, no todo on por default |
| Cobertura de pantalla | Partículas grandes alpha-transparentes superpuestas | El pesado de fill de GPU, a menudo más dolorosa que la simulación |
| Renderizado | Conteo de partículas × materiales/texturas | Cada material y cada partícula-mesh es candidato a Batch |

### 4.2 Reglas de decisión

- **Pausa off-screen**: las partículas fuera de cámara deberían pausarse/parar para ahorrar CPU; pero **hay un pico en el momento de re-entrar en vista** — la reanudación de simulación, el catch-up y los rebuilds de Batch se concentran en uno o dos frames. Validar una política de pausa exige grabar la curva de frame rate a través de "duración off-screen → retorno"; el estado estable solo no basta.
- **Topes de referencia de partículas en pantalla**: valores referenciales empíricos — partículas activas totales en pantalla ≤400, pico de conteo de sistemas de partículas ≤600 (low-end) / ≤1000 (mid-high-end), emitter único ≤50 (misma base de métrica que las filas de partículas de thresholds.md §2/4); más allá, divide emitters y batch-ea el fade-in/out. En dispositivo, lee el rango corporal 5%–95%, no picos instantáneos.
- **Interacción con Overdraw**: partículas más chicas, bordes más suaves y curvas de fade-out reducen la cobertura de pantalla — a menudo ganancias mayores que cortar conteos de partículas. Primero di si la página de partículas es alta en CPU (simulación) o GPU (fill/batching); no mezcles las dos métricas.
- **GC en callbacks**: las APIs de callback/evento de ParticleSystem que devuelven arrays por default producen asignaciones de heap — usa los overloads NonAlloc.
- **Split padre/hijo de pooling**: componentes en el nodo padre, ParticleSystem en los hijos; Activate/Deactivate opera solo sobre los hijos, el padre usa Enable/Disable de componentes — ocultar vía Scale=0 deja las partículas corriendo y desperdicia CPU.

## 5. Checklist de trampas comunes

1. Tomar el MemorySize del AnimationClip del Profiler como valor de dispositivo bajo Editor (la serialización lo duplica, no confiable) — las conclusiones de dispositivo leen el tamaño mostrado en el Inspector.
2. Los archivos .anim standalone cargan mucho más lento que FBX embebido (parseo del fuente + conversión de formato); daña principalmente el play mode del Editor.
3. Destruir un AnimatorController no libera sus Clips — hacen falta reference counts a cero + UnloadUnusedAssets.
4. Los eventos de animación disparan tras la evaluación: un Animator instanciado en un callback de evento se evalúa el frame siguiente; para efecto mismo-frame llama `Animator.Update(0)`.
5. Cull Completely + personajes con RootMotion se congelan off-screen; todo cambio de política de culling debe verificar off-screen → de-vuelta-en-vista.
6. BlendTree blendeando Clips de longitud variable — la duración de salida deriva con los parámetros.
7. Re-entrada de animación de UI por el estado vacío + Write Defaults chequeado por default: las propiedades no se restauran; el flash del primer frame necesita el Prefab guardado totalmente abierto.
8. Meshes de vertex-animation puro falsean el frustum culling — arregla los bounds a mano.
9. Los huesos se facturan por set: 40 configurados pero 30 usados aún cuestan como 40.
10. Quaternions de rotación extraídos en rutas de skinning GPU con norma ≠ 1 fallan directo; la adaptación de muestreo tex2Dlod en low-end necesita medición.
11. Sobrescribir SkinnedMeshRenderer.sharedMesh no tiene función de refresh — surte efecto directo pero dispara un rebuild interno.
