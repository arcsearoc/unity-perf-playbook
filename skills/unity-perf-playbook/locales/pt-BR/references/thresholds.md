# Quick-Reference de Thresholds de Performance do Unity (Valores Empíricos Gerais)

> **Regra de uso**: cada entrada é um **valor de referência empírico, não um fato do projeto** — antes de citar um, re-verifica contra o tier de dispositivo alvo, o tier de qualidade e a versão do Unity do projeto atual, e establisha o próprio baseline no hardware alvo seguindo o fluxo de baseline self-test de profiling.md. A coluna "Nature" classifica cada threshold: mobile measured / industry benchmark / report figure / engineering practice / decision rule.

## 1. Renderização, Lado CPU

Para medidas de otimização vê rendering.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| DrawCall/Batch | ≤250 | Não declarado | Industry recommended threshold | Julga o tier junto com a figura do main-range de DC low-end |
| Main-range de DC (cena incluída) | [0, 150] | Device low-end | Mobile measured | Lê o main-range do relatório, não o peak |
| DC total (cena incluída) | [0, 200] só referência, não valor seguro | Não declarado | Measured reference | Correlaciona com o tipo de bottleneck, não absoluto |
| Peak de triângulos de cena | < 100k (pass rate só 35.6–55.2%) | Não declarado | Industry benchmark | Pass rate baixo = um "item frequentemente errado" |
| Fatia de tempo de Culling | Mantém dentro de 10%–20% | Não declarado | Engineering practice | Anormalmente alto → checa hierarquia/contagem de elementos |
| Overhead de listening do CullingGroup | 4000 instances ≈ 2ms | Device mid-range | Mobile measured | Extrapolação linear por contagem de instances precisa de medição |
| Contagem de triângulos de skinned mesh | < 1500 tris | Não declarado | Engineering practice | Linkado ao custo de skinning de animação |
| Contagem de SkinnedMesh classe MOBA | 90–110 como fronteira | Não declarado | Measured reference | Específico de gênero, só referência classe MOBA |
| Tempo de renderização de partículas | < 3ms; ≤10 DC por skill | Não declarado | Mobile measured | Threshold de contagem de sistemas de partículas vê §2 |
| Limite de vértices do static batching | 65535 (split acima) | Não declarado | Engine-version behavior (verify against target version) | Índices 32-bit são um caso à parte |
| Camadas de splat (terrain) | < 3 | Não declarado | Engineering practice | Não declarado |
| Limite de UBO do GPU Instancing | 16KB → 128 instances | Devices classe mid-range | Mobile measured | Tamanho de UBO varia por device |
| Custo de runtime de visibilidade dPVS | 2–3ms e instável | Não declarado | Measured reference | Não declarado |
| Tempo de render transparente/opaco | Transparente 1–6ms; opaco 2.7–4.4ms | Não declarado | Mobile measured | Transparente oscila muito, correlaciona com Overdraw |
| Fatia de tempo de ShadowMap/pós-processamento | Shadow ≈ 7% do render, post 13% | Não declarado | Report figure | Figuras por fatia |
| Peak de chunk único do Shader.Parse | 200ms+ | Não declarado | Mobile measured | Múltiplas fontes concordam com a magnitude |
| Chamada única do Shader.Parse | 22.5–56.5ms | Industry benchmark (2018) | Industry benchmark | Benchmark anual, re-verifica por versão atual |
| Chamadas de FixedUpdate.PhysicsFixedUpdate | 1–3 por frame preferido; 17 num frame = cap default de catch-up | Não declarado | Report figure | Quanto mais lagado o projeto, mais chamadas de física — tempo de física é resultado, não causa |

## 2. Renderização, Lado GPU

Para medidas de otimização vê rendering.md; regras de leitura de relatório vê §8 e profiling.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Overdraw (multiplicador de fill) | Multiplicador de fill médio >3 precisa de atenção (relaxa para 4 com skybox); frame único >5 sério | Não declarado | Mobile measured | Figura de relatório na próxima linha |
| Overdraw | ≤ 5 | Não declarado | Report figure | Mesma família, medida diferente da linha acima |
| Decisão de GPU Bound | GPU Clocks × framerate alvo ≥ frequência máx da GPU × 80% → julga GPU Bound | Não declarado | Decision rule | Pressão CPU alta mascara pressão de GPU; um wait marker ausente ≠ sem pressão |
| Budget de cycles de GPU | Frequência nominal × framerate alvo = teto teórico, depois ×80% para budget térmico (ex.: Mali-G76 720MHz@30fps = teto 24M cycles/frame, depois ×80% por calor; 902MHz@120fps ≈ 7.5M → ×80% ≈ 6M cycles/frame) | Devices mobile (não sustentam a frequência nominal) | Decision rule | Clocks não comparáveis cross-device/arquitetura; fixa um device test standard por tier |
| Leitura de Fragment Shaded | 35M–50M/frame ÷ 2.5M pixels (1080×2400) ≈ 14–20 telas → checa draws repetidos e passes fullscreen | Não declarado | Decision rule | Converte em contagens de tela na resolução real |
| Conversão de contagem de telas com upscaling on | Converte pela resolução de render (não a de saída); conta o pass de reconstrução + bandwidth do RT de histórico separadamente, não avalia por pixels de saída | Não declarado | Decision rule | Seleção e interações vê rendering.md §3.4 |
| Read Stall / Write Stall | Cada < 5% | Não declarado | Report figure | Read alto → pressão de bandwidth; Write alto → encolhe meshes/controla framebuffer |
| Peak de contagem de sistemas de partículas | ≤ 600 (low-end) / ≤ 1000 (mid/high-end) | Não declarado | Industry benchmark (figura de relatório concorda) | Contagem de partículas same-screen vê §4 linha de partículas |
| Sistemas de partículas Playing (frame peak) | ≤ 50 (mid/low-end, base Active) | Não declarado | Report figure | Lê junto com "partículas <3ms" |
| Ratio de primitivas visíveis | Cenas 3D idealmente ≥50% (cerca de metade das faces da maioria dos models é cullada por orientação); bem abaixo = meshes grandes de terrain/edifício não spliteados | Não declarado | Decision rule | Não declarado |
| Teto convencional de spec de RT | 1920×1080, ~2M pixels, 32-bit | Não declarado | Engineering practice | Clocks normais mas bandwidth alto → checa textures (payoff de Mipmap > compressão) e RTs |
| Reserva de headroom térmico | Reservar 35% de performance (um alvo de 30fps deve conseguir renderizar 40) | Devices mobile (gargalo de bandwidth varia por modelo de GPU, sem threshold universal) | Engineering practice | Converte alvos de framerate para cenários de thermal throttling |

## 3. UI / UGUI

Para medidas de otimização vê ui.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Latência de abertura de tela de UI (tap → interativo) | < 200ms (baseline de predição) | Não declarado | Engineering practice | Espera end-to-end incluindo instanciação + data binding + rebuild do primeiro frame; over budget → decompõe a cadeia de load por loading.md primeiro, depois checa tempo de rebuild (tempo CPU de UI, linhas seguintes) |
| DrawCall de UI (peak de UI mobile) | < 40 (red line) | Mobile, momento de switch de tela | Mobile measured | Medida de DC usa Total Batches; não compara contra o DrawCall do Profiler |
| Alvo de DC single-screen de UI | 20–30 (<3ms atingível indo 64→30) | Não declarado | Engineering practice | Além disso checa CanvasBatchIntermediateRenderer.RenderSubBatch |
| DrawCall de UI de combate | 40–50 melhor | Não declarado | Report figure | Tier relaxado para cenas de combate |
| Vértices por Canvas | < 1000 sem split; 2000+ splita | Não declarado | Mobile measured | Calibra com instances de skill panel/quest panel |
| Tempo CPU de UI | Faixa preferida 0–5ms (caso 0–8.9ms) | Não declarado | Mobile measured | PutGeometryJobFence + WaitingForJob altos em par = espera de rebuild sub-thread |
| Fatia de overhead de Culling de UI | 10%–20% | Não declarado | Engineering practice | Anormalmente alta → checa hierarquia/contagem de elementos |
| Heap memory de UI (UGUI) | ≤ 3MB | Não declarado | Mobile measured | Heap de 1.3MB em 29000 frames é um sample saudável |
| Heap memory de UI (NGUI) | Total ≤ 30MB, empurra para 20MB | Atribuição acumulada durante testes | Mobile measured | Mesh buffers de NGUI são inerentemente maiores, relaxa uma ordem de magnitude |
| Memória de texture de font | < 10MB (dois sets de font em +50MB cada é um contra-exemplo) | Não declarado | Mobile measured | Evita atlases de font dedicados para texto artístico/impacto |
| Vértices por elemento de texto | > 300 vértices quebra batching (caso DC 2→7) | Não declarado | Mobile measured | Cap de 300 vértices do dynamic batching; Outline/Shadow multiplicam vértices de texto |
| Custo-efetividade de mover sprites pequenos para dynamic atlas | Vale a ~20 DC de interleave; não abaixo de 10 DC | Não declarado | Engineering practice | Ex.: interleave de teamfight classe MOBA 10 players |
| Tiers de tamanho de atlas | Comuns persistentes 2048/4096; por feature ≤1024; upgradear para 2048 só em 3×1024 | Não declarado | Engineering practice | Parte das convenções de divisão de atlas; quadrado + potência de duas (hard requirement do PVRTC) |
| Contagem de Atlases same-screen | ≤ 2 | Não declarado | Report figure | Não declarado |
| Utilização de atlas | > 65% | Não declarado | Engineering practice | Fatia baixa de pixels efetivos = memória/bandwidth de amostragem desperdiçados; mergeia atlases pequenos ou aperta as convenções de atlas |
| Estimativa de GC Alloc de Text vazio | Contado a 50 caracteres | Não declarado | Report figure | Base de estimativa do relatório |
| Updates de texto de alta frequência HUD NGUI | 600 textos na tela, updates de frame de 1%–5% após throttling aceitável | Não declarado | Mobile measured | Throttlar updates por threshold de distância de movimento |

## 4. Memória e Loading de Assets

Para medidas de otimização vê memory.md / loading.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Reserved Total | 150MB (sub-alocações: textures 50 / meshes 20 / animation clips 15 / audio clips 15 / heap Mono 40 / outros 10, MB) | Jogos Unity mainstream (contando 512/768MB de Android low-end) | Industry benchmark (figuras 2016) | Exclui fonts complexas e Text Assets, conta separadamente por projeto |
| Limite PSS de canal | < 200MB | Canais Android | Industry benchmark | Requisitos de canal mudam ao longo dos anos |
| Budget de textures | 50MB (caso 87MB→50MB) | Não declarado | Engineering practice | Prefere estrito sobre solto durante o desenvolvimento |
| Benchmark de payoff de memória de font | Assets de font chinesa 50MB→<10MB (threshold de texture de font <10MB vê §3) | Não declarado | Mobile measured | Não declarado |
| Memória de tabelas de config | ≤ 20MB (residência de heap) | Não declarado | Engineering practice | Estratégia: escolha de serialização + object pool + deep capture em modo Mono |
| Streaming Budget | Default 512MB; mid/low-end real ~200MB; tiers: alto 512MB–1GB / médio 200–300MB / baixo 100–150MB | Por tier de device | Engineering practice | Mesmo valores da linha do tier de device |
| Memória de web-game WebGL | ≤ 256MB (cap de asset único ≤1MB) | WebGL | Mobile measured | Tier específico de WebGL |
| Memória de devices ES2.0 vs ES3.0 | ~200MB vs ~600MB (medido) | Não declarado | Mobile measured | Gap de tier de graphics API |
| Linha de crash iOS 4GB+ | 1.8GB (entitlement Increased Memory Limit levanta para 2.3GB) | iOS | Industry benchmark | os_proc_available_memory |
| Fatia de crash por device iOS | Macro: RAM 256MB→49–51%, 512MB→53–63%, 1GB→57–68%, 2GB→68–69%, 4GB→77%, 6GB→81%; exceções iPhone X=50%, XR=63%, série 11=54–55% | Models de device iOS | Industry benchmark (estatísticas históricas) | Dados históricos, retesta nos models novos |
| Threshold de crash Jetsam iOS | Geralmente <3GB e preciso ao disparar; stress-test com budget de 3–4GB durante o desenvolvimento | iOS | Mobile measured | Complementa a tabela de models acima |
| Páginas 16KB Android | Desde 2025-11-01 o Google Play exige suporte a página de 16KB para apps 64-bit em Android 15+ | Android 15+ | Platform policy | Engines antigos: adaptação menor do .so, sem upgrade necessário |
| Cap de granularidade de AB | ≤1MB (figura pré-5.3, relaxável após LZ4) | Não declarado | Engineering practice | Baseado na inflação WebStream de 4–5× |
| Arquivo único de mini-game | 2–5MB recomendado (cap teórico 100MB); 10 downloads simultâneos | WeChat mini-games | Platform limit | Overflow vai para fila |
| Overhead fixo de SerializedFile Android | 512KB/arquivo; 160 arquivos = 80MB | Android 5.3–5.5 | Mobile measured | Não declarado |
| Alvo de merge de AB | Média 100KB, ~10k arquivos (1GB / 20k arquivos merged é aceitável) | Não declarado | Engineering practice | Não declarado |
| Memória de header LZ4 | 2.5MB (um bundle com 7000+ materials) | Não declarado | Mobile measured | Não declarado |
| Piso de redundância de AB | 2% (do tamanho real, critério Diff Patch) | Não declarado | Engineering practice | Não declarado |
| Peak de contagem de assets | Contagem máxima do mesmo asset no mesmo frame >1 → suspeita de redundância; 2–3 na prática = redundância suspeita | Não declarado | Decision rule | Convergido de duas fontes |
| Fatia de bundles com redundância | 1/5 (em 411 inspeções) | Não declarado | Mobile measured (statistical baseline) | Não declarado |
| Chamada única de RUUA (UnloadUnusedAssets) | 300–2000ms; aceitação de otimização 200→50ms (Snapdragon 865) | Não declarado | Mobile measured | Intervalo de trigger manual classe MMO 5–10 minutos; chamadas regulares de alta frequência são uma culpada comum de tempo de loading |
| Inflação de descompressão WWW WebStream | 4–5× (1MB AB → WebStream 5–6MB, razão LZMA 20–25%); memória de WWW vs LoadFromFile no iOS difere 2× | Não declarado | Mobile measured | Mitigação = LoadFromCacheOrDownload/CreateFromFile |
| Gap de memória LZ4 vs LZMA | ~200MB (medido) | Não declarado | Mobile measured | Não declarado |
| Overhead extra de Mipmap | ×1.33 | Não declarado | Engine-version behavior (verify against target version) | Mipmaps em UI são desperdício puro; ordena por Mipmap para achar UI |
| Read&Write habilitado | Memória de texture ×2 | Não declarado | Engine-version behavior (verify against target version) | Não declarado |
| Decodificação ETC2(GLES2)/ASTC+NPOT | Degrada para RGBA32, memória ×4 | Não declarado | Engine-version behavior (verify against target version) | Custo de uma escolha errada de formato |
| Governança de Mesh de cena | Escala 200MB dispara as duas regras do Memory Pool (cap de pool + limpeza por timeout) | Não declarado | Engineering practice | Não declarado |
| Heap Mono desperdiçado | Idle = Reserved − Used; divergência de longo prazo das linhas azul/roxa = heap desperdiçado residente (caso 40MB) | Não declarado | Mobile measured | Evita grandes alocações one-shot inflando-o |
| Payoff do fix manual de redundância de texture de UI | 50–60MB → 20–30MB | Não declarado | Mobile measured | Referência de magnitude do payoff |
| Linha de segurança PSS | RAM≤4GB → PSS≤2GB; devices 4GB com PSS>2000MB carregam risco de crash; fatia de sessions com PSS≥2000MB >30% = alerta | Monitoramento live Android | Figura de monitoramento live | Figura de monitoramento de nível de produto |
| Red line de energia | Média de celular ~3000mW, peak <4500mW (caso máximo 12115mW); bandwidth de GPU 7–9GB/s significa calor significativo | Monitoramento live de celular | Figura de monitoramento live | Referência de atribuição de calor |
| Contagem de partículas same-screen | ≤ 400 (recomendação same-screen); spec de arte: ≤50 por emitter, ≤500 same-screen | Não declarado | Engineering practice | Um único prefab com 100–200 sistemas de partículas já é inadequado (Update ~escala de 5ms) |
| Planos de clipping de câmera | 0.1–2000 destrói a precisão de depth low-end | Não declarado | Engineering practice | Não declarado |

## 5. GC / Mono / Lua

Para medidas de otimização vê scripts-gc.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Peak do heap Mono total | < 40MB | Jogos mobile | Industry high-frequency threshold | O threshold de alta frequência da tabela toda; vê também a linha de sub-alocação de §4 |
| Cap recomendado do heap Mono (linha deep-test) | ≤ 80MB (acima → deep-test em modo Mono) | Não declarado | Report figure | Uma medida diferente da red line de 40MB |
| Linha de release do heap Mono (CI) | ≤ 300MB | Não declarado | CI release gate | Gate de lançamento, não a red line diária |
| Intervalo de trigger de GC | ≥ 1000 frames/chamada (abaixo = alocando demais) | Não declarado | Industry benchmark (2018 pass rate só 23.2%) | GC manual não recomendado; semântica da doc = devolve ao OS só após seis varreduras não acharem nada |
| Alocação única de heap | >2MB atenção / >8MB evitar (fatal); prioriza pequenas alocações por frame | Não declarado | Engineering practice | Grandes alocações inflam o peak sem voltar |
| Top10 alocações combinadas | < 50MB / 10k frames (média por 10k frames) | Não declarado | Industry recommended threshold | Não declarado |
| Taxa de fragmentação de GC | ~51% (casos 112/219, baseline da razão residente/Reserved) | Não declarado | Mobile measured | Um baseline, não uma red line |
| Conversão de taxa de alocação | 1KB/frame@60fps = 3.6MB garbage/minuto | Não declarado | Conversion basis | Não declarado |
| Alocação de coroutines | 10 coroutines@60fps = 9.6KB/s (tipo `new WaitForSeconds`) | Não declarado | Mobile measured | Não declarado |
| Alocação de closure lambda | 104B/chamada | Não declarado | Mobile measured | Magnitude medida em nível IL |
| Alocação de closure Find | 2.5KB/chamada | Não declarado | Mobile measured | Callback capturando variável de loop |
| Alocação de concatenação de string | 5KB/frame (caso com outras alocações acumulando >90MB/10k frames) | Não declarado | Mobile measured | Hotspot de alta frequência |
| Conversão de UsedHeapSize | ≈ 10× ManagedObjectSize | Não declarado | Report figure | Base estatística do ToLua |
| Parâmetros geracionais SGen | Nursery 4MB / threshold de objeto grande 8KB / >1MB pedido ao OS e devolvido após limpeza | Mono 3.2+ (SGen) | Engine-version behavior (verify against target version) | Contrasta com Boehm para explicar "o heap do Unity não devolve memória" |
| Caso de inflação ReservedUnUsedSize | Escala 2GB (Mono não devolvendo após uma grande alocação inflar o peak) | Não declarado | Mobile measured | Comum durante loading de config/navmesh de terrain |
| Ponto cego de fragmentação no relatório de memória | Relatórios excluem fragmentação; gap vs o heap real pode chegar a 400MB | Não declarado | Report figure | Julga thresholds com Profiler.GetTotalReservedMemoryLong |
| Rework do método de export e ffi | 903→304ms (~66% economizado pelo rework do export); chamadas ffi diretas caem para 200ms | PC (i7-4770) | PC measured (re-verifica no device) | Lua→C# milhões de chamadas; payoff do ffi depende do estado do JIT (vê scripts-gc.md §6); params ≤4 |
| Modo Interpreter do LuaJIT | 3–8× mais rápido que Lua vanilla; degradação 100× em falha do JIT | Não declarado | Mobile measured | Referência de seleção de hot-update |
| il2cpp.so vs libmono | 40MB vs 3MB | Android | Mobile measured | Gap de tamanho de backend |
| Overhead de compute do IL2CPP | Média 1.5–2× (medido 3×+, mesma magnitude) | Não declarado | Mobile measured | Trade-off de backend |
| Magnitude de speedup Burst/Job | Lookup 16× (2.89→0.045ms); Burst até 30% mais rápido que C++ | Não declarado | Mobile measured | Não declarado |
| Comparação de tamanho de tabela vazia | Lua Table 56B vs objeto Il2Cpp 72B | Não declarado | Mobile measured | Custo de objeto de runtime misto |
| Tabelas de config Lua | Três estruturas 95/65/24KB; <1/2 do tamanho após compressão; cap local MAXVARS=200 por scope | Não declarado | Mobile measured | Razões de parse de serialização 10:4:3 vs Parse |
| Tempo de lógica por battle no server | ≤20ms/battle (50ms→13 battles/8 cores, modelo de custo) | Server frame sync | Engineering practice | Não declarado |
| Determinismo de frame sync | Roda 10k vezes com inputs idênticos; ≥5 desyncs (0.05%) devem ser corrigidos | Frame sync | Engineering practice | Não declarado |
| Critério de leak Destroyed | Contagem de Destroyed tendendo a 0 enquanto sobe persistentemente = sinal de leak | Não declarado | Report figure | Localiza via o método de três snapshots complementares |
| Caps de parâmetros GOAP | Contagem de estados atômicos ≤64 (bitmask long); maxNodeSize do A* default 200 | Não declarado | Engineering practice | Não declarado |

## 6. Animação

Para medidas de otimização vê anim.md / physics.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Tempo CPU de animação (quatro métricas) | Peak de contagem de clips / Animator.Update / Animation.Update / update do SkinnedMeshRenderer — checa o main-range 5%–95%, todos <3ms | Não declarado | Mobile measured | Não um ponto médio único, guarda contra longas caudas escondidas nas médias; separa Legacy/Mecanim primeiro |
| Medida de memória de AnimationClip | BlobSize (= Size do Inspector) é a referência confiável no device; leitura do Editor = serializado + arquivo fonte dobrado, não confiável | Não declarado | Engine-version behavior (verify against target version) | Qualquer conclusão de memória deve ser retestada no device |
| Opção de compressão de AnimationClip | Optimal vs None: 92KB vs 409KB (medição de 10 ABs) | Não declarado | Mobile measured | Não declarado |
| Formato de compressão de AB de animação | LZ4 vs LZMA tamanho 10× (800K+ vs 60K) | Não declarado | Mobile measured | Não declarado |
| Payoff de compressão Precision/KR | Animação de 133s 31MB→KR 8MB→corte adicional de precisão 3MB (~90% de economia total) | Animação importada de FBX | Mobile measured | Clips self-built pulam; Humanoid ganha pouco (espaço Muscle já compacto) |
| Payoff extra de precisão f3 pós-processamento | Sobre o Optimal, descartando curvas de scale + precisão f3 economiza mais ~40% | Acima | Mobile measured | Implementado no OnPostprocessModel |

## 7. Física

Para medidas de otimização vê anim.md / physics.md.

| Métrica | Threshold de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Média de CPU do Physics.Simulate | < 3ms (checa também o main-range 5%–95%; caso 0.1–3.5ms já alto) | Jogo mobile de cartas turn-based, exemplo device low-end | Mobile measured | Uma média normal ≠ sem problema |
| Contagem de Rigidbody (mobile) | < 50 | Mobile | Mobile measured | Não declarado |
| Contagem de colliders estáticos | < 100 (menor melhor) | Não declarado | Mobile measured | Um Collider com um Rigidbody = dinâmico |
| Contagem de colliders dinâmicos | < 100 (menor melhor) | Não declarado | Mobile measured | Não declarado |
| Benchmark de colisão mútua de 100 rigidbodies | Low-end < 10 frames = sinal over-budget | Device low-end | Mobile measured | Confirma com o Profiler que a física é o bottleneck real primeiro |
| Parâmetro FixedTimestep | Default 0.02 / Maximum Allowed 0.333 (até 17 chamadas por frame); sem física nenhuma → 0.05 ou 0.1; física leve tenta 0.033/0.05 | Não declarado | Engine-version behavior (verify against target version) | Mudar o step afeta a frequência de FixedUpdate |
| Chamadas de convergência MaxTimestep | 333→100ms cortou chamadas de física 17→5 | Não declarado | Report figure | Amplificação de catch-up é o driver do "física fica mais lagada → mais lagada" |
| ContactOffset | Default do Unity 5.x 0.01; dois colliders dentro da soma dos Offsets contam como tocando | Não declarado | Engine-version behavior (verify against target version) | Valores menores estreitam a fronteira de contato |
| Subshatter Steps de destruição 2D | ≤ 2 (geralmente 1); sem shattering realtime em runtime (pré-gerado) | Não declarado | Mobile measured | Geração realtime causa hitches de SendMouseEvent + tempo de UnloadUnusedAssets |
| Cap same-screen de Deform | Depende do device: Mi 8 45 units estável ~59fps; Galaxy S6 cai de 30, ~27fps em 45 | Medição de device | Mobile measured | N deformers = N cópias de mesh, checa memória |
| Iterações Gauss-Seidel | 10+ | Cloth | Engineering practice | Não declarado |
| Parâmetros PhysicalQuery | Threshold oversized do Bucket1 100m; capacidade de folha 8; Dirty Grid Cell 1000/cobertura 16/overlap 32; eficiência de shape Sphere>Capsule>Box>>Convex>>>>TriangleMesh | Não declarado | Engine-version behavior (verify against target version) | Não declarado |

## 8. Red Lines de Leitura de Relatórios

Red lines gerais para leitura de relatórios de device / Profiler; coleta de baseline e fluxo self-test em profiling.md. Regras de decisão do lado GPU (GPU Bound / Fragment Shaded / Read&Write Stall / contagens de partículas) vê §2.

| Métrica | Threshold/medida de referência | Plataforma/tier | Natureza | Notas de re-check |
| --- | --- | --- | --- | --- |
| Definição de frame jank (tracking de framerate) | >83.33ms (baseline de frame-time de 30fps) e >2× a média dos 3 frames anteriores | Não declarado | Report figure | Thresholds cross-tool não são intercambiáveis |
| Pontos-chave de hitch | Tempo total de chamadas de função dentro de frames jank > 41.67ms | Não declarado | Report figure | Não declarado |
| Definições de tier de jank | Jank = frame time >2× a média dos 3 frames anteriores e 83–125ms; BigJank > 125ms | Não declarado | Report figure | Hitches de UI têm um threshold separado de 400–700ms |
| CI release gate | FPS≥28 · taxa de jank≤5% · memória≤3GB · heap Mono≤300MB; falhou = bloqueado do submission | Não declarado | CI release gate | Bloqueio direto de CI |
| Alerta de regressão de CI | Queda de FPS >5% / subida da taxa de jank >3% / heap Mono crescendo persistentemente sem convergir num período fixo → alerta | Não declarado | CI release gate | Patrulha de leak: não-convergência por N dias consecutivos → abre um ticket |
| Gap PSS−Reserved | Alargando persistentemente = memória de camada de engine não trackeada (Native Heap/cache de driver/SDK/file mappings) crescendo | Não declarado | Figura de monitoramento live | Comparação PSS cross-device engana (devices 16GB podem mostrar PSS dezenas de MB maior que 6GB — normal) |
| Armadilha da escada VRAM do PSS | Android 10/11 atualiza PSS só a cada 5 minutos após o boot → um salto grande deve ser rastreado 5 minutos para trás | Android 10/11 | Figura de monitoramento live | Timing de amostragem: só dumps manuais capturam detalhe full-frame |
| Fatia de overhead da indústria (2018) | Renderização + UI + lógica account por 80% do custo | Industry benchmark | Industry benchmark | Benchmark anual |
| Benchmark DC/triângulos da indústria (2018) | DrawCall P95<200; Triangle<200k (peak MMO 250k+) | Industry benchmark | Industry benchmark | Uma medida separada da recomendação ≤250 de §1 |
| Taxa de leak da indústria (2018) | 55% (referências Lua a principal causa) | Industry benchmark | Industry benchmark | Não declarado |
| Utilização de render de textures (2018) | Média de 50 projetos profundamente otimizados: 18% falharam; 40% carregados mas nunca renderizados | Industry benchmark | Industry benchmark | Métrica de densidade de render: desperdício de vértice/pixel é quantificável |
| Tabela de thresholds de spec de assets de arte | Cena total 50–60k tris / máx 100k; model único 300–1500 tris; DC por cena ≤50, total ≤250; hero ≤1500 / boss ≤2000 / elite ≤1000 / normal ≤800 tris; ossos 30–35, além de 40 com cuidado; textures RPG mid-range cena 256, personagem 128–256; partículas ≤50 por emitter, ≤500 same-screen | RPG mid-range | Art spec | Princípio de testabilidade: uma spec que não pode ser checada programaticamente é uma spec em branco; baseline de 6000 frames cobre devices de 700 frames |

## 9. Notas de Convergência e Dedup

Quando o mesmo threshold aparece em múltiplas seções, só uma linha é mantida com as naturezas listadas lado a lado; entradas principais convergidas:

1. **Peak Mono <40MB**: coletado em §4 (sub-alocação) e §5 (primeira linha), mantido na primeira linha de §5. ≤80MB (linha deep-test) e CI ≤300MB (linha de release) são **medidas diferentes**, mantidos como linhas separadas.
2. **GC ≥1000 frames/chamada**: coletado em engineering practice e o industry benchmark 2018 (pass rate só 23.2%), mantido numa linha de §5.
3. **Alocação única 2MB/8MB**: coletado duas vezes, mantido numa linha de §5.
4. **Top10 <50MB/10k frames**: coletado duas vezes, mantido numa linha de §5.
5. **Contagens de partículas**: same-screen <400 (§4), peak de contagem de sistemas ≤600 low-end / ≤1000 mid-high-end (§2), Playing/Active ≤50 (§2), art-spec ≤50 por emitter (§4/§8) — magnitudes diferentes, mantidas em §2 (peak de contagem de sistemas/Playing) e §4 (same-screen 400/500) respectivamente; "renderização de partículas <3ms" fica em §1.
6. **Família de thresholds de DC**: industry recommended ≤250 (§1), main-range low-end [0,150] (§1), UI <40 red line / 20–30 zona saudável / combate 40–50 (§3), art spec ≤50/250 (§8) — medidas diferentes (DC total de cena vs DC de UI vs spec), cada uma mantida sem merge.
7. **Font <10MB**: coletado em §3/§4, mantido em §3; o benchmark de payoff de font chinesa 50MB→<10MB fica em §4.
8. **Tabelas de config ≤20MB**: duas linhas da mesma fonte, mantidas numa linha de §4.
9. **Tiers de Streaming Budget**: mesmos valores duas vezes, mantidos numa linha de §4.
10. **Peak de contagem de assets >1**: mesma medida duas vezes, mantida numa linha de §4.
11. **Overdraw**: multiplicador de fill >3 / frame único >5 (base medida) vs figura de relatório ≤5 — mesma família, medidas diferentes, mantidas como duas linhas em §2.
12. **Inflação WebStream 4–5× / Mipmap ×1.33 / redundância 2%**: cross-coletadas dentro de §4, uma linha cada.
13. **Quatro valores de avaliação de física** (Simulate<3ms / Rigidbody<50 / colliders estáticos+dinâmicos <100): mantidos como duas linhas de §7 ao lado da família de tuning de parâmetros de física (chamadas de convergência MaxTimestep etc.) (valores de avaliação vs tuning de parâmetros).

**Não coletados**:

- A tabela de thresholds do lado Unreal (memória utilizável mid-range, soft budget por frame de incremental-GC, contagens de threads do TaskGraph, etc.) é dado de produto UE — excluída das tabelas Unity.
- Números de caso único (benchmarks de fatia de soft-shadow, timing de SSR, comparações de device Deform/Cloth, experimentos pontuais de GC, etc.) são majoritariamente medições one-off em vez de thresholds citáveis; excluídos exceto linhas dependentes de device (cap same-screen de Deform).

## 10. Thresholds Suplementares

| Métrica | Threshold | Medida e direção de troubleshooting |
| --- | --- | --- |
| Texture L1 Cache Miss | **< 15%** (cap recomendado) | Avaliação de hit rate do texture cache de GPU; quando acima, checa em ordem: filtering de texture (desabilita anisotropic/trilinear) → Mipmaps habilitados → formato de compressão (ASTC tem hit rate alto, vê memory.md §②). Armadilha relacionada: vizinhos de TextureArray com diferentes texture IDs podem levar o L1 Miss a 77% (mecanismo de falha do TextureArray em cache-miss-and-simd.md §2). |

> Nota de coleta: adicionada junto com a família de thresholds de renderização GPU de §2; fonte das medições UWA GOL GPU Counter, não valores da doc oficial do Unity.
