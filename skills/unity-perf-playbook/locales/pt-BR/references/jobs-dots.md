# Playbook de Job / Burst / DOTS e backend de scripts

> Para a camada do modelo de execução do Unity: quando vale mover cálculo para Worker threads (Job/Burst), a rota ECS/DOTS para cálculo homogêneo em grande escala, e o lado de engenharia do backend de scripts IL2CPP/AOT.

## 1. Quando usar Job/Burst: pré-requisitos de decisão

- **Arrume primeiro a organização de dados, depois acrescente Burst.** Escada medida (200 cubes × 400 lookups): `World.Active.GetLookup` cru 2.89ms → lookups pela metade 1.31ms → lookups extraídos do loop com estruturas de dados pré-organizadas 0.718ms → mais Burst **0.045ms**. Burst ainda rende ganhos de ordem de magnitude sobre código já otimizado, mas o rework de organização de dados é pré-requisito — inverta a ordem e os ganhos se comem sozinhos.
- **DOTS não é bala de prata.** A lógica de negócio fica no C# Mono/IL2CPP regular; DOTS é só para **cálculo homogêneo em grande escala** (entidades massivas, simulação de enxames, operações matriciais em bloco). Critério de decisão: só vale avaliar quando há milhares de unidades do mesmo tipo na tela, ou os loops por-objeto-por-frame viram hotspots.
- **Precedentes de Job-ização existentes**: mover o cálculo de matrizes de ossos do skinning para Worker threads + dispatch precoce pode comprimir o custo do main thread a dígitos únicos de porcentagem do original (anim.md §2.1); o solve de cloth Job-ificado vence o plugin por vários múltiplos (physics.md §2.1). estes são o tier médio "sem DOTS, só Jobs".

## 2. Modelo de execução de Jobs: mecânica e armadilhas de interpretação

- **Jobs são um framework de scheduling, não de programação.** A lógica é encapsulada num Job que o engine agenda em Worker threads; os dados cross-thread devem passar por NativeContainers (`IJobParallelFor` etc.) — os tipos managed planos fora de containers são todos cópias (overhead de marshalling), não memória compartilhada.
- **Leia a view de threads do Timeline no Profiler.** A carga DOTS/Job vive em Worker threads — **um frame rate alto no main thread não significa ausência de gargalo**; use a view Timeline para ver o placement de Jobs e a carga inter-core. O debugging com breakpoints e `BeginSample` precisam de `[WithoutBurst]` para surtir efeito.
- **RenderThread alto ≠ pressão de renderizado**: pode estar esperando Jobs de MeshSkinning/Cloth (rendering.md §1.2); sob o pacote de renderizado multithread o main thread só vê RenderLoopJob enquanto o custo real de submission fica oculto — teste com o pacote não-multithread.
- **EntityCommandBuffer tem um frame de atraso.** Os comandos ECB não executam de imediato; o ECBSystem os re-executa no frame seguinte. Armadilha clássica: uma entidade criada via `ECB.CreateEntity` dentro de um Job só existe no frame seguinte, então a lógica seguidora que depende dela vai um frame atrás. Todo requisito de "entidade criada este frame, lida este frame" precisa de checks explícitos de timing do ECB; recomendado: crie primeiro uma entidade Tag placeholder e deixe o ECB só migrar.
- **Referência de escala**: 128.000 entidades rodando normalmente a ~85fps num PC mid-range; 10.000 espadas voadoras saindo em formação ainda ~60fps — ECB+Jobs suporta entidades em grande escala; mas as armadilhas do caso vieram majoritariamente de "levar hábitos de GameObject para ECS".

## 3. Rota DOTS/ECS: organização de dados e essenciais de arquitetura

- **Os cache hits determinam a eficiência de traversal**: traversar um array 2D por linha (memória contígua) vs por coluna (acesso saltitante) pode diferir em dezenas de vezes; a essência dos ganhos de ECS é recompor acesso aleatório em acesso linear. Os componentes se organizam como arrays homogêneos contíguos (Chunks); os Systems traversam arrays, não objetos.
- **Structs simulam polimorfismo**: os componentes ECS não podem herdar; alinhe o layout de campos de cada subclasse num struct (cabeçalho comum + campos por estado), interprete a memória por um campo de estado — uma "máquina de estados polimórfica" com value types e GC zero.
- **Passe dados entre Systems via message entities / DynamicBuffers**: não dependa diretamente dos resultados intermediários de outro System; escreva entradas/saídas como DynamicBuffers anexadas a message entities, apoie-se na ordem de dependência de Systems para o timing — naturalmente Job-friendly.
- **Ganhos da separação lógica/apresentação**: a mesma lógica roda em cliente/servidor (sem renderizado, sem GameObjects); o replay determinístico suporta gravações e reconexão; a consistência cross-endpoint é verificável; a lógica é testável unitariamente. Os frames de lógica avançam a um passo fixo; quando a apresentação perde frames, faz catch-up — o loop de catch-up precisa de um teto.
- **Pré-cacheie referências de Entity dentro dos Systems**: puxar a lista completa de entidades toda vez é um anti-padrão (caso: 500 entidades extraídas completas = ~10ms de overhead de init); cacheie referências, refresque incrementalmente.
- **Red lines de custo de servidor medidas por match**: a mesma lógica num servidor de 8 cores, 50ms/match → 13 matches por máquina; comprimido a 20ms/match → a contagem de máquinas se reduz pela metade. Meça linhas de pressão por custo de lógica por match, não por frame rate do processo.
- **Verificação de consistência**: sistemas tipo lockstep cross-endpoint — rode 10.000 vezes com inputs idênticos; inconsistência acima de ~1.5% dos runs deve ser consertada (convenção de indústria).

### 3.1 Técnicas gerais de otimização: acesso a dados cache-friendly

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> A expansão no nível de mecanismo do primeiro ponto de §3 "os cache hits determinam a eficiência de traversal" — os princípios não são específicos de ECS; aplicam a qualquer traversal data-intensive.

- **Colete só os dados que importam, e deixe o bloco inteiro entrar na cache rápida**: quando um System executa, colete só os Componentes que lhe importam — o runtime de CPU carrega aquele bloco contíguo inteiro para a cache rápida, reduzindo a contagem de Cache Miss e subindo o hit rate. O contraexemplo é o "hábito de objeto": tocar um campo arrasta todo o grafo de objetos para a cache. ECS encaixa extrememente bem com arquitetura SIMD data-intensive, empilhando ganhos adicionais.
- **Cuidado com os puxões indiretos das APIs de alto nível**: o acesso a propriedade como `transform.position` adiciona toda a data relacionada do GameObject à cache, desperdiçando espaço de cache precioso; sob ECS só o campo Position entra em memória. Regra geral: **quanto "mais acima" a rota de acesso, mais data irrelevante é arrastada para a cache de passagem** — os loops quentes deveriam agarrar data crua primeiro (campos de componentes / elementos de array), não cadeias de propriedades de objetos.
- **A hierarquia de armazenamento determina o valor do hit**: memória → L3 → L2 → L1, a latência de acesso cai por ordens de magnitude por nível (quanto menor a cache, mais perto da CPU, mais rápida e menor capacidade); a CPU prediz os lookups nível por nível e desce à memória mesma num Miss. A locality de acesso (temporal + espacial) decide em que nível a data aterrissa — é a causa raiz de "traversal por linha vs por coluna diferenciando-se em dezenas de vezes".
- **Acesso por ID / ordem contígua**: os layouts de memória data-oriented são naturalmente apertados e encaixam com a mecânica de cache das CPUs modernas; ECS referencia entidades por ID em vez de ponteiros, então múltiplos Jobs acessando a mesma entidade em paralelo evitam Data-Race mantendo o stream de acesso contíguo e evitando cache thrash. A traversal bruta (só loopar, sem otimizar) é nativamente cache-friendly e rápida; ao inverso, estruturas espaciais como quadtrees desordenam a ordem de cache — a complexidade algorítmica cai, mas a execução de CPU pode não ficar muito mais rápida (ambos os sorts importantes em pipelines de ray-tracing existem para ordenar data).

## 4. Burst e o pipeline de compilação

- **Burst se baseia em LLVM**; linha oficial: "até 30% mais rápido que C++ no melhor caso" (otimização agressiva + atribuição de registradores).
- **Burst compila o output do pipeline IL2CPP** — o baseline IL2CPP (cálculo mediando 1.5–2× vs Mono) é pré-requisito; os ganhos de Burst se descontam em projetos Mono.
- **O dividendo de memória do IL2CPP**: diferente de Mono, IL2CPP pode devolver memória livre de GC ao OS — a red line de "o heap só cresce" pode relaxar um notch sob IL2CPP (cross-check: scripts-gc.md §2 comparação de backends).
- **Quatro razões por trás da retirada do Mono**: licensing / performance / custo de manutenção / suporte 64-bit; a direção oficial é IL2CPP + Burst. Isso fundamenta a "seleção de backend", não "migra já".

## 5. Engenharia IL2CPP / AOT

### 5.1 Cadeia de decisão do backend

- **Ordem de decisão**: políticas de store 64-bit → Android força IL2CPP; iOS é AOT-only. Sem necessidade de hot-update de DLLs C#, envie Mono no início do projeto e IL2CPP para o release.
- **Com necessidade de hot-update de C#**: sob IL2CPP use HybridCLR (nível runtime) ou ILRuntime (interpretado, um degrau grande de performance abaixo); quando os metadados de uma VM de terceiros não alcançam o IL2CPP, o mecanismo de metadados suplementares suporta genéricos AOT.
- **Aviso sobre a comparação de tamanho**: `libil2cpp.so` de Android 40MB vs `libmono.so` 3MB — **comparar tamanhos brutos não significa nada**: o primeiro contém toda a lógica compilada para C++, o segundo é só a VM; o driver principal do crescimento de pacote do IL2CPP = a explosão de código C#→C++, melhorando continuamente em versões novas.
- **Por que o PSS do IL2CPP excede o Mono**: 64-bit + expansão de genéricos aparece em Code / Native Heap / Private Other (cross-check: memory.md §① taxonomia); no iOS, os arrays managed grandes vivem na região VM_ALLOCATE — mude o Instruments para All VM Regions.

### 5.2 Stripping e armadilhas de build

- **Trade-off do Strip Engine Code**: marcá-lo também elimina Engine Code; linha oficial: "ativá-lo reduz o tamanho de código; se algo quebrar, desative-o". **Ative-o com cuidado em projetos de reflection / hot-update**.
- **Checklist de redução de tamanho IL2CPP** (ganhos de memória e pacote): 1MB de C# ≈ 3MB de binário IL2CPP; tire Built-in Packages sem uso; reduza a geração de Lua Wrap; link.xml preserva até nível de classe; Managed Stripping Level=Medium (High é mais duro mas mais arriscado); iOS ARM64 only; strip de símbolos mas conserve o symbol.zip. Comece a meio de projeto, não perto do lançamento.
- **Armadilha de incremental-build do Xcode**: após o codegen do IL2CPP, C# sem mudanças mas mtimes tocados em arquivos como `Preprocessor.h` disparam um recompile completo — sincronize por diff de conteúdo (svn/ferramentas diff) para esquivar.
- **As ferramentas de benchmark ficam cegas no backend**: alguns relatórios comerciais perdem detecção de resource-management, GPU-performance e heap-memory em modo IL2CPP — **os testes que cubram esses três devem buildar com Mono**, senão é um ponto cego de dados (princípio geral: ao trocar de backend, confirme que a cadeia de monitoramento continua viva).

## 6. Checklist de mal-entendidos comuns

1. **Frame rate alto no main thread = sem gargalo** ✗ — a carga de Jobs vive em Worker threads; leia a carga inter-core na view Timeline.
2. **DOTS coloca rápido** ✗ — arrume primeiro a organização de dados, depois Burst; a lógica de negócio fica no C# regular, DOTS só come cálculo homogêneo em grande escala.
3. **Acessar objetos managed livremente dentro de Jobs** ✗ — tudo fora de containers é cópia por marshalling; a data cross-thread passa por NativeContainers.
4. **ECB.CreateEntity legível no mesmo frame** ✗ — re-executado no frame seguinte; a lógica sensível a timing cria entidades placeholder primeiro.
5. **libil2cpp.so maior que libmono.so = IL2CPP está inchado** ✗ — o primeiro contém todo o código de lógica, o segundo é só a VM; denominadores distintos.
6. **O heap só cresce sob IL2CPP também** ✗ — IL2CPP pode devolver memória ao OS (Mono 2.x é o de só-crescer); leia a red line por backend.
7. **Burst rende igual em projetos Mono** ✗ — Burst compila o output do pipeline IL2CPP; o baseline IL2CPP é pré-requisito.
8. **Strip Engine Code, só ative** ✗ — ative com cuidado em projetos de reflection/hot-update; a primeira reação ante quebras é desativar e re-testar.

## 7. AoS/SoA e a camada de mecanismo de cache (complemento)

> Fonte: lista de merge do corpus A5/B9/B14/B15 (adicionado 2026-12). Os arquivos originais do corpus foram retirados com a biblioteca de casos; só ficam as conclusões de entrada. Para seleção de ferramentas e conclusões de cache de texturas na camada de mecanismo, ver cache-miss-and-simd.md §2, §3.

### 7.1 Condições-limite de AoS/SoA (A5)

<!-- source: data/forum/topics/890905-if-soa-is-faster-than-aos...md L100–114 (DreamingImLatios)；751653-...fibonacci-man.md L36–40 -->

- **Esgotamento do stream de prefetch**: os prefetchers de hardware trackeiam uma contagem limitada de streams de acesso; acima de ~8 componentes, o acesso intercalado/multi-stream derrota o prefetching — use layouts de interleave bloqueado estilo XXXXYYYY_ZZZZ para que cada stream se mantenha contíguo.
- **Amplificação de acesso aleatório**: após AoS puro → múltiplos arrays SoA, o acesso aleatório ao mesmo índice produz cache misses × contagem de arrays; só a traversal sequencial colhe o dividendo de SoA.
- **Contraexemplo**: estruturas pequenas com leitura/escrita de alta frequência, como blending de animação — o type punning AoS (reinterpret do struct inteiro) na verdade vence. SoA não é incondicionalmente mais rápido.
- **Posicionamento de Burst**:facilita escrever SoA + SIMD (a vetorização é feita pelo compilador), não substitui as decisões de organização de dados.

### 7.2 Camada de mecanismo cache-friendly de ECS (B9)

<!-- source: …/articles/UWALab_Dmotion.md L122–126；ECS.md L20–24；ECS1.txt L34 -->

> A expansão no nível de mecanismo foi mergeada em §3.1 "Técnicas gerais de otimização: acesso a dados cache-friendly" (mesmo corpus de fonte); aqui só fica o ponteiro de entrada B9 e a conclusão incremental.

- **O acesso por ID evita Data-Race**: as entidades são referenciadas por ID em vez de ponteiros, então múltiplos Jobs acessando a mesma entidade em paralelo não precisam de locks — a vantagem única de ECS sobre a traversal OO por ponteiros (não expandida em §3.1).

### 7.3 Layout sequencial e estilo de traversal DOTS (B14/B15)

<!-- source: …/articles/EDU_LogicalTree.txt L32；UWA_LCTree.md L40；data/forum/topics/759761...md L72 -->

- **O layout sequencial sobe os hit rates**: a data de logical-tree/DOTS disposta em ordem de acesso melhora os cache hits (cross-check com §1 data-organization-first e cache-miss-and-simd.md §1 "ordem de traversal > estrutura de dados"; aquela seção também leva a fórmula de ganhos DOTS).
- **Limite quantificado dos ganhos DoD**: para objetos individuais, OO é só ligeiramente mais lento; a lacuna de ordem de magnitude se abre só com objetos homogêneos massivos — não corra para a conversão DoD completa em escala pequena.