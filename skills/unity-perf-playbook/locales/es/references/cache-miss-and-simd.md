# Playbook de la capa SIMD y de mecanismo de caché

> Playbook agnóstico de motor. Todos los números son valores referenciales empíricos; re-valida en los dispositivos objetivo antes de fiarte de ellos.
> Este archivo cubre solo mecanismos, reglas de decisión y patrones de optimización **que aterrizan en acciones concretas**; el contexto del set de instrucciones, los detalles de operación de herramientas y los índices del corpus están recortados — solo conclusiones y tablas de selección.

## 1. Patrones de optimización SIMD

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **Orden de traversal > estructura de datos**: traversar un array contiguo linealmente es más amable con la caché de CPU que las estructuras de árbol — a tamaños de datos chicos un scan lineal gana a las estructuras espaciales; disponer la data en orden de acceso sube los hit rates (nivel de mecanismo: jobs-dots.md §7.3).
- **Divergencia de ramas Warp / SIMT**: 32 threads en un warp ejecutan una instrucción en lockstep; ambas ramas if/else se toman (las lanes que no matchean quedan mascaradas) y `break` falla dentro de un warp — la divergencia de ramas significa costo doble. Dentro de kernels GPU: **pocas ramas, más aritmética**; las cachés GPU son chicas y ocultan latencia vía paralelismo masivo, con branch prediction más débil que la CPU.
- **Redondeo de numThreads**: los conteos de thread-groups de ComputeShader van idealmente en múltiplos de 32/64, evitando warps de cola medio cargados (las arquitecturas Mali son la excepción — distinta granularidad de dispatch).
- **Tiling y alineación float4**: tilde los parámetros por-objeto en canales float4 (modos URP), dispon los atributos de vértice alineados a float4 (ES3.0), para que los loads usen instrucciones anchas y puedan vectorizarse.
- **Fórmula de una línea de DOTS**: ganancias DOTS = cache friendliness + SIMD + multithreading + de-GC de structs + LLVM Burst, las cinco apiladas; falta un eslabón (especialmente data-organization-first) y las ganancias se descuentan — cross-check con jobs-dots.md §Common Misconceptions 2 "DOTS lo pone rápido".
- **La formulación branch-free es el prerequisito compartido de la amigaabilidad SIMD/GPU**: combinaciones puramente aritméticas del mismo input pueden auto-vectorizarse por el compilador (Burst/ISPC del lado CPU igualmente saturan el ancho de vector); la versión con ramas por-item mata la vectorización de entrada. Caso textbook: 4.3 EvaluateSH9.

## 2. Conclusiones de la capa de mecanismo de caché y TextureArray

> Capa de mecanismo AoS/SoA: jobs-dots.md §7; prefetch/batching para traversal de GC: scripts-gc.md §8; umbral Texture L1 Miss <15%: thresholds.md §10.

- **Texture L1 Cache Miss < 15% (techo recomendado)**; orden de investigación sobre presupuesto: modo de filtrado (desactiva anisotropic/trilinear) → Mipmaps → formato de compresión (ASTC).
- **Merge de archivos chicos en grandes** logra efectos de prefetching de IO; los file handles del motor están cacheados.
- **El acceso no-clustered en cargas tipo pathfinding es el cuello de botella principal de cache-miss**: el rework de split estilo SoA de NodeStruct 84B es efectivo.
- **Mecanismo de fallo de TextureArray y advertencias** (2.1):

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 版 L17/L29 互证）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **Posicionamiento de valor**: TextureArray existe para **blendear múltiples texturas distintas en un draw call, ahorrando state switches** — para batch-draw de materiales homogéneos es la herramienta correcta, no una asesina de caché en sí.
- **Mecanismo de fallo**: cuando píxeles adyacentes muestrean cruzando layers del Array, cada switch de layer re-trae un bloque de texels — medido: un esquema de ID-map de terrain (todas las texturas de suelo como TextureArray) llevó el **Texture L1 Cache Miss a 77%** (iPad Air 5; baja cuando no se usa).
- **Advertencia 1**: cuando los IDs de Array de píxeles adyacentes son **altamente consistentes**, los ahorros de state-switch del array no se cosechan mientras se paga el costo de caché completo — un layout de textura única o atlas encaja mejor.
- **Advertencia 2**: particiona el draw por material para reducir píxeles adyacentes cross-ID — mantén el muestreo dentro de una región de pantalla en el mismo layer.
- **Advertencia 3**: los esquemas de ID-map deberían preferir un **layout de textura única** (empaqueta múltiples texturas de suelo en una imagen/atlas grande), usando offsets de UV en vez de muestreo por switch de layer; cuando un Array realmente se necesita, combina Mipmaps y formatos de compresión para achicar el volumen de texels por layer (umbrales y cadena de investigación: thresholds.md §10).

## 3. Selección de herramientas de cache miss

> Metodología general: **primero confirma una cuota alta de Memory Bound → localiza a función/DrawCall → recién ahí arregla organización de datos y patrones de acceso**. Las herramientas solo responden "dónde se produce miss"; los fixes viven en las capas de mecanismo de §1 y §2.

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 Referencia rápida de selección

| Escenario | Primera opción | Alternativa |
|------|------|------|
| Atribución de miss de CPU en desktop/Editor x86 | VTune Memory Access | perf record |
| Consola lado AMD Zen | uProf IBS (Zen 2+ muestrea con precisión hasta el stream de instrucciones; `_LAT` da la latencia real de un miss único directo) | VTune (usable en modo degradado a eventos) |
| Triaje rápido en Linux | perf stat primero para el miss rate (**misses/references por encima de ~5–10% merece un deep dive**), luego record hasta funciones y líneas de assembly | likwid |
| Comparación A/B sin PMU (CI/VMs) | Atribución por línea de fuente con Cachegrind/Callgrind; **úsalo solo para deltas relativos antes/después de cambios de layout**, nunca mezclado con valores absolutos de dispositivo | — |
| Entrada de hotspot a nivel de función en Unity | Profiler de Unity módulo CPU (sin contadores de cache-miss propios; responde dónde; **por qué: engancha VTune/uProf**) | Deep Profiler |
| Métrica agregada de caché de texturas en móvil | UWA GPU Counter (Texture L1 Cache Miss %; umbral: thresholds.md §10) | AGI System Profile |
| Alarmas de regresión cross-platform | PerfDog (las tendencias del timeline fijan la ventana de degradación, luego captura granular en UWA/Streamline; **es una alarma, no un microscopio**) | — |
| Análisis profundo Mali/Adreno hasta DrawCall | Streamline (capturable en Android sin root; alinea contadores con pasadas CPU/GPU en el timeline) / AGI (contadores de comportamiento de caché) | Graphics Analyzer |

### 3.2 Ecosistema C# / .NET

> Las herramientas C# responden "cuál función managed es cara"; la atribución por contadores de hardware aún necesita VTune/uProf/perf. En escenarios Unity, la capa C# usa Profiler+EventPipe; las herramientas de hardware entran en la capa native/motor.

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**: análisis oficial .NET de CPU+memoria, alineando funciones calientes con patrones de GC/asignación — el primer eslabón de la cadena "cortar lista de funciones, luego entregar a herramientas de hardware". Sin contadores de miss L1/L2.
- **Familia EventPipe (dotnet-trace / dotnet-counters / dotnet-gcdump)**: captura cross-platform de bajo overhead, sin PMC de hardware — para señales indirectas de caché como "presión de GC/tasa de asignación anormales".
- **BenchmarkDotNet HardwareCountersDiagnoser**: contadores de hardware ETW embebidos en benchmarks, reportando misses L1/L2/L3 por benchmark — **el camino open-source más cercano a "cache miss atribuido a una función" del lado C#** (Windows + PMC ETW).
- **Librería TraceEvent**: la librería C# para captura y procesamiento de ETW/EventPipe (subyace a PerfView), adecuada para embeber en herramientas custom; úsala para recolectar contadores PMC directo sin BenchmarkDotNet.
- **dotMemory**: análisis de heap managed — tamaño del grafo de objetos, fragmentación, hotspots de asignación, o sea "upstream de la amigaabilidad de caché".
- **Conclusión**: el análisis de cache-miss del lado C# = PMC ETW (Windows) o perf/VTune enganchados (Linux) — no hay rueda open-source standalone. La capa C# de Unity en móvil no tiene ETW — usa Unity Profiler + Deep Profiler para cortar lista de funciones; los conteos de miss de hardware vienen del lado del dispositivo (UWA/Streamline).

## 4. Armónicos esféricos y vectorización de EvaluateSH9

> Referencia SH completa: conclusiones a nivel de mecanismo + tabla de funciones base + código + tabla de selección de abordajes adyacentes; contexto de vectorización SIMD: §1.

### 4.1 Intuición y definición matemática

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **Qué es**: una función L(θ,φ) sobre la esfera (cuánta luz viene de una dirección) como suma ponderada de funciones base ortogonales — los pesos son los coeficientes. La iluminación suave de baja frecuencia necesita solo las primeras bandas; miles de texels de cubemap se comprimen en 9–27 números. La versión esférica de una serie de Fourier; l = resolución de frecuencia.
- **La ortonormalidad es la propiedad más valiosa**: las funciones base tienen productos internos por pares de δ — el producto interno de dos funciones iguala el producto punto elemento a elemento de sus coeficientes, así que **proyección = integración de producto, convolución = multiplicación de coeficientes** (bajo kernels simétricos por rotación) — la matemática de iluminación nunca vuelve al muestreo de la esfera.
- **Tabla de funciones base**: L0 constante, 1 término; L1 lineal y/z/x, 3 términos (**orden de ejes de Unity [y,z,x]**, la convención Geomerics — difiere de Wikipedia; cuida el port de coeficientes); L2 cuadrática xy/yz/3z²−1/xz/x²−y², 5 términos. A través del orden L hay **(L+1)²** coeficientes; cada orden añade 2L+1. Gráficos usa SH real (coeficientes guardados directo como floats).
- **Trampa de naming**: en la literatura L1 se llama a veces primer orden y a veces segundo (contando bandas vs valores de l) — chequea la tabla antes de leer un paper.

### 4.2 Escenarios de aplicación

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH ambient / IBL**: proyecta un cubemap a coeficientes; EvaluateSH(normal) en runtime rinde la irradiancia diffuse directo — saltándose el muestreo entero del environment-map.
- **Light probes**: los Light Probes de Unity guardan 27 floats por probe (9 coeficientes × RGB); APV es el upgrade de la misma familia (SH + SkyVisibility, soportando oclusión de skylight dinámica pero no luces dinámicas).
- **Transferencia de radiosity precomputada PRT**: el operador de transferencia "luz entrante → saliente" (sombras, interreflexión) también se proyecta a SH; el runtime = **producto punto** de los vectores de coeficientes de transferencia e iluminación — luz dinámica + sombras suaves + interreflexión de baja frecuencia en real time.
- **Extensiones de alta frecuencia**: reflection probes bucketeadas por roughness; colores view-dependent de 3DGS guardados como coeficientes SH por splat.
- **Cuello de botella del triple-producto**: multiplicar dos funciones SH (visibilidad × radiance) no tiene fórmula barata; a frecuencias media-altas el triple producto se vuelve el costo principal.
- **Truco de pre-división por PI**: la convolución coseno en el dominio SH es multiplicación constante por banda; APV pre-divide los coeficientes por PI, ahorrando ALU en runtime.

### 4.3 EvaluateSH9: de la versión con ramas a la versión vectorizada

<!-- source: …/articles/PRTGI1.md L80–130（参考 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

La versión vieja camina una cadena de ifs por función base, corriendo lógica condicional completa en cada llamada dentro del loop:

```hlsl
// Versión vieja - lógica de ramas pesada
float SH(in int l, in int m, in float3 s) {
    if (l == 0) return kSHBasis0;
    if (l == 1 && m == -1) return kSHBasis1 * y;
    // ... 9 items, un if cada uno
}
for (int shIndex = 0; shIndex < 9; shIndex++)
    contribution = SHProject(shIndex, dir) * totalRadiance * ...;
```

La versión vectorizada — computa los 9 valores base de una vez, multiplicación unrolled por constantes de normalización, acceso de array contiguo en el sitio de uso:

```hlsl
void EvaluateSH9(in float3 dir, out float sh[9]) {
    float x = dir.x, y = dir.y, z = dir.z;
    sh[0] = 1.0;                    // L0 constante
    sh[1] = y;  sh[2] = z;  sh[3] = x;          // L1 (orden de ejes Unity)
    sh[4] = x * y;                              // L2
    sh[5] = y * z;
    sh[6] = 3.0 * z * z - 1.0;                  // Y_2^0, = 2z²-x²-y² (½ plegado en constantes)
    sh[7] = x * z;
    sh[8] = x * x - y * y;
    [unroll] for (int i = 0; i < 9; ++i)        // multiplica constantes de normalización
        sh[i] *= kSHBasisCoef[i];
}
// Sitio de uso: una evaluación, acceso de array contiguo
float shCoeffs[9];
EvaluateSH9(dir, shCoeffs);
[unroll] for (int i = 0; i < 9; ++i)
    contribution += shCoeffs[i] * totalRadiance * ...;
```

- **Flujo de cómputo**: valores base (polinomios de dir) → multiplicación unrolled por kSHBasisCoef para normalización → multiply-accumulate elemento a elemento contra coeficientes de radiance/transferencia; toda la ruta es multiplicación, sustracción y acceso de array — **sin ramas**.
- **El rewrite equivalente de `3z²−1`**: Y₂⁰ = (3z²−1)/2 con el ½ omitido (plegado en constantes), y usando z² con x²+y²=1−z²−x² para ahorrar un cuadrado.
- **Por qué vectorizar (doble amigailidad SIMD/GPU)**: las 9 funciones base son combinaciones puramente aritméticas del mismo dir — el compilador puede auto-vectorizar (packing float4 xyz+constante), y Burst/ISPC del lado CPU igualmente; la versión con ramas testeando l/m por item mata la vectorización. En GPU, las cadenas de if ocupan slots de instrucción y suben la presión de registros aunque sean warp-uniform (mecánica warp/SIMT: §1). Los valores base dependen solo de dir — computa una vez, guarda, y reusa; la etapa de producto punto degenera en un pipeline puro de FMA.

### 4.4 Pros, contras y límites de aplicabilidad

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **Fortalezas**: almacenamiento diminuto (27 floats/probe vs miles de texels de cubemap); evaluación barata (un EvaluateSH9 + producto punto ≈ few dozen FMAs); la matemática de dominio de frecuencia (rotación, convolución, suma, interpolación) ocurre toda en espacio de coeficientes — la interpolación lineal de coeficientes entre probes da transiciones suaves.
- **Solo apto para señales suaves de baja frecuencia**: ambient, GI diffuse, sombras suaves, interreflexión a gran escala van bien; **el detalle de alta frecuencia (bordes nítidos de sombra, specular highlights, patrones proyectados crisp) se difumina o ringing** (fenómeno de Gibbs).
- **El techo orden-vs-frecuencia**: los coeficientes crecen como (L+1)² y el costo del triple producto sube con ellos — el sweet spot práctico es L2 (9 coeficientes); L36 es para offline/casos especiales.
- **Trade-off de densidad PRT**: más data PRT → densidad de probe más baja que APV → Diffuse de alta frecuencia ignorado, encuadrando semi-exterior; las altas frecuencias de interior necesitan estructuras suplementarias estilo Surfel/Brick.
- **Mnemotecnia de decisión**: **escala de variación de la señal ≥ espaciado de probes → SH basta; frecuencias más altas bajo el espaciado de probes → rutas de textura/caché**.

| Necesidad | Elección | Razón |
|------|------|------|
| GI diffuse estático | Lightmap / APV | Probes más baratos; APV evita UV2 |
| Luz dinámica + interreflexión de baja frecuencia | PRT (transferencia SH) | Producto punto en real time, L2 basta |
| Cambios de dirección de luz dinámica | Re-proyección de SH ambient | Rotación/suma baratas en espacio de coeficientes |
| Sombras/speculars nítidos | Shadowmap / cubemap de reflection-probe | El techo de alta frecuencia de SH no alcanza |
| Apariencia view-dependent | SH por-splat (3DGS) / proyección BRDF | Representación standard de función direccional |

> Trade-off CacheMiss de guardar coeficientes SH como textura 3D (RGB111110Float): PRTGI1.txt L43.
