# Playbook de Optimización de Performance de Scripts & GC

> Un playbook de optimización de performance para la capa de scripts managed de Unity (C# / Lua): hotspots de CPU y asignación, mecánica del GC, fugas del heap Mono, bridging Lua, paths de alto performance ffi y malentendidos comunes. Sin dependencia de diagnósticos comerciales — cada principio y técnica de localización aterriza con Unity Profiler, Deep Profiler e instrumentación custom.

## 1. Hotspots de CPU y asignación managed

### Mide primero, actúa segundo

La optimización de la capa de scripts tiene tres ejes de medición ortogonales, todos compartiendo la metodología "split por función + localización con stack en reversa":

1. **Tiempo de CPU**: stacks de llamadas de funciones (módulo CPU del Profiler o datos por frame del Deep Profiler).
2. **Asignaciones de heap**: stacks de llamadas de asignación (columna GC Alloc / vista de asignación del Deep Profiler).
3. **Residencia de referencias de objetos**: conteos de objetos, tamaños y raíces de referencia en snapshots (ver §3).

El costo de código managed apareciendo en el Top 20 de tiempo de CPU o en un reporte de asignación demanda atención. Dos técnicas generales de localización:

- **Análisis de stack en reversa**: un stack forward necesita docenas de niveles abiertos antes de que la sub-función realmente pesada aparezca; cambiar a reversa (surfacing la sub-función profunda más cara al tope) golpea el cuello de botella directo. Aplica tanto al análisis de CPU como de asignación de heap.
- **Las tres miradas de asignación de heap**: ① mira picos de asignación; ② mira asignaciones sostenidas — las asignaciones por frame se acumulan hacia el GC más fácilmente y rankean primero en prioridad; ③ en orden reverso, mira nodos padres con cuotas de asignación altas.

**Benchmarks de industria (referencias empíricas; re-valida por dispositivo objetivo)**: Top 10 funciones de stack de llamadas de asignación, asignaciones managed combinadas < 50MB por 10k frames; la asignación única de una función única >2MB merece cautela, >8MB debe evitarse (fatal). Conversión de tasa de asignación: 1KB/frame de asignación temporal @60fps ≈ 3.6MB garbage/minuto — inaceptable en dispositivos de memoria baja.

### Candidatos y métodos de confirmación

| Candidato | Confirmación | Tratamiento mínimo |
|---|---|---|
| Update/evento/coroutine único con self time alto | markers custom para partir etapas; confirma conteo de instancias y frecuencia de llamadas | baja de reloj, reduce trabajo, o cambia el algoritmo; no muevas solo el método |
| Muchos callbacks MonoBehaviour | separa el costo de callback del motor del trabajo real de script | gestión consolidada o enabling bajo demanda; verifica execution order y ciclo de vida |
| GetComponent/Find en paths calientes | confirma llamadas por frame o de alta frecuencia, no Awake/Start one-off | cachea referencias estables o registra explícitamente; maneja destrucción y reemplazo |
| LINQ, iteradores, delegates, strings asignando | enciende stacks de llamadas de asignación; confirma el statement exacto y los bytes por frame | rewrite de pasada única, resultados cacheados, o reuso de buffer; preserva la semántica primero |
| Picos Instantiate/Destroy | conteos en mismo frame, sub-llamadas de inicialización, GC subsequente | pool solo cuando la reutilización paga; define topes y reset completo |
| async/await o eventos escondiendo hotspots | chequea continuations, closures, suscripciones, thread de retorno | corta el async pointless y las suscripciones duplicadas; verifica timing |

### Mecánica de las cuatro grandes fuentes de asignación

- **Delegates/closures**: funciones anónimas que no capturan nada se compilan por el compilador en un método estático + campo de delegate estático (clase `<>f__mg$cache0`) — neweados una vez, cacheados para siempre, cero asignación; el test es `((Delegate)action).Target == null`. Una vez capturada una variable externa o `this` el compilador no puede staticizarlo, y cada llamada newea un objeto delegate (magnitud medida a nivel IL ~104B/llamada); un closure `Find(t => t.Num < i)` capturando la variable del loop mide ~2.5KB/llamada. Dos trampas de AnonStorey: los captures de loop todos apuntan al valor final; una rama condicional puede no tomarse y la asignación ya ocurrió (la primera instrucción IL construye el AnonStorey). Siete funciones de List — Find/FindAll/ForEach/RemoveAll etc. — todas toman parámetros delegate y son ofensoras fáciles.
- **Trampa de identidad de delegate anónimo**: `AddListener(_ => Test())` seguido de `RemoveListener(_ => Test())` son dos instancias distintas — el removal es no-op, y el callback se multiplica a través de ciclos Enable repetidos. Todo pair de Add/Remove de delegates debe cachejar la misma instancia.
- **Strings**: el interning solo reconoce literales de compile-time; los strings producidos por concatenación/parseo en runtime no se reusan automáticamente (`==` true pero `ReferenceEquals` false). Los strings son immutable → la concatenación en path caliente se penaliza fuerte: cachea y reusa resultados de concatenación; mantén la concatenación fuera de loops core; los grandes literales embebidos en código (texto de script/config) son desperdicio permanente no-releasable.
- **YieldInstructions de coroutines**: las llamadas clase `new WaitForSeconds` asignan un objeto subclass de YieldInstruction por uso (escala 16B; 10 coroutines @60fps ≈ 9.6KB/s) — todas deberían cachejarse estáticamente y reusarse.

### Aclaraciones de malentendidos

- **GetComponent no es "reflection"**: es un lookup nativo interno del motor (con jerarquía de caché), más caro que acceso directo a campo pero aún implementación del motor; `FindObjectOfType` es el anti-patrón de scan-every-time de la escena entera.
- **`new WaitForSeconds` es asignación de objeto, no "boxing"**: el fix es reusar instancias estáticas, no "evitar boxing".
- **Si LINQ asigna depende de la operación, tipo e implementación específicos**: "LINQ = asignación" no es claim general; confirma con stacks de llamadas de asignación en el statement exacto.
- **La medición misma debería ser zero-overhead**: instrumentación custom envuelta en `[Conditional("...")]` o `#if` para que los builds release no la compilen — el paradigma general de "instrumentación que no lastima la performance"; un switch solo-runtime no cuenta.

## 2. Mecánica del GC y picos de pausa

### Mecánica: por qué el GC de Unity se ve así

La capa managed de Unity usa el colector **Boehm-BDW (mark-sweep, no compactante, no generacional)** embebido en Mono/IL2CPP. Cuatro detalles mecánicos explican toda decisión de optimización downstream:

1. **Disparadores y costo**: se dispara automáticamente cuando la asignación de heap corre corta, más invocación forzada desde código. Dos problemas = picos de pausa stop-the-world + **fragmentación** de ser no-generacional y no compactante. La fragmentación tiene efectos gemelos: la residencia crece cuota a cuota, y el GC corre más a menudo conforme pasa.
2. **Tiers del asignador**: la unidad de asignación más chica es GRANULE=16B; objetos chicos topan en 128×16=2048B; ≥2048B son objetos grandes asignados en múltiplos enteros de 4KB. Las free lists se organizan en bloques de 4KB, parteando bloques más grandes en fallo de lookup (mitad usada, mitad de vuelta al pool).
3. **La cadena de fallo de asignación**: no se encuentra bloque contiguo → corre GC primero → aún corta → crece el heap. Unity **raramente libera páginas tras crecer** y el intervalo es impredecible — no esperes que la memoria de sistema baja justo tras el GC.
4. **No generacional → cada scan cubre todos los objetos managed**: más referencias en el heap, más caro cada GC; la escala del objeto residente es en sí un factor de costo de GC — **controlar la residencia controla el costo de GC**.

### Clasifica síntomas primero

- **Tasa de asignación alta**: solo sube la frecuencia de GC; **no es fuga de residencia**.
- **Picos de pausa de GC**: confirma puntos de disparo, contexto de asignación y settings de Incremental GC.
- **Residencia managed subiendo**: comparación multi-snapshot de conteos de objetos, tamaños y raíces de referencia (§3).

**Posicionamiento preciso del Incremental GC**: reparte el trabajo entre frames para suavizar picos de pausa únicos — **no hace el GC más rápido en total ni repara la fragmentación** (on por default desde ~Unity 2019.1). Es un suavizador de pausas, no una cura de fragmentación, y desde luego no la "optimización de GC" misma.

### Frecuencia y magnitud — referencias empíricas

- Intervalo de disparo de GC ≥1000 frames/llamada (regla de dedo medida en dispositivo): por debajo eso significa asignando demasiado a menudo. Dos "intuiciones oficiales" fallan ambas en medición — el `GC.Collect` manual frecuente no reduce el stutter, lo crea; agrandar el heap para evitar GC es esquivar — la jugada correcta es bajar la asignación de heap.
- Más vale priorizar que "algún GC grande" son **asignaciones chicas ocurriendo cada frame** (acumulándose en disparadores de GC).
- Baseline de tasa de fragmentación: los casos medidos muestran la fragmentación de ratio residencia/Reserved llegando a ~la mitad (112MB/219MB ≈ 51%); cuanto más a menudo los objetos asignan y liberan, más cerca la ocupación real tiende al volumen de fragmentación. Tres contramedidas de fragmentación: ① quita asignaciones temporales de paths calientes (concatenación de strings / crecimiento de containers) ② pool de objetos frecuentemente creados/destruidos ③ pre-asigna capacidades de container predecibles.

### Reglas de tratamiento

1. **Toma múltiples snapshots en el mismo punto estable**, distinguiendo tres formas: **pico transitorio** (una sub surge de one-off durante la carga que baja), **marca de agua alta de caché** (sube a una meseta y se queda — residencia legítima), **fuga monótona** (sigue escalando sin bajar). Solo la tercera es conclusión de fuga, y necesita el drill-down de "por qué no se destruyó" adjunto.
2. Bajar la asignación prioriza paths calientes probados; el pooling debe topar capacidad y manejar referencias cross-escena.
3. No hagas el `GC.Collect` / `UnloadUnusedAssets` forzado en runtime el fix por default: pueden crear frames largos y no salvan objetos aún referenciados. La forma legítima es un **job flow de safe-window** — durante ventanas de carga/retorno-a-town/pausa-de-combate, desactiva GC activamente o cambia a incremental, restaurando después; parar GC durante el combate requiere entonces una colección completa al salir de escena (el ritmo "stop–resume–full-collect").
4. **Backend y Reserved**: si el Reserved baja vuelve al nivel depende de la combinación de backend — Mono 2.x/.NET 3.5 solo crecen; .NET 4.x puede achicarse (no a menudo); IL2CPP puede achicarse. Y Unity bajando el Reserved no significa que la memoria de sistema (PSS) se libere de inmediato. Para "heap de memoria alta", confirma el backend primero, recién entonces juzga si el Unused es reclamable.
5. **La verificación se lee en conjunto**: pausas de GC, tasa de asignación, memoria de steady-state, picos de carga y memoria de sistema — recortar uno mientras sube significativamente otro necesita re-pesar.

### Una causa raíz fácilmente pasada por alto

Asignaciones oversize de startup/carga (byte[] de tabla de config grande, NavMeshes, etc.) inflan el heap de una vez; tras el GC tampoco se devuelve al sistema, y el Reserved sin usar puede llegar a escala GB (medido en dispositivo). La dirección de fix = comprimir las asignaciones pico de startup/carga. Las asignaciones del período de startup a menudo no tienen stack que inspeccionar en capturas normales — captura desde el inicio del proceso para trackear la fuente.

## 3. Patrones de fuga del heap Mono

### Cinco clases de raíces de referencia

Residencia subiendo = algún path raíz mantiene un objeto no-colectable. Camina las cinco clases de alta frecuencia a lo largo de las raíces de referencia:

1. **Eventos**: suscritos pero nunca desuscritos — el evento sostiene el delegate, el delegate captura al suscrito.
2. **Collections estáticas**: Lists/Dictionaries estáticos que solo crecen.
3. **Closures**: delegates/lambdas capturando objetos grandes, sostenidos por dueños long-lived.
4. **Cachés**: diccionarios de caché de solo-escritura sin eviction (chequea la "marca de agua alta de caché" para residencia legítima).
5. **Handles no liberados / assets no descargados**: referencias Lua, handles nativos, recursos Material/RenderTexture pairados creados pero nunca liberados.

Localización: comparación multi-snapshot + backtrace de raíces de referencia. Para cada objeto sospechoso responde "**por qué no se destruyó**" — si no puedes responder, la localización no terminó.

### Fake-null: objetos destruidos disfrazándose de null

UnityEngine.Object es un "objeto wrapper C# + entidad nativa C++" de dos partes con `==`/`Equals` overrideados — **un objeto destruido compara true contra null**. Así cuando la entidad C++ es destruida pero el wrapper C# aún lo sostiene un contenedor estático, los chequeos de vivencia `obj == null` fallan todos por maljuicio.

**El test**:

```csharp
// obj == null mientras el objeto wrapper aún existe → C++ destruido, residuo C# (fake-null)
if (obj == null && (obj as System.Object) != null) { /* leak */ }
```

Camina los índices de objetos del bridging layer (objectsBackMap / ObjectTranslator / ObjectCache etc.) colectando objetos que matcheen esa condición — esa es la lista de residuos.

### Método de backtrace de cadena de referencia

Desde el **Lua Registry o _G**, traversa recursivamente tables/funciones/userdata para encontrar todos los "userdatas fake-null" (objetos C# destruidos que fueron hijackeados), recién camina las relaciones de sostenimiento **en reversa, listando cadenas de referencia** hasta _G/Registry, aterrizando en objetos Lua/código concreto. Igualmente del lado C#, backtrace desde contenedores estáticos y cadenas de multicast delegate de eventos hasta los suscritos.

### Diff de numeración de asignación

Resuelve el dolor de "referencias bidireccionales, el GC no colecta, dejando solo conjetura":

1. Cuando un objeto entra a un pool, emite un **número de asignación auto-incremental**, registrando ambos stacks — `StackTraceUtility.ExtractStackTrace()` del lado C# + `debug.traceback()` del lado Lua.
2. Marca dos momentos (p. ej. A en 100, B en 150).
3. GC forzado, recién camina el pool sobreviviente — los objetos en [100,150] son nuevos en esa ventana; analiza sus cadenas de referencia — el sitio de introducción es directamente visible.

### Puntos ciegos en la lógica de limpieza

- **Componentes deactivados no disparan OnDestroy**; más insidiosamente, un **GameObject destruido sin activarse nunca no llama a OnDestroy** (Awake sí debe haber disparado). Todo desbinding/limpieza basado en OnDestroy falla aquí. Remedios: un script de gestión de nodo raíz limpiando activamente los hijos al Destroy, un padre activando SetActive una vez, un scan del editor de estados de activación de Prefabs.
- **Las cazas de fugas necesitan tests largos** — las fugas acumulan arena por arena; ventanas cortas no muestran nada.

## 4. Overhead del bridging Lua–C#

### La verdad sobre una línea de código

`go.transform.position = pos` bajo bindings Lua camina: múltiples property gets → stack push → conversión de tipo C#↔Lua → lookup de objeto en diccionario → lookup de miembro → retorno de userdata temporal. En el caso extremo se comprime a `lua_isnumber + lua_tonumber` ×4 — lo que explica por qué **los conteos de cruce valen optimizarse más que el volumen de lógica del lado Lua**.

### Indexación de objetos y la trampa del objeto temporal

El lado C no puede operar sobre objetos C# directamente, así que las soluciones mainstream (xLua/ToLua/SLua) representan objetos con IDs enteros, con diccionarios del lado C# (ObjectTranslator / ObjectCache / objectsBackMap) manteniendo el mapeo ID↔objeto:

- Cada llamada de parámetro/miembro portando un objeto necesita un lookup de diccionario.
- Los **objetos retornados temporalmente** (p. ej. `.transform`) sin referencia continua del lado Lua se GCean de inmediato, su índice de diccionario borrado; volver a tomarlos corre la suite entera de preparación — la trampa gigante de asignación repetida + GC. Los paths de alta frecuencia deberían cachejar referencias de objetos para que los objetos temporales cross-boundary no sigan viviendo y muriendo.

### Tiers de marshal de parámetros (referencias empíricas)

| Tier | Tipos de parámetro | Razón |
|---|---|---|
| Evitar severamente | Unity value types clase Vector3/Quaternion, arrays | conversión/marshal estructural por cruce |
| Moderadamente malo | bool/string/varios objetos | non-Blittable, el marshal necesita conversión; los strings además copias de heap managed + traducción utf8/16 |
| Recomendado | int / float / double | pasados directo en el stack |

- **Conteo de parámetros ≤4**: una función con una docena de parámetros llamada cientos de veces por frame muestra pérdida a escala 10ms (baseline PC medido; re-valida en dispositivo).
- **Parámetros out reemplazando retornos complejos**: `Vector3 GetPos(obj)` se vuelve `void GetPos(obj, out x, out y, out z)` — el código de export cae de "tomar campo + convertir cada uno a float" a "chequear número + tomar número".
- **Trampa de caché de retorno de value type**: en algunas implementaciones de binding, los índices de objetos retornados se cachean, pero **los value types acuñan un índice nuevo por cada retorno**; los value types custom (no builtin-special-cased como Vector/Color) cachean una Table extra del lado Lua por cruce — `obj.transform.position = LuaVector3.New(...)` creando y colectando una Table cada frame es una causa común de asignaciones chicas por frame.
- **El modo reflection matchea solo por Field**: el modo reflection de frameworks clase xLua no reconoce Properties en structs custom pasados como parámetros (Vector3 funciona porque XYZ son Fields); los frameworks con ambos modos, reflection y code-generation, deben diseñar estructuras cross-boundary por Field.

### Referencias bidireccionales de delegate/closure

Una función Lua asignada a un evento/delegate C# forma una referencia bidireccional (detalles en §5); un delegate C# nulled con un LuaFunction sin Dispose aún deja residuo. Gobernanza: el registro/desregistro pairado debe sostener la misma instancia; el lado C# registra "cuáles objetos referencian el delegate" y limpia periódicamente.

### Static export + IDs auto-administrados

Las funciones estáticas saltan los lookups de objeto/metatable; yendo más lejos, pasa un ID int en vez de un Object, con arrays del lado C# (mejor que diccionarios) registrando ID↔Object y auto-administrando el lifetime — **resolviendo performance y fuga en una jugada**.

### Principios de medición y selección

- Mide por separado: tiempo propio de Lua, conteos de cruce C#↔Lua, marshal de parámetros, delegates/closures, GC — cinco fuentes, no apiladas en una atribución.
- Estadísticas de llamadas del lado Lua: `debug.sethook` o modifica el code generator para insertar contadores en cada función Wrap (compilación condicional, cero overhead en release); la dirección C#→Lua se engancha en LuaFunction.Call.
- **La varianza de runtime es enorme — confía en datos tipo Release en el dispositivo objetivo**: disponibilidad de JIT, implementación de binding (reflection/code-gen) y límites de plataforma son todos distintos; los datos del Editor y los rankings de artículos históricos no transfieren directo.
- **Cambiar de runtime (xLua/ToLua/SLua/otro) es una decisión de arquitectura**, no decidida por cualquier artículo de performance histórico único — reduce los conteos de cruce en el orden de arriba primero, recién entonces habla de switches.

## 5. Las cinco fuentes de fuga del lado Lua y el criterio Destroyed

### Mecánica

Lua sostiene una referencia C# → el índice del diccionario del bridging layer la pinea → el objeto C# es Destroyed pero residuo del heap Mono permanece. El lado Lua reciclar un userdata no significa que el índice y objeto del lado C# se liberaron, y viceversa — **cada extremo corre su propio GC incremental a su propio ritmo**.

### Cinco fuentes

1. **Globales Lua (_G) sosteniendo objetos directo**: incluyendo variables que entraron a _G accidentalmente por un `local` perdido — tanto fuente de fuga como pérdida de performance (los lookups globales son lentos). Respaldo con tooling de static-check (clase Luacheck).
2. **Tables de gestión global sosteniendo objetos**: capas Ctrl/Model de MVC cacheando Views/objetos — pon las referencias en objetos que se nulean (el lado View), no en los managers globales.
3. **Funciones Lua asignadas a eventos/delegates C#**: referencias bidireccionales — sin desuscripción, ningún extremo colecta.
4. **Funciones anónimas Lua registradas con proxies C#**: la función registrada la sostiene el proxy C#; el LuaGC no puede colectarla solo — no registres funciones anónimas long-lived; deja que C# Dispose los proxies con un timer.
5. **Delegate C# nulled pero LuaFunction sin dispose**: nulear el campo del delegate solo rompe el lado C#→Lua; el LuaFunction sin dispose misma sigue pineada por el índice del bridging layer. Fix: un delegate manager registrando cuáles objetos C# referencian cada delegate + limpieza periódica.

### El patrón de limpieza IClear y sus puntos ciegos

Dale a las clases C# que registraron eventos una interfaz de limpieza unificada (patrón IClear), llamada desde OnDestroy para des-bindear. Dos trampas:

- **Componentes deactivados no disparan OnDestroy** — `GetComponentsInChildren<IClear>(true)` más un barrido manual, con una función wrapper de Destroy uniforme globalmente.
- **GameObjects destruidos sin activarse nunca no llaman a OnDestroy** — toda limpieza basada en OnDestroy tiene este punto ciego (ver §3).

### El criterio Destroyed

Cuenta objetos en el Cache del bridging layer que están "Destroyed pero aún indexados" (C++ destruido, residuo C# — identificados con el test fake-null de §3):

- **Objetivo teórico: tendencia a 0**.
- **Subsistencia sostenida = fuga**; combinado con comparación de referencias de objetos en dos puntos de muestreo, la localización se afila a la cadena de referencia exacta.
- Las cazas de fuga necesitan **tests largos** (in/out de escena, loop de stress de open/close de UI repetido).

### Brecha de ritmo de GC dual-extremo: descarta fake leaks primero

Orden de diagnóstico: **corre un GC de Lua primero, recién lee la curva Mono**.

- Mono sube y baja tras el GC de Lua → no es fuga C# — los reference counts de los dos extremos están desincronizados. Remedios: ① sube la frecuencia de GC de Lua (el lado Lua no percibe cuánto pesan los userdatas chicos del lado C#; subir la frecuencia bobamente es el método más simple y efectivo); ② barridos Tick periódicos detectando objetos destruidos, nuleándolos.
- Aún sin bajar tras el GC de Lua → recién ahí entra la caza de fuga real (§3 raíces de referencia + backtrace de cadena de referencia).

## 6. ffi y paths de alto performance

### La escalera de optimización y magnitudes (convención medida PC i7-4770 / JIT off, millones de llamadas Lua→C#; re-valida en dispositivo)

Una escalera del mismo task benchmarked contra `go.transform.position = pos` (cada paso independiente, apilable):

| Paso | Tiempo | Notas |
|---|---|---|
| Inicio: cadena de propiedades completa + pasando Vector3 | 903ms | baseline |
| Función de miembro tomando Vector3 | 539ms | un cruce de property access menos |
| Parámetros divididos en tres floats | 343ms | evita el marshalling de value type |
| Static export + ID + tres floats | 304ms | indexación de objeto auto-administrada, saltando lookups de objeto/metatable |
| **Llamadas ffi directas** | **200ms** | otro ~1/3 ahorrado sobre el paso anterior (medido en contexto JIT-on; las ganancias de ffi dependen del estado de JIT, abajo) |

Conclusiones de magnitud: el viaje del rework de export (903→304ms) ahorra ~2/3 en total; el ffi ahorra otro ~1/3. El costo del rework es diminuto y no necesita switch de runtime — **arregla primero la forma de la interfaz, recién considera ffi**.

### Por qué el ffi es rápido — y cuándo no

- **Principio**: el ffi provee declaraciones de prototipo C para que LuaJIT genere machine code interactuando con C directo, saltándose la suite de stack-push/diccionario/marshal del binding layer. El path ffi Lua↔C# = Lua llamando una tabla de IDs de function pointers C auto-registrada (el lado C# registra vía `Marshal.GetFunctionPointerForDelegate`, el lado Lua llama por ID).
- **Espada de doble filo**: el ffi es rápido solo con JIT on. En plataformas con JIT prohibido (iOS/PS4/Xbox — el OS prohíbe memoria ejecutable) el modo Interpreter en realidad ralentiza — **los switches de plataforma son obligatorios** (clase `if jit then jit.off(); jit.flush() end`).
- **El modo LuaJIT Interpreter** es en sí una elección sólida: cross-platform estable, comportamiento cercano al Lua nativo, medido 3–8× más rápido que Lua nativo en promedio. El modo JIT puede fallar a ser más lento (fallos consecutivos de asignación de memoria ejecutable, escasez de registros, bytecodes sin soporte) — ir a JIT debe verificar hit rates con la salida verbose de `jit.v`.
- El fallback C y el JIT no se apilan: más llamadas por path C, menos que JIT puede optimizar.

### Convenciones de parámetros

Las funciones de export llamadas con frecuencia toman **≤4 parámetros**; los value types de alta frecuencia (Vector3 etc.) prefieren la forma "floats divididos / ID + función estática", resolviendo el marshalling una vez del lado C.

## 7. Checklist de malentendidos comunes

1. **GetComponent = reflection** ✗ — lookup nativo del motor con caché; `FindObjectOfType` es el anti-patrón de scan de escena entera por frame.
2. **`new WaitForSeconds` = boxing** ✗ — es asignación de objeto YieldInstruction; el fix es reuso estático.
3. **LINQ siempre asigna** ✗ — depende de la operación, tipo e implementación; confirma con stacks de llamadas de asignación.
4. **Tasa de asignación alta = fuga** ✗ — la tasa alta solo sube la frecuencia de GC; las fugas necesitan evidencia de raíz de referencia.
5. **El Incremental GC hace el GC más rápido / cura la fragmentación** ✗ — solo reparte pausas entre frames; la fragmentación se trata quitando asignaciones temporales, pooling, pre-asignación.
6. **GC.Collect es el fix por default** ✗ — crea frames largos y no salva objetos referenciados; úsalo solo en job flows de safe-window.
7. **`obj == null` testea la vivencia del objeto Unity** ✗ — los objetos destruidos comparan true contra null; usa el test fake-null.
8. **La memoria de sistema debería bajar tras el GC** ✗ — el crecimiento de heap del lado Mono rara vez devuelve páginas; si el Reserved baja también depende del backend (Mono 2.x solo crece, IL2CPP puede achicarse), y el PSS del sistema atrasa más.
9. **El GC de Lua hecho significa C# limpio** ✗ — cada extremo colecta incrementalmente a su propio ritmo; corre un GC de Lua primero, recién lee la curva Mono, para descartar fake leaks.
10. **La limpieza de OnDestroy siempre corre** ✗ — los componentes deactivados y los GameObjects nunca-activados no la disparan; la limpieza activa del lado padre es el respaldo.
11. **Las funciones anónimas pairan para Add/Remove** ✗ — dos instancias distintas; el removal es no-op; cachea la misma instancia de delegate.
12. **Delegate nulled = LuaFunction liberado** ✗ —Dispéalo también y quita el índice del bridging layer.
13. **La concatenación de strings Lua es barata** ✗ — immutable; `..` produce strings intermedios nivel por nivel; usa table.concat con un buffer único.
14. **Cambiar el runtime de binding resuelve la performance** ✗ — una decisión de arquitectura; reduce los conteos de cruce, reshapea interfaces (parámetros divididos / static export / IDs auto-administrados), recién ffi, y recién entonces switching.
15. **El ffi siempre es más rápido** ✗ — rápido solo con JIT on; las plataformas sin JIT lo ralentizan; los switches son obligatorios.
16. **El paso de struct en modo reflection iguala el modo code-gen** ✗ — el reflection matchea solo por Field; las Properties no se reconocen.
17. **La "instrumentación que no lastima" viene gratis** ✗ — requiere compilación condicional `[Conditional]`/`#if`; cero overhead en release es la barra.
18. **Stress tests cortos revelan fugas** ✗ — las fugas acumulan arena por arena; los stress tests de loop largo + tendencias de conteo Destroyed son requeridos.

## 8. Prefetch y batching para traversal de GC (complemento)

> Fuente: lista de merge del corpus B1, añadido 2026-12.
> ⚠️ Nota de trampa de naming: el documento fuente es **UObject GC de UE5.7** (module-10 lo nota como no siendo GC de Unity); la mecánica transfiere a traversal de objetos a gran escala / colecta de referencias del lado Unity.

<!-- source: …/articles/GCoptimization.md L85–112；summaries/module-10.md L122, L128–130 转述 -->

### 8.1 FPrefetchingObjectIterator: read-ahead asíncrono con prefetch del OS

- **Enfoque**: mientras la fase de mark del GC traversa el grafo de objetos, usa interfaces de Prefetch del OS en los `++` de iteración para emitir read-ahead asíncrono — prefetcheando el Outer/ClassPrivate del objeto 6 y el Class del objeto 16 por delante del uso.
- **Magnitudes de latencia**: latencia de acceso a memoria ~60ns vs L1 ~1ns; la traversal del grafo de objetos es pointer chasing, y el prefetching trae la cache line del siguiente hop temprano a la caché, enmascarando la latencia de pointer chasing.
- **Notas de transferencia**: cualquier fase de "traversal ancha/profunda de un grafo de objetos grande" (colecta de referencias, marcado de alcanzabilidad, scans completos) puede adoptar el mismo software prefetching; escenarios del lado Unity = traversal de NativeContainer/entidades a gran escala, herramientas de scan completo del editor.

### 8.2 Batching de colecta de referencias + instruction cache

- **Enfoque**: procesa la colecta de referencias en bloques de **~500 objetos/batch**, nivelando la carga de trabajo y el footprint de caché por batch.
- **División de funciones**: UE4 partió una función GC única de 600+ líneas en funciones chicas de ≤90 líneas — por la instruction cache (I-Cache): las funciones chicas se quedan en la región caliente, reduciendo page faults/eviction de instrucciones.
- **Notas de transferencia**: parte el código de traversal caliente con funciones largas + loops grandes a lo largo de "batching + funciones chicas", validado con la métrica de miss de I-Cache del Profiler.
