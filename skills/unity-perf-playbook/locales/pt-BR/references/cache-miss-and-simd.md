# Playbook da Camada de Mecanismos SIMD & Cache

> Playbook agnóstico de engine. Todos os números são valores de referência empíricos; re-valida nos dispositivos alvo antes de confiar neles.
> Este arquivo cobre apenas mecanismos, regras de decisão e padrões de otimização **que aterrissam em ações concretas**; o background de instruction-set, os detalhes de operação de ferramentas e os índices de corpus foram aparados — só conclusões e tabelas de seleção.

## 1. Padrões de Otimização SIMD

<!-- source: …/articles/PhysicalQuery.md L21–122；GPU.md L28/L49/L108；ComputeShader.md L9–12, L135；TechSharing_202.md L151；TechSharing_282.md L98–106 -->

- **Ordem de traversal > estrutura de dados**: traversar um array contíguo linearmente é mais friendly para a cache da CPU do que estruturas de árvore — em tamanhos de dados pequenos um scan linear vence estruturas espaciais; dispor os dados na ordem de acesso sobe o hit rate (nível de mecanismo: jobs-dots.md §7.3).
- **Branch divergence em Warp / SIMT**: 32 threads num warp executam uma instrução em lockstep; ambos os branches do if/else são tomados (lanes que não casam ficam mascaradas) e `break` falha dentro de um warp — branch divergence significa custo em dobro. Dentro de kernels de GPU: **poucos branches, mais aritmética**; as caches de GPU são pequenas e escondem latência via paralelismo maciço, com predição de branch mais fraca que a CPU.
- **Arredondamento de numThreads**: contagens de thread-groups de ComputeShader são de preferência múltiplos de 32/64, evitando warps de cauda meio carregados (arquiteturas Mali são a exceção — granularidade de dispatch diferente).
- **Tiling e alinhamento em float4**: encape parâmetros por-objeto em canais de float4 (modos URP), alinhe atributos de vértice em float4 (ES3.0), para que os loads usem instruções largas e possam ser vetorizados.
- **Fórmula de uma linha do DOTS**: ganhos de DOTS = cache friendliness + SIMD + multithreading + struct de-GC + LLVM Burst, os cinco empilhados; faltando qualquer elo (especialmente a organização de dados primeiro) os ganhos entram em desconto — bate com jobs-dots.md §Common Misconceptions 2 "DOTS deixa rápido".
- **Formulação branch-free é a pré-condição compartilhada da friendlyliness SIMD/GPU**: combinações puramente aritméticas da mesma entrada podem ser auto-vetorizadas pelo compilador (lado CPU Burst/ISPC igualmente saturam a largura vetorial); a versão com branches por-item mata a vetorização na hora. Caso de manual: 4.3 EvaluateSH9.

## 2. Conclusões da Camada de Mecanismos de Cache e TextureArray

> Camada de mecanismo AoS/SoA: jobs-dots.md §7; prefetch/batching para traversal de GC: scripts-gc.md §8; threshold de Texture L1 Miss <15%: thresholds.md §10.

- **Texture L1 Cache Miss < 15% (teto recomendado)**; ordem de investigação de estouro: modo de filtering (desligar anisotropic/trilinear) → Mipmaps → formato de compressão (ASTC).
- **Mergear arquivos pequenos em arquivos grandes** produz efeitos de IO prefetching; os file handles do engine são cacheados.
- **Acesso não-clusterizado em workloads de pathfinding é o gargalo principal de cache-miss**: rework de NodeStruct 84B → split em estilo SoA é efetivo.
- **Mecanismo de falha do TextureArray e cuidados** (2.1):

<!-- source: …/articles/TechSharing_412.md L38–40（.txt 版 L17/L29 互证）；…/articles/UWA_GOLGPUCounter2.md L37–42 -->

- **Posicionamento de valor**: o TextureArray existe para **blendar múltiplas texturas diferentes num draw call, economizando state switches** — para desenhar em batch materiais homogêneos é a ferramenta certa, não um assassino de cache em si.
- **Mecanismo de falha**: quando pixels adjacentes amostram através de layers do Array, cada troca de layer re-busca um bloco de texel — medido: um esquema de terrain ID-map (todas as texturas de chão como TextureArray) levou o **Texture L1 Cache Miss a 77%** (iPad Air 5; cai quando não usado).
- **Cuidado 1**: quando os IDs de Array de pixels adjacentes são **altamente consistentes**, a economia de state switches do array não é colhida enquanto o custo cheio de cache é pago — um layout de textura única ou atlas se adapta melhor.
- **Cuidado 2**: particione o draw por material para reduzir pixels adjacentes de IDs cruzados — mantenha a amostragem dentro de uma região de tela na mesma layer.
- **Cuidado 3**: esquemas de ID-map devem preferir **layout de textura única** (empacotar múltiplas texturas de chão numa imagem/atlas grande), usando offsets de UV em vez de amostragem com troca de layer; quando um Array é realmente necessário, combine Mipmaps e formatos de compressão para encolher o volume de texel por layer (thresholds e cadeia de investigação: thresholds.md §10).

## 3. Seleção de Ferramentas de Cache Miss

> Metodologia geral: **primeiro confirme uma fatia alta de Memory Bound → localize até função/DrawCall → então conserte organização de dados e padrões de acesso**. As ferramentas só respondem "onde erra"; as correções vivem nas camadas de mecanismos de §1 e §2.

<!-- source: intel.com VTune User Guide；amd.com uProf IBS docs；baeldung.com perf cache misses；valgrind.org cg/cl-manual；learn.microsoft.com EventPipe；benchmarkdotnet.org Hardware-Counters-Diagnoser；adamsitnik.com Hardware-Counters-ETW -->

### 3.1 Referência rápida de seleção

| Cenário | Primeira escolha | Alternativa |
|------|------|------|
| Atribuição de miss de CPU em desktop/Editor x86 | VTune Memory Access | perf record |
| Lado de console AMD Zen | uProf IBS (sampling do Zen 2+ preciso até o instruction stream; `_LAT` dá a latência real de um miss único direto) | VTune (usável em modo event-degraded) |
| Triagem rápida no Linux | perf stat primeiro pela miss rate (**misses/references acima de ~5–10% vale mergulho fundo**), depois record até funções e linhas de assembly | likwid |
| Comparação A/B sem PMU (CI/VMs) | Atribuição por linha de código do Cachegrind/Callgrind; **use só para deltas relativos antes/depois de mudanças de layout**, nunca misturado com valores absolutos de device | — |
| Entrada de hotspot por função no Unity | Unity Profiler módulo CPU (não tem contadores de cache-miss em si; responde onde; **por quê: acople VTune/uProf**) | Deep Profiler |
| Métrica agregada de texture-cache em mobile | UWA GPU Counter (Texture L1 Cache Miss %; threshold: thresholds.md §10) | AGI System Profile |
| Alarmes de regressão cross-platform de versão | PerfDog (tendências na timeline pinam a janela de degradação, depois capture fino no UWA/Streamline; **é um alarme, não um microscópio**) | — |
| Análise profunda Mali/Adreno até DrawCall | Streamline (capturável em Android não-rooted; alinha contadores à timeline com passes de CPU/GPU) / AGI (contadores de comportamento de cache) | Graphics Analyzer |

### 3.2 Ecossistema C# / .NET

> As ferramentas C# respondem "qual função managed está cara"; a atribuição por hardware-counter ainda pede VTune/uProf/perf. Nos cenários Unity, a camada C# usa Profiler+EventPipe; as ferramentas de hardware entram na camada nativa/engine.

<!-- source: github.com/microsoft/perfview；learn.microsoft.com EventPipe Overview；benchmarkdotnet.org EtwProfiler + Diagnosers；jetbrains.com/dotmemory -->

- **PerfView**: análise oficial de CPU+memória do .NET, alinhando funções quentes com padrões de GC/alocação — o primeiro elo da cadeia "curto a lista de funções, depois passa para ferramentas de hardware". Sem contadores de miss L1/L2.
- **Família EventPipe (dotnet-trace / dotnet-counters / dotnet-gcdump)**: captura low-overhead cross-platform, sem PMC de hardware — para sinais indiretos de cache como "pressão de GC / taxa de alocação anormais".
- **BenchmarkDotNet HardwareCountersDiagnoser**: hardware counters ETW embutidos nos benchmarks, reportando misses L1/L2/L3 por benchmark — **o caminho open-source mais próximo de "cache miss atribuído a uma função" no lado C#** (Windows + ETW PMC).
- **Biblioteca TraceEvent**: a biblioteca C# para captura e processamento de ETW/EventPipe (por baixo do PerfView), adequada para embutir em ferramentas próprias; use-a para coletar contadores PMC direto sem BenchmarkDotNet.
- **dotMemory**: análise de heap managed — tamanho do object graph, fragmentação, hotspots de alocação, isto é, "a montante da cache friendliness".
- **Conclusão**: análise de cache-miss no lado C# = ETW PMC (Windows) ou perf/VTune acoplado (Linux) — sem roda open-source autônoma. A camada C# do Unity no mobile não tem ETW — use Unity Profiler + Deep Profiler para curto-circuitar funções; as contagens de miss de hardware vêm do lado do device (UWA/Streamline).

## 4. Armônicos Esféricos e Vetorização do EvaluateSH9

> Referência completa de SH: conclusões de nível de mecanismo + tabela de funções de base + código + tabela de seleção de abordagens adjacentes; background de vetorização SIMD: §1.

### 4.1 Intuição e definição matemática

<!-- source: en.wikipedia.org/wiki/Spherical_harmonics；docs.unity3d.com SphericalHarmonicsL2；TheRealMJP/SHforHLSL README -->

- **O que é**: uma função L(θ,φ) na esfera (quanto light vem de uma direção) como soma ponderada de funções de base ortogonais — os pesos são os coeficientes. Iluminação suave de baixa frequência precisa só das primeiras bandas; milhares de texels de cubemap comprimem em 9–27 números. A versão esférica de uma série de Fourier; l = resolução de frequência.
- **A ortonormalidade é a propriedade mais valiosa**: as funções de base têm produtos internos pair a pair de δ — o produto interno de duas funções iguala o produto duto elemento a elemento dos seus coeficientes, então **projeção = integração de produto, convolução = multiplicação de coeficientes** (sob kernels de simetria de rotação) — a matemática de iluminação nunca volta para amostragem na esfera.
- **Tabela de funções de base**: L0 constante, 1 termo; L1 linear y/z/x, 3 termos (**ordem de eixos do Unity [y,z,x]**, a convenção Geomerics — difere da Wikipedia; cuide da portabilidade dos coeficientes); L2 quadrática xy/yz/3z²−1/xz/x²−y², 5 termos. Pela ordem L existem **(L+1)²** coeficientes; cada ordem soma 2L+1. Gráficos usa SH real (coeficientes armazenados direto como floats).
- **Armadilha de nomenclatura**: na literatura L1 às vezes é chamado de first-order e às vezes de second-order (contar bandas vs valores de l) — cheque a tabela antes de ler um paper.

### 4.2 Cenários de aplicação

<!-- source: en.wikipedia.org Spherical harmonic lighting；ppsloan.org StupidSH36.pdf；docs.unity3d.com LightProbes-TechnicalInformation；…/articles/PRTGI1.md L75–77 -->

- **SH ambient / IBL**: projete um cubemap em coeficientes; EvaluateSH(normal) em runtime yields a irradiância diffuse direto — pulando a amostragem inteira do environment-map.
- **Light probes**: os Unity Light Probes guardam 27 floats por probe (9 coeficientes × RGB); o APV é o upgrade da mesma família (SH + SkyVisibility, suportando oclusão dinâmica de skylight mas não luzes dinâmicas).
- **Transferência de radiosity pré-computada PRT**: o operador de transferência "luz incidente → luz que sai" (sombras, inter-reflexão) também é projetado em SH; runtime = **produto duto** dos vetores de coeficientes de transferência e de iluminação — iluminação dinâmica + sombras suaves + inter-reflexão de baixa frequência em tempo real.
- **Extensões de alta frequência**: reflection probes buckets por roughness; cores view-dependent de 3DGS guardadas como coeficientes SH por splat.
- **Gargalo do triple product**: multiplicar duas funções SH (visibility × radiance) não tem fórmula barata; em frequências média-altas o triple product se torna o custo principal.
- **Truque de pré-divisão por PI**: a convolução cósseca no domínio SH é multiplicação constante por banda; o APV pré-divide os coeficientes por PI, economizando ALU em runtime.

### 4.3 EvaluateSH9: da versão com branches para a versão vetorizada

<!-- source: …/articles/PRTGI1.md L80–130（参考 Unity SphericalHarmonics.hlsl）；PRTGI1.txt L23/L42 -->

A versão antiga percorre uma cadeia de if por função de base, rodando lógica condicional completa em cada chamada dentro do loop:

```hlsl
// Old version - heavy branch logic
float SH(in int l, in int m, in float3 s) {
    if (l == 0) return kSHBasis0;
    if (l == 1 && m == -1) return kSHBasis1 * y;
    // ... 9 items, one if each
}
for (int shIndex = 0; shIndex < 9; shIndex++)
    contribution = SHProject(shIndex, dir) * totalRadiance * ...;
```

A versão vetorizada — calcula os 9 valores de base de uma vez, multiplicação unrolled pelas constantes de normalização, acesso contíguo de array no ponto de uso:

```hlsl
void EvaluateSH9(in float3 dir, out float sh[9]) {
    float x = dir.x, y = dir.y, z = dir.z;
    sh[0] = 1.0;                    // L0 constant
    sh[1] = y;  sh[2] = z;  sh[3] = x;          // L1 (Unity axis order)
    sh[4] = x * y;                              // L2
    sh[5] = y * z;
    sh[6] = 3.0 * z * z - 1.0;                  // Y_2^0, = 2z²-x²-y² (½ folded into constants)
    sh[7] = x * z;
    sh[8] = x * x - y * y;
    [unroll] for (int i = 0; i < 9; ++i)        // multiply normalization constants
        sh[i] *= kSHBasisCoef[i];
}
// Use site: one evaluation, contiguous array access
float shCoeffs[9];
EvaluateSH9(dir, shCoeffs);
[unroll] for (int i = 0; i < 9; ++i)
    contribution += shCoeffs[i] * totalRadiance * ...;
```

- **Fluxo de cálculo**: valores de base (polinômios de dir) → multiplicação unrolled por kSHBasisCoef para normalização → multiply-accumulate elemento a elemento contra os coeficientes de radiance/transferência; o caminho inteiro é multiplicação, subtração e acesso de array — **sem branches**.
- **A reescrita equivalente do `3z²−1`**: Y₂⁰ = (3z²−1)/2 com o ½ omitido (dobrado nas constantes), e usando z² com x²+y²=1−z²−x² para economizar uma elevação ao quadrado.
- **Por que vetorizar (dual-friendly SIMD/GPU)**: as 9 funções de base são combinações puramente aritméticas do mesmo dir — o compilador pode auto-vetorizar (packing float4 xyz+constante), e o Burst/ISPC no lado CPU igualmente; a versão com branches testando l/m por item mata a vetorização. Na GPU, cadeias de if ocupam slots de instrução e sobem a pressão de registers mesmo quando warp-uniform (mecânica de warp/SIMT: §1). Os valores de base dependem só de dir — calcule uma vez, guarde e reutilize; a etapa de produto duto degenera num pipeline FMA puro.

### 4.4 Prós, contras e fronteiras de aplicabilidade

<!-- source: en.wikipedia.org Spherical harmonic lighting；ACM DL 10.1145/3478513.3480563 Fast and Accurate SH Products；…/articles/PRTGI1.md L77；ppsloan.org StupidSH36.pdf -->

- **Prós**: storage minúsculo (27 floats/probe vs milhares de texels de cubemap); avaliação barata (um EvaluateSH9 + produto duto ≈ poucas dezenas de FMAs); a matemática de domínio de frequência (rotação, convolução, adição, interpolação) toda acontece no espaço de coeficientes — interpolação linear de coeficientes entre probes dá transições suaves.
- **Só serve para sinais suaves de baixa frequência**: ambient, diffuse GI, sombras suaves, inter-reflexão em larga escala funcionam; **detalhe de alta frequência (bordas de sombra nítidas, specular highlights, padrões projetados crisp) embaça ou faz ringing** (fenômeno de Gibbs).
- **O teto de ordem vs frequência**: os coeficientes crescem como (L+1)² e o custo do triple product sobe com eles — o ponto de doçura prático é L2 (9 coeficientes); L36 é para offline/casos especiais.
- **Trade-off de densidade do PRT**: mais dados de PRT → densidade de probe abaixo do APV → Diffuse de alta frequência ignorado, servindo semi-externo; alta frequência em indoor pede estruturas complementares estilo Surfel/Brick.
- **Mnemônico de decisão**: **escala de variação do sinal ≥ espaçamento dos probes → SH basta; frequências mais altas abaixo do espaçamento dos probes → rotas de texture/cache**.

| Necessidade | Escolha | Motivo |
|------|------|------|
| Diffuse GI estático | Lightmap / APV | Probes mais baratos; APV evita UV2 |
| Iluminação dinâmica + inter-reflexão de baixa frequência | PRT (SH transfer) | Produto duto em tempo real, L2 basta |
| Mudanças dinâmicas de direção de luz | Re-projeção de SH ambient | Rotação/adição baratas no espaço de coeficientes |
| Sombras/speculars nítidos | Shadowmap / cubemap de reflection-probe | O teto de alta frequência do SH não alcança |
| Aparência view-dependent | SH por-splat (3DGS) / projeção de BRDF | Representação padrão de função direcional |

> Trade-off de CacheMiss de guardar coeficientes SH como uma texture 3D (RGB111110Float): PRTGI1.txt L43.