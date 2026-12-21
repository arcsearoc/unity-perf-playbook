# Playbook de Carga y Empaquetado de Assets Unity

> Metodología agnóstica de motor, sin atadura a un proyecto concreto. Todos los umbrales son valores referenciales empíricos y deben re-validarse con mediciones del proyecto.

## ① Particionado de AssetBundles y dependencias

### 1.1 Trade-offs de granularidad

- **"Un asset por AB" es un anti-patrón**: el conteo de IO explota, y en Android viejo cada SerializedFile de AB arrastra overhead fijo (~512KB/archivo — 160 ABs = 80MB); más de 16.000 archivos además ralentiza la instalación.
- **Partir estrictamente por tamaño también está mal**: cuantos más assets por paquete, mayor la memoria de cabeceras (medido: un paquete con 7.000+ materiales gastó ~2,5MB solo en cabeceras); el IO multi-paquete es menos eficiente que un paquete único. **Partir por módulo funcional > partir por tamaño de forma uniforme**.
- La vieja regla "AB único ≤1MB" venía de la cuenta de descompresión WebStream (el estado descomprimido llega a 4–5× el tamaño en disco); **puede relajarose en la era LZ4** (solo se leen los bloques necesarios bajo demanda). Dos restricciones tras relajar: el tamaño del paquete de hot-update sigue siendo controlable; los assets pequeños y fragmentados empaquetados juntos cargan mejor en un LoadAll que uno por uno.
- Referencia de merge: GB-scale, 20.000 archivos (50KB de media) reducibles a ~10.000 ABs pequeños es objetivo aceptable; opción más agresiva: un archivo grande + offsets como cuasi-sistema de archivos virtual (cabecera auto-mantenida, lectura por offset, sin file handles extra).
- Caso especial de plataforma: las plataformas de mini-games suelen limitar la concurrencia de download a ~10 — se recomiendan 2–5MB por archivo.

### 1.2 Organización del árbol de dependencias

Corre un análisis del árbol de dependencias antes de empaquetar (Root = asset principal):

- Los assets compartidos por varios Roots van a **un AB común dedicado**; consolida los Shaders en un paquete; los assets de alto fan-in (muy dependidos) deben ir standalone, o quedan "en la línea de fuego" durante hot updates.
- **La declaración manual de dependencias gana al packing implícito del motor**: poner BundleName solo en un Prefab copia implícitamente sus dependencias en cada paquete que lo referencia — la fuente #1 de redundancia, y los Shaders duplicados por paquete provocan WarmUp repetido.
- **Partir por lifetime**: un paquete long-lived que contiene texturas de un paquete short-lived es el contraejemplo clásico. Regla de agrupación: grupo común + sin dependencias entre grupos.
- Detalles de higiene: materiales que conservan referencias de textura viejas tras un cambio de Shader contaminan el árbol; sin dependencias entre Prefabs; solo assets con nombre explícito entran al índice del paquete.

### 1.3 Gobernanza de dependencias duplicadas

- Mecanismo #1: **un asset referenciado que no se empaquetó en un AB se copia en cada AB que lo referencia**. Fix: sácalo a un paquete standalone (o extrae recursos built-in) y cárgalo primero; la redundancia residual es en su mayoría assets built-in por defecto del motor.
- Criterio de detección: **picos de conteo de assets >1 = redundancia sospechada**; señal de fuga = el conteo no baja al cambiar de escena; las estadísticas de industria muestran que los ABs con redundancia pueden llegar a ~1/5 — corre la comparación de detección en cada build de paquete.
- Sitios comunes de redundancia: RawImage referenciando un Sprite directamente (saltando la capa Sprite para referenciar la textura, rompiendo el atlas común); Sprites bajo una carpeta Resources empaquetados en un AB sin generar atlas; un atlas común cargado/descargado en rotación por varias UIs dejando assets huérfanos que luego cargan una segunda copia; assets de render pipeline entrando dos veces vía settings y fuente AB.
- Criterio de ingeniería: **redundancia bajo 2% de la capacidad real es aceptable — no la arregles**; escala del payoff de fix manual: texturas de UI 50–60MB → 20–30MB.
- Fix de raíz: pipeline de build que auto-extraiga dependencias comunes (capacidad estilo CollectDependencies) + doble convención de recursos built-in.

### 1.4 Estrategia de tablas de configuración

- **No las empaquetes como ABs**: la conversión de serialización produce GC pesado e infla la memoria Mono; el enfoque SO+AB carga más rápido pero **no soporta hot-update de la estructura de la tabla** (cualquier cambio estructural corrompe el paquete viejo).
- **Ve a binario**: un layout de tres secciones (cabecera + sección VALUE + sección KEY) soporta "leer solo KEY, traer VALUE bajo demanda"; combinado con lectura escalonada por coroutine (unas cuantas cientos de entries), la memoria pico cae a escala KB y el tiempo a decenas de ms bajos (mismo volumen total, repartido entre frames). Cuatro estrategias de selección: tabla pequeña leída completa / tabla mediana con KEY bajo demanda / tabla grande con preload async / **IO separado del parseo**.
- **Mmap a nivel C++**: tras binarizar las configs, lee vía mmap en la capa nativa, saltándose la residencia del heap Mono.
- **Lazy loading por offset-longitud por fila**: calcula offset/longitud por fila al exportar; en runtime carga solo la tabla ID+offset y deserializa al llamar — el impacto medido en velocidad de acceso es pequeño (la cantidad de config usada por sesión es limitada).
- **Empaqueta varios valores en un int**: ataque/defensa/HP cada uno en su propio int es desperdicio — co-almacénalos en int32/int64; quita datos duplicados (especialmente strings) al exportar y elige los tipos de datos más estrechos.
- **Escala comparativa de librerías Json** (solo parseo, entradas en escala de millones): Newtonsoft es la mejor todo terreno (escala 7,7MB / 267ms); LitJson es alta tanto en memoria como en tiempo; FastJson es la más rápida pero con GC pesado; System.Net.Json es la peor (escala 151MB / 1,6s, explosión de GC en UTF8.GetString) — **selecciona por los tres ejes parseo + GC + memoria, medidos; no mires solo la velocidad**.
- **Escala de estructura de tablas en el lado Lua**: por fila con keys 95KB → keys retiradas 65KB → columnar 24KB (escala de polilínea de un millón de puntos) — cuanto más columnar, más pequeño; cambia legibilidad por memoria. Combinado con cinco trucos de uniquificación (strip de defaults + fallback `__index`, id-ificación de strings a @id, uniquificación de sub-tablas, pre-alocación con createtable, protección de solo lectura) el tamaño suele caer a menos de la mitad — siempre que toda la tabla sea de solo lectura.
- Red line de residencia: residencia de heap de tablas de configuración **≤20MB** (referencia empírica).

## ② Pipeline de carga y carga async

### 2.1 Descomposición del pipeline de carga en siete etapas

Una carga de asset = **cache hit → IO de disco → descompresión → deserialización → creación de objeto → Awake/OnEnable → upload/render del primer frame**. Para localizar un hitch, divide primero en etapas:

- El costo pesado al final de la carga suele ser **AwakeFromLoad + parseo de Shaders**; el hitch de la primera instanciación (decenas de ms) tiene tres causas = AwakeFromLoad / Shader.Parse / inicialización de componentes.
- El cuello de botella de carga de Shaders es **el parseo de Keywords, no el tamaño** (docenas de variantes pueden llegar a cientos de ms); el modo de mayor ROI de recortar Keywords es quitar el Fallback.
- Un período de carga bloqueado = un asset LoadAsync demasiado grande — partelo.

### 2.2 APIs de carga y estrategia de compresión

- **LoadFromFileAsync**: la más eficiente, preferida para residencia en disco — bajo LZ4 solo se leen los bloques y cabecera necesarios.
- **LoadFromMemory / web streaming**: tres copias de redundancia (bytes crudos + estado descomprimido + estado de objetos); no recomendada a escala; usos legítimos solo configs pequeñas/DLLs pequeñas. La carga por streaming legacy puede llegar a 4–5× el tamaño en disco en estado descomprimido.
- **UnityWebRequest**: descomprime en un worker thread, encaja "download + carga en memoria" como un solo flujo; Disposea el download por completo al terminar.
- La ruta de cache hit se salta la descompresión; una cola propia solo compensa por encima de ~5 requests.
- Trade-offs de compresión en cinco ejes: **tamaño de paquete, tiempo de carga, memoria, ocupación del thread de carga, soporte de plataforma** (WebGL solo acepta LZ4; ETC1 en Android viejo no tiene variante con alpha). Crunch ahorra tamaño de paquete pero cobra en tiempo de descompresión, y apilado sobre la compresión del AB el beneficio tiende a cero.
- Los time slices de carga se mapean a los tiers 50/10/4/2ms por prioridad de thread; **AUP (async upload) solo gobierna el Upload a GPU** y no tiene nada que ver con carga sync/async — en escenas con UI pesada el default async puede fragmentar más; ajusta TimeSlice/BufferSize y mide.

### 2.3 Sync/async y carga escalonada

- Async no es absolutamente suave: que LoadSceneAsync sea ~40% más lento que sync es normal; un Prefab complejo puede hitch-ea 200ms+ por una sola instancia.
- Localización en dos fases (p. ej. stutter de segundos al cambiar de UI): primero divide en "fase de carga de assets / fase de build de UI"; la **acumulación de frames** del async repartido es una causa común — pasa a sync o aumenta la cantidad por frame.
- Carga escalonada + GC durante el período de Loading + orden de dependencias: tres contramedidas para comprimir el pico de PSS.
- **Timing del warmup**: el primer lanzamiento lento ≈ compilación de Shaders (rápido una vez cacheado) — usa Shader Variant Collection (SVC) o renderiza un primer frame para mover CreateGPUProgram antes; Shaders en un paquete standalone pequeño con LoadAll al inicio y mantenidos residentes (docenas de tipos suelen ser <2MB) + WarmUp.
- La carpeta Resources es un impuesto de arranque: la tabla de índices se construye al lanzar y crece más lento con el conteo de archivos (10.000+ assets pueden costar 5–10s de inicialización en dispositivos low-end); 10.000+ ABs en StreamingAssets arrastran el arranque igual. Los web requests **deben fijar timeout** (sin fijar cae al default del sistema — pantalla negra hasta casi un minuto en low-end).

### 2.4 Cancelación de requests async y pareo de handles

- La mayoría de APIs de carga async **no tienen interfaz de cancelación** — envuelve semántica interrumpible en el load manager (encolado/fusión/descarte de requests) en vez de que cada caller invente la suya.
- **El presupuesto de handles**: cada stream de archivo abierto consume un handle; bajo el ulimit 1024 default de Android, ~500 ABs residentes topan el techo (Too many open files); los límites de iOS fueron históricamente más bajos. Contramedidas: converger ABs residentes + reusar handles con lecturas por offset en archivos grandes.
- Audita el **pareo de handles** de load/unload (Load↔Release, Request↔Dispose): handles filtrados y assets sin Release comparten la misma raíz.

### 2.5 Streaming de meshes en mundo abierto (MeshStreaming)

LODGroup tiene tres defectos bajo objetos masivos de mundo abierto: ① LOD por Prefab único — los conteos de vértices lejanos bajan pero **el conteo de objetos no**, así que DCs/cambios de estado no disminuyen; ② un Prefab lejano renderizado en su LOD mínimo o incluso culleado aún carga todos sus niveles LOD a memoria de una vez; ③ los niveles LOD se calculan cada frame — demasiado a menudo (más allá de 100m, actualizar una vez por segundo bastaría).

- **Fix con MeshStreaming** (para los defectos ②③): reference counting del mesh LOD0 + load/unload dinámico + repartido por frames según distancia — los objetos lejanos mantienen solo low-poly residente y el high-poly entra bajo demanda.
- Empareja con carga dinámica de nine-grid/Chunk: caché LRU al cruzar bordes de celda para evitar thrash; datos cross-chunk como NavMesh van en una capa Base que nunca se descarga.
- Ganchos de interpretación: picos de DC/memoria en transiciones de chunk — primero divide "fase de carga vs fase de instanciación" (localización en dos fases, 2.3); totales de mesh residente subiendo constantemente — comprueba si los reference counts llegan a cero.

## ③ Checklist de trampas comunes

1. Una tabla de configuración grande leída de una vez infla el pico Mono sin bajar — carga escalonada + lazy por fila (estrategias en 1.4).
2. Assets con sufijos de versión en sus rutas dentro del paquete (carpeta Packages) necesitan el sufijo retirado antes de fijar BundleName.
3. El stripping de variantes de Shader recoge desde las escenas abiertas en el build: empaquetar con escena vacía pierde variantes de Lightmap/Fog/Instancing — pon Lightmap Stripping en Manual y respalda Instancing con un material vacío + Shader en el mismo paquete.
4. Audita el pareo de handles de load/unload — handles filtrados y assets sin Release comparten la misma raíz (ver 2.4).
5. Web requests sin timeout — sin fijar cae al default del sistema; pantalla negra hasta casi un minuto en low-end (ver 2.3).
