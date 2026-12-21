# Playbook de Job / Burst / DOTS y backend de scripts

> Para la capa del modelo de ejecución de Unity: cuándo vale mover cómputo a Worker threads (Job/Burst), la ruta ECS/DOTS para cómputo homogéneo a gran escala, y el lado de ingeniería del backend de scripts IL2CPP/AOT.

## 1. Cuándo usar Job/Burst: prerequisitos de decisión

- **Arregla primero la organización de datos, luego añade Burst.** Escalera medida (200 cubes × 400 lookups): `World.Active.GetLookup` crudo 2.89ms → lookups a la mitad 1.31ms → lookups extraídos del bucle con estructuras de datos pre-organizadas 0.718ms → más Burst **0.045ms**. Burst aún rinde ganancias de orden de magnitud sobre código ya optimizado, pero el rework de organización de datos es prerequisito — invierte el orden y las ganancias se comen solas.
- **DOTS no es bala de plata.** La lógica de negocio se queda en C# Mono/IL2CPP regular; DOTS es solo para **cómputo homogéneo a gran escala** (entidades masivas, simulación de enjambres, operaciones matriciales en bloque). Criterio de decisión: solo vale evaluarlo cuando hay miles de unidades del mismo tipo en pantalla, o los loops por-objeto-por-frame se vuelven hotspots.
- **Precedentes de Job-ificación existentes**: mover el cómputo de matrices de huesos del skinning a Worker threads + dispatch temprano puede comprimir el costo del main thread a dígitos únicos de porcentaje del original (anim.md §2.1); el solve de cloth Job-ificado gana al plugin por varios múltiplos (physics.md §2.1). Estos son el tier medio "sin DOTS, solo Jobs".

## 2. Modelo de ejecución de Jobs: mecánica y trampas de interpretación

- **Jobs son un framework de scheduling, no de programación.** La lógica se encapsula en un Job que el motor programa en Worker threads; los datos cross-thread deben pasar por NativeContainers (`IJobParallelFor` etc.) — los tipos managed planos fuera de containers son todos copias (overhead de marshalling), no memoria compartida.
- **Lee la vista de threads del Timeline en el Profiler.** La carga DOTS/Job vive en Worker threads — **un frame rate alto en el main thread no significa ausencia de cuello de botella**; usa la vista Timeline para ver el placement de Jobs y la carga inter-core. El debugging con breakpoints y `BeginSample` necesitan `[WithoutBurst]` para surtir efecto.
- **RenderThread alto ≠ presión de renderizado**: puede estar esperando Jobs de MeshSkinning/Cloth (rendering.md §1.2); bajo el paquete de renderizado multihilo el main thread solo ve RenderLoopJob mientras el costo real de submission queda oculto — prueba con el paquete no-multihilo.
- **EntityCommandBuffer tiene un frame de retraso.** Los comandos ECB no se ejecutan de inmediato; ECBSystem los re-ejecuta el frame siguiente. Trampa clásica: una entidad creada vía `ECB.CreateEntity` dentro de un Job solo existe el frame siguiente, así que la lógica seguidora que depende de ella va un frame atrás. Todo requisito de "entidad creada este frame, leída este frame" necesita chequeos explícitos de timing del ECB; recomendado: crea primero una entidad Tag placeholder y deja que ECB solo migre.
- **Referencia de escala**: 128.000 entidades corriendo normalmente a ~85fps en un PC mid-range; 10.000 espadas voladoras saliendo en formación aún ~60fps — ECB+Jobs soporta entidades a gran escala; pero las trampas del caso vinieron mayormente de "llevar hábitos de GameObject a ECS".

## 3. Ruta DOTS/ECS: organización de datos y esenciales de arquitectura

- **Los cache hits determinan la eficiencia de traversal**: traversar un array 2D por fila (memoria contigua) vs por columna (acceso saltarín) puede diferir en decenas de veces; la esencia de las ganancias de ECS es recomponer acceso aleatorio en acceso lineal. Los componentes se organizan como arrays homogéneos contiguos (Chunks); los Systems traversan arrays, no objetos.
- **Structs simulan polimorfismo**: los componentes ECS no pueden heredar; alinea el layout de campos de cada subclase en un struct (cabecera común + campos por estado), interpreta la memoria por un campo de estado — una "máquina de estados polimórfica" con value types y GC cero.
- **Pasa datos entre Systems vía message entities / DynamicBuffers**: no dependas directamente de los resultados intermedios de otro System; escribe entradas/salidas como DynamicBuffers adjuntas a message entities, apóyate en el orden de dependencia de Systems para el timing — naturalmente Job-friendly.
- **Ganancias de la separación lógica/presentación**: la misma lógica corre en cliente/servidor (sin renderizado, sin GameObjects); el replay determinista soporta grabaciones y reconexión; la consistencia cross-endpoint es verificable; la lógica es testeable unitariamente. Los frames de lógica avanzan a un paso fijo; cuando la presentación pierde frames, hace catch-up — el loop de catch-up necesita un tope.
- **Pre-cachéa referencias de Entity dentro de Systems**: tirar la lista completa de entidades cada vez es un anti-patrón (caso: 500 entidades extraídas completas = ~10ms de overhead de init); cachea referencias, refresca incrementalmente.
- **Red lines de costo de servidor medidas por match**: la misma lógica en un servidor de 8 cores, 50ms/match → 13 matches por máquina; comprimido a 20ms/match → el conteo de máquinas se reduce a la mitad. Mide líneas de presión por costo de lógica por match, no por frame rate del proceso.
- **Verificación de consistencia**: sistemas tipo lockstep cross-endpoint — corre 10.000 veces con inputs idénticos; inconsistencia por encima de ~1.5% de los runs debe arreglarse (convención de industria).

### 3.1 Técnicas generales de optimización: acceso a datos cache-friendly

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> La expansión a nivel de mecanismo del primer punto de §3 "los cache hits determinan la eficiencia de traversal" — los principios no son específicos de ECS; aplican a cualquier traversal data-intensive.

- **Colecciona solo los datos que te importan, y deja que el bloque entero entre a la caché rápida**: cuando un System ejecuta, colecciona solo los Componentes que le importan — el runtime de CPU carga ese bloque contiguo entero a la caché rápida, reduciendo el conteo de Cache Miss y subiendo el hit rate. El contraejemplo es el "hábito de objeto": tocar un campo arrastra todo el grafo de objetos a la caché. ECS encaja extremadamente bien con arquitectura SIMD data-intensive, apilando ganancias adicionales.
- **Cuidado con los tirones indirectos de las APIs de alto nivel**: el acceso a propiedad como `transform.position` añade toda la data relacionada del GameObject a la caché, desperdiciando espacio de caché precioso; bajo ECS solo el campo Position entra a memoria. Regla general: **cuanto "más arriba" la ruta de acceso, más data irrelevante se arrastra a la caché de paso** — los loops calientes deberían agarrar data cruda primero (campos de componentes / elementos de array), no cadenas de propiedades de objetos.
- **La jerarquía de almacenamiento determina el valor del hit**: memoria → L3 → L2 → L1, la latencia de acceso cae por órdenes de magnitud por nivel (cuanto menor la caché, más cerca de la CPU, más rápida y menor capacidad); la CPU predice los lookups nivel por nivel y baja a memoria misma en un Miss. La localidad de acceso (temporal + espacial) decide en qué nivel aterriza la data — es la causa raíz de "traversal por fila vs por columna diferenciándose en decenas de veces".
- **Acceso por ID / orden contiguo**: los layouts de memoria data-oriented son naturalmente apretados y encajan con la mecánica de caché de las CPUs modernas; ECS referencia entidades por ID en vez de punteros, así que múltiples Jobs accediendo a la misma entidad en paralelo evitan Data-Race manteniendo el stream de acceso contiguo y evitando cache thrash. La traversing bruta (solo loopear, sin optimizar) es nativamente cache-friendly y rápida; a la inversa, estructuras espaciales como quadrtrees desordenan el orden de caché — la complejidad algorítmica baja, pero la ejecución de CPU puede no volverse mucho más rápida (ambos sorts importantes en pipelines de ray-tracing existen para ordenar data).

## 4. Burst y el pipeline de compilación

- **Burst se basa en LLVM**; línea oficial: "hasta 30% más rápido que C++ en el mejor caso" (optimización agresiva + asignación de registros).
- **Burst compila el output del pipeline IL2CPP** — el baseline IL2CPP (cómputo promediando 1.5–2× vs Mono) es prerequisito; las ganancias de Burst se descuentan en proyectos Mono.
- **El dividendo de memoria de IL2CPP**: a diferencia de Mono, IL2CPP puede devolver memoria libre de GC al OS — la red line de "el heap solo crece" se puede relajar un notch bajo IL2CPP (cross-check: scripts-gc.md §2 comparación de backends).
- **Cuatro razones detrás del retiro de Mono**: licensing / performance / costo de mantenimiento / soporte 64-bit; la dirección oficial es IL2CPP + Burst. Esto fundamenta la "selección de backend", no "migra ya".

## 5. Ingeniería IL2CPP / AOT

### 5.1 Cadena de decisión del backend

- **Orden de decisión**: políticas de store 64-bit → Android fuerza IL2CPP; iOS es AOT-only. Sin necesidad de hot-update de DLLs C#, envía Mono al inicio del proyecto e IL2CPP para el release.
- **Con necesidad de hot-update de C#**: bajo IL2CPP usa HybridCLR (nivel runtime) o ILRuntime (interpretado, un escalón grande de performance abajo); cuando los metadatos de una VM de terceros no alcanzan a IL2CPP, el mecanismo de metadatos suplementarios soporta genéricos AOT.
- **Advertencia sobre la comparación de tamaño**: `libil2cpp.so` de Android 40MB vs `libmono.so` 3MB — **comparar tamaños crudos no significa nada**: el primero contiene toda la lógica compilada a C++, el segundo es solo la VM; el driver principal del crecimiento de paquete de IL2CPP = la explosión de código C#→C++, mejorando continuamente en versiones nuevas.
- **Por qué el PSS de IL2CPP excede a Mono**: 64-bit + expansión de genéricos aparece en Code / Native Heap / Private Other (cross-check: memory.md §① taxonomía); en iOS, los arrays managed grandes viven en la región VM_ALLOCATE — cambia Instruments a All VM Regions.

### 5.2 Stripping y trampas de build

- **Trade-off de Strip Engine Code**: marcarlo también elimina Engine Code; línea oficial: "activarlo reduce el tamaño de código; si algo se rompe, desactivarlo". **Actívalo con cuidado en proyectos de reflection / hot-update**.
- **Checklist de reducción de tamaño IL2CPP** (ganancias de memoria y paquete): 1MB de C# ≈ 3MB de binario IL2CPP; quita Built-in Packages sin uso; reduce la generación de Lua Wrap; link.xml preserva hasta nivel de clase; Managed Stripping Level=Medium (High es más duro pero más arriesgado); iOS ARM64 only; strip de símbolos pero conserva symbol.zip. Empieza a mitad de proyecto, no cerca del lanzamiento.
- **Trampa de incremental-build de Xcode**: tras el codegen de IL2CPP, C# sin cambios pero mtimes tocados en archivos como `Preprocessor.h` disparan un recompile completo — sincroniza por diff de contenido (svn/herramientas diff) para esquivarlo.
- **Las herramientas de benchmark se quedan ciegas en el backend**: algunos reportes comerciales pierden detección de resource-management, GPU-performance y heap-memory en modo IL2CPP — **los tests que cubran esos tres deben buildear con Mono**, si no es un punto ciego de datos (principio general: al cambiar de backend, confirma que la cadena de monitoreo sigue viva).

## 6. Checklist de malentendidos comunes

1. **Frame rate alto en main thread = sin cuello de botella** ✗ — la carga de Jobs vive en Worker threads; lee la carga inter-core en la vista Timeline.
2. **DOTS lo pone rápido** ✗ — arregla primero la organización de datos, luego Burst; la lógica de negocio se queda en C# regular, DOTS solo come cómputo homogéneo a gran escala.
3. **Acceder objetos managed libremente dentro de Jobs** ✗ — todo fuera de containers es copia por marshalling; la data cross-thread pasa por NativeContainers.
4. **ECB.CreateEntity legible el mismo frame** ✗ — re-ejecutado el frame siguiente; la lógica sensible a timing crea entidades placeholder primero.
5. **libil2cpp.so más grande que libmono.so = IL2CPP está inflado** ✗ — el primero contiene todo el código de lógica, el segundo es solo la VM; distintos denominadores.
6. **El heap solo crece bajo IL2CPP también** ✗ — IL2CPP puede devolver memoria al OS (Mono 2.x es el de solo-crecer); lee la red line por backend.
7. **Burst rinde igual en proyectos Mono** ✗ — Burst compila el output del pipeline IL2CPP; el baseline IL2CPP es prerequisito.
8. **Strip Engine Code, solo actívalo** ✗ — actívalo con cuidado en proyectos de reflection/hot-update; la primera reacción ante roturas es desactivarlo y re-testear.

## 7. AoS/SoA y la capa de mecanismo de caché (complemento)

> Fuente: lista de merge del corpus A5/B9/B14/B15 (añadido 2026-12). Los archivos originales del corpus se retiraron con la biblioteca de casos; solo quedan las conclusiones de entrada. Para selección de herramientas y conclusiones de caché de texturas en la capa de mecanismo, ver cache-miss-and-simd.md §2, §3.

### 7.1 Condiciones límite de AoS/SoA (A5)

<!-- source: data/forum/topics/890905-if-soa-is-faster-than-aos...md L100–114 (DreamingImLatios)；751653-...fibonacci-man.md L36–40 -->

- **Agotamiento del stream de prefetch**: los prefetchers de hardware trackean un conteo limitado de streams de acceso; por encima de ~8 componentes, el acceso intercalado/multi-stream derrota el prefetching — usa layouts de interleave bloqueado estilo XXXXYYYY_ZZZZ para que cada stream se mantenga contiguo.
- **Amplificación de acceso aleatorio**: tras AoS puro → múltiples arrays SoA, el acceso aleatorio al mismo índice produce cache misses × conteo de arrays; solo la traversal secuencial cosecha el dividendo de SoA.
- **Contraejemplo**: estructuras pequeñas con lectura/escritura de alta frecuencia, como blending de animación — el type punning AoS (reinterpret del struct entero) en realidad gana. SoA no es incondicionalmente más rápido.
- **Posicionamiento de Burst**: hace fácil escribir SoA + SIMD (la vectorización la hace el compilador), no reemplaza las decisiones de organización de datos.

### 7.2 Capa de mecanismo cache-friendly de ECS (B9)

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> La expansión a nivel de mecanismo se mergeó en §3.1 "Técnicas generales de optimización: acceso a datos cache-friendly" (mismo corpus de fuente); aquí solo queda el puntero de entrada B9 y la conclusión incremental.

- **El acceso por ID evita Data-Race**: las entidades se referencian por ID en vez de punteros, así que múltiples Jobs accediendo a la misma entidad en paralelo no necesitan locks — la ventaja única de ECS sobre la traversal OO por punteros (no expandida en §3.1).

### 7.3 Layout secuencial y estilo de traversal DOTS (B14/B15)

<!-- source: …/articles/EDU_LogicalTree.txt L32；UWA_LCTree.md L40；data/forum/topics/759761...md L72 -->

- **El layout secuencial sube los hit rates**: la data de logical-tree/DOTS dispuesta en orden de acceso mejora los cache hits (cross-check con §1 data-organization-first y cache-miss-and-simd.md §1 "orden de traversal > estructura de datos"; esa sección también lleva la fórmula de ganancias DOTS).
- **Límite cuantificado de las ganancias DoD**: para objetos individuales, OO es solo ligeramente más lento; la brecha de orden de magnitud se abre recién con objetos homogéneos masivos — no corras a la conversión DoD completa a escala pequeña.
