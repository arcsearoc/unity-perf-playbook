# Playbook de Optimización de Física

> Playbook agnóstico de motor. Todos los números son valores referenciales empíricos; re-valida en los dispositivos objetivo antes de fiarte de ellos.
> Este archivo cubre solo mecanismos, reglas de decisión y patrones de optimización; los pasos de investigación concretos siguen la toolchain del proyecto.

## 1. Factores de costo de física

### 1.1 Presupuesto y desglose

- CPU de Physics.Simulate: **referencia <3ms**, y lee siempre el rango corporal 5%–95% — una media normal ≠ sin problema; la cola larga se promedia.
- El costo de Physics.Processing tiene tres factores: ① **Conteo de contactos** (el más común; cada par de colliders chocando produce un par — un conteo alto se verifica por pares para plausibilidad); ② **Uso de la API de Rigidbody** (movimiento por velocity/center en muchos personajes es caro; prefiere Transform.position para presentación estática); ③ **llamadas por frame** (ver 1.2).
- Flujo de pre-chequeo: valor sobre presupuesto → separa tiempo de Simulate/Processing del **conteo de llamadas** → decide "genuinamente caro por llamada" (Contacts/API/forma) vs "conteo de llamadas inflado" (amplificación por catch-up) → recién ahí se habla de reemplazo a nivel de componente.

### 1.2 Amplificación por catch-up: el tiempo de física es síntoma, no causa

- Defaults: Fixed Timestep 0.02s (física + FixedUpdate corren cada 20ms) + Maximum Allowed Timestep 0.333s (no más llamadas de física una vez que un frame pasa 333ms) → hasta 17 llamadas por frame; un frame de 200ms dispara la física 10 veces.
- Corolario: **cuanto peor stottera el proyecto, más alto el costo de física** — toda la escena stottera primero, la física hace catch-up y amplifica. Comprueba primero los conteos de llamadas por frame; no saltes a sospechar del motor de física.
- Ajuste del timestep: proyectos sin necesidad de física pueden ir a 0.05–0.1; proyectos con física ligera prueban 0.033–0.05 y verifican el comportamiento en dispositivo.
- **Aviso de efecto dominó**: cambiar Fixed Timestep también cambia la **frecuencia de FixedUpdate** — audita las dependencias de FixedUpdate del proyecto antes de cambiarlo.

### 1.3 Líneas de referencia de cantidad (empíricas, verificar en dispositivo)

| Ítem | Referencia |
|---|---|
| Media de CPU de Physics.Simulate | <3ms (lee el rango corporal) |
| Conteo de Rigidbody (móvil) | <50 |
| Conteo de colliders estáticos | <100 cada uno, mejor menos |
| Conteo de colliders dinámicos | <100 cada uno, mejor menos (estático = sin Rigidbody, dinámico = con) |
| 100 rigidbodies chocando entre sí a fondo, low-end | <10 frames; por encima es señal de sobre-presupuesto |

### 1.4 Selección de componente y forma

- Orden de selección: **CharacterController > Rigidbody**; Box/Sphere/Capsule > MeshCollider (marca Convex cuando sea inevitable); "terrain irregular + presentación de gravedad" puede llevarse con NavMesh, saltándose el cómputo de física.
- Orden de eficiencia de forma en queries: **Sphere > Capsule > Box >> Convex (GJK) >>>> TriangleMesh (BVH + por triángulo)**; usa colliders simples dedicados para queries — no queries con formas de colisión complejas.
- **Interruptor de simulación**: la física se auto-activa por defecto; con cero necesidad de física, desactiva autoSimulation (pero **falla al desactivar cuando la escena contiene Triggers o cloth**), o pon Simulation Mode en Script (raycasts y colisiones de partículas siguen funcionando). **Un Collider estático cobra tiempo mientras esté en la escena** — una escena de boxes puramente estáticos + raycast puede desactivarla del todo.
- **Colliders fantasma de UI**: los frameworks de UI suelen auto-adjuntar BoxColliders (incluso Rigids) a cada elemento para detección de click; UIs en pantalla colisionando entre sí hace que la página de física se dispare al abrir un panel — apaga la auto-colisión de la capa UI en la matriz de colisión de Layers.
- **Culling por distancia**: objetos que están Active + con Rigidbody/CC + no Sleeping **simulan a cualquier distancia**; los mundos abiertos deben controlar el enable de Rigidbody por distancia a mano.

### 1.5 Queries, callbacks y NonAlloc

- Costo de raycast ∝ conteo de triángulos de la escena: estrecha con maxDistance + LayerMask; un objeto AABB enorme (terrain/edificio grande) compartiendo la misma estructura de query con objetos pequeños ralentiza cada ray.
- **Semántica de capacidad NonAlloc**: la capacidad del buffer de Raycast/OverlapNonAlloc es el tope — **trunca en silencio al llenarse, sin error**; el valor de retorno es solo el conteo real de hits. Buffer muy pequeño pierde hits, muy grande desperdicia memoria; pre-alocala a nivel de módulo, no `new` por frame.
- **ContactOffset**: dos colliders cuentan como tocándose cuando su distancia baja de la suma de sus Offsets (default 0.01); "BoxCast claramente no tocó pero reporta contacto" no es error de punto flotante — reduce el valor para estrechar el borde.
- **La factura de callbacks**: instanciación y asignaciones GC dentro de callbacks OnTrigger/OnCollision cuentan todas hacia el módulo de física — "los datos de física parecen bien pero el costo es alto": comprueba el código de callbacks primero; los callbacks managed 2D tienen asignaciones de wrapper del lado del sistema inevitables — pasa los contactos de alta frecuencia a estilo pull con GetContacts.

## 2. Cloth / Destrucción / Vehículos

### 2.1 Cloth y spring bones

- Dos rutas: **spring cloth de cadena de huesos** (los huesos actúan como bisagras de física; muchos menos huesos que vértices — la bestia de carga móvil) vs **cloth de vértices** (componente Cloth, modelo masa-resorte + constraints, más fino pero más pesado). Carga de ligero a pesado: spring bones < bone cloth < springs de mesh sin huesos < cloth de vértices de mesh.
- Escala de costo (referencia de dispositivo): el cloth de vértices al mismo efecto cuesta ~**4×** la cadena de huesos (relación a escala móvil); en PC las dos son comparables. Las rutas de plugin/framework no son almuerzo gratis.
- Límites de la cadena de huesos: el componente debe ir sobre el **nodo padre del Animator** para surtir efecto; no combina con Optimize Game Object (la capa C# necesita referencias de huesos); solo 1–2 cadenas muestran flexión evidente — la calidad depende del conteo de cadenas.
- **La trampa más grande: Deactivate no lo para** — desactivar el componente de cloth o el GameObject no detiene el solve de física (continuidad física); el personaje debe **salir de la escena** para pararlo. El cloth presentacional también anula la desactivación manual de autoSimulation. El cloth es el "fenómeno no cerrable" canónico de la física.
- Trampa de authoring: no dividir regiones de cloth y simular el mesh entero — memoria y rendimiento altos a la vez.
- Modo de aceleración (enfoque Jobs): un scheduler unificado mueve el cómputo de física a Worker threads; despacha Jobs antes; marca vértices/huesos no físicos como estáticos para cullarlos; cambia un frame de retraso + predicción por interpolación por tiempo (costo: precisión de colisión algo menor); aumenta la distancia de merge de vértices para reducir partículas; desactiva actualización de normales/tangentes cuando el render no las necesita.
- Base matemática de springs: exponencial explícita / **amortiguador implícito parametrizado por halflife** (estable a cualquier dt); de los tres estados de amortiguación, el **amortiguamiento crítico** (el más rápido, sin oscilación) es el más usado en juegos con los menos parámetros; cuando varios springs comparten parámetros, pre-computa los términos de decaimiento exp y batchéalos.
- Anti-clipping y bordes: penetración de superficie, colliders manuales, huesos combinados/divididos por modo de conexión, límites de desplazamiento/rotación máxima. Pero la animación de gran amplitud (géneros rhythm/dance) necesita backstops del **lado del diseño** al final — planea extensiones por región corporal, cambia múltiples outfits por tamaño; los springs solo cubren la capa de movimiento general.

### 2.2 Destrucción y deformación

- **Primer principio: pre-genera fragmentos, no computes en runtime.** La generación de fragmentos en runtime produce un pico visible en el frame del disparador e infla también el tiempo de descarga de assets; la versión de fragmentos pre-colocados es claramente mejor en frame rate.
- Mecanismo de fracture: **los vértices del Collider son los puntos de fractura** — optimiza primero los vértices del Collider (quita los innecesarios), ahorrando cómputo y cordura; los pasos de fractura secundaria **≤2** (usualmente 1 basta); más Extra Points = fragmentos más pequeños y más cómputo.
- Factura de assets: el renderizado transparente de fragmentos cuesta ~0.5ms más que sin fragmentos (referencia de escala); fragmentos generados por script no se pueden guardar como assets — resuelve el costo del pipeline de "pre-generación" tú mismo (pre-coloca en la escena o reconstruye durante la carga).
- Frameworks de deformación de mesh: deformación CPU-side con Jobs+Burst (estilo Blend/Twist/Bulge) es rápida, pero **cada instancia de deformación = una copia de mesh** — N en pantalla = N copias de memoria, debe contabilizarse; máximo de selección — **para velocidad usa Shaders (vertex/fragment); un framework de deformación CPU solo por modularidad y facilidad de uso**. El techo del lado CPU siempre es el enfoque GPU.

### 2.3 Vehículos y "personaje parado sobre una plataforma móvil"

- Patrón asentado: CharacterController + **todo el desplazamiento en FixedUpdate** (si no, jitter); no hace falta parentar al vehículo — registra el desplazamiento relativo por frame del vehículo y sumándolo al personaje; altura del suelo vía un raycast vertical sobre la superficie superior del vehículo, no gravedad simulada.
- Tres anti-reglas para FixedUpdate: el Input va en Update (los eventos de input en FixedUpdate se repiten o se saltan); durante el stutter el catch-up lo corre varias veces por frame, empeorando caídas y calor; FixedUpdate no puede fijar el frame rate dinámicamente — tareas de baja frecuencia usan coroutines/timers, no FixedUpdate.

### 2.4 Física × netcode: dónde corre la física en juegos fuertemente sincronizados

La física en proyectos online/servidor-authoritative es una pregunta de arquitectura; aquí solo conclusiones a nivel de decisión:

- **Selección del modelo de sync**: mapas de 100+ jugadores (battle-royale style) no eligen lockstep — el feel de shooter necesita feedback instantáneo, los broadcasts completos crían aimbots/wallhacks y la distribución de input es data-heavy; **el state sync es más realista** (lógica en el servidor, clientes dibujan desde el estado). Lockstep solo se vuelve viable a escala MOBA de ~10 jugadores.
- **Servidores corriendo PhysX completo son demasiado caros → espectro de cinco opciones** (costo bajo a alto): ① matemática 3D simplificada solo para chequeos críticos de hit; ② **física 2D reemplazando 3D** (suelta el eje de altura, colisión plana únicamente — alto valor); ③ client-authoritative + validación de datos del servidor; ④ client-authoritative + anti-cheat estricto (los chequeos de cheat pueden re-ejecutarse offline, haciendo viable la física 3D porque no es real-time); ⑤ no lo hagas todavía.
- **Contadores principales de latencia**: lag compensation + predicción de input del cliente (standard en arquitecturas de state sync); un compromiso de feel — los clientes muestran predicción primero mientras los números authoritative siguen viniendo del servidor.
- **Precisión de float × lockstep**: 2–4 decimales para sync de posición bastan; ×1000 y redondea antes de computar fija el desync cross-endpoint (cuida los límites de overflow); el punto fijo es más seguro — el error de float acumula hasta niveles inaceptables. Evaluación de equipo pequeño: por debajo de escala top-tier, la precisión a menudo no es el cuello de botella del sistema — **la separación lógica/presentación es el mayor costo**.
- **Ganchos de interpretación de rendimiento**: mide el costo de lógica por match del servidor en "ms por match", no en frame rate del proceso (20ms/match es una línea de presión común); reduce la carga del servidor con validación por voto (el cliente involucrado envía el resultado + varios clientes recomputan y votan).

## 3. Checklist de trampas comunes

1. El costo de física alto es en realidad amplificación por catch-up — cuanto peor stottera, peor la física; comprueba los conteos de llamadas por frame primero.
2. UI auto-adjuntando BoxColliders/Rigids — la página de física se dispara al abrir un panel.
3. autoSimulation falla al desactivar cuando la escena contiene cloth o Triggers.
4. Deactivate no para la física de cloth/destrucción — saca el objeto de la escena.
5. El buffer de RaycastNonAlloc trunca en silencio al llenarse — hits perdidos, sin error.
6. Las sumas de ContactOffset causan "contacto sin cómputo pero reportado".
7. Colliders enormes compartiendo el query de layer con objetos pequeños ralentizan cada ray; rays sin maxDistance/LayerMask.
8. Physics.CheckCapsule multihilo de alta frecuencia crasheando PhysX (observado en PhysX 5.3.x; verifica contra la versión objetivo del motor) — dos CheckSpheres lo rodean.
9. Instanciación y asignaciones GC escritas dentro de callbacks de colisión/trigger cuentan todas como costo de física.
10. Las asignaciones de wrapper del lado del sistema en callbacks managed de colisión 2D son inevitables — pasa los contactos de alta frecuencia a GetContacts pull-style.
11. Usar Collider.bounds para culling por distancia — es un AABB en world-space que cambia con la rotación.
12. Rigidbodies Active lejanos simulan igual — falta culling por distancia.
13. Muchos personajes movidos vía Rigidbody.velocity — la presentación estática debería usar Transform.position.
14. Efectos de deformación/destrucción: N instancias = N copias de memoria de mesh.
