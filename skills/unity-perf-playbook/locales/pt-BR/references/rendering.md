# Playbook de Otimização de Performance de Renderização

> Referência generalista de otimização de rendering Unity: mobile-first, com PC como contraste. Cobre a composição de custo do lado CPU e GPU do rendering, o trade-off de batching e instancing, os princípios de arquitetura de GPU, a interpretação de métricas, sombras/iluminação e as armadilhas comuns. Sem dependência de ferramenta de diagnóstico comercial — o toolkit de medição é Unity Profiler, Frame Debugger, RenderDoc, estatísticas embutidas do engine e hardware counters de GPU (como lê-los em §5); todos os números deste documento são valores de referência empíricos e devem ser re-verificados no dispositivo-alvo ao reutilizar entre devices/projetos.

**Princípio geral de triagem: primeiro localize o lado, depois o segmento, por último escolha a rota.**

1. Primeiro CPU-bound ou GPU-bound: tempo de Camera.Render no main thread vs esperas tipo WaitForPresent/WaitForGPU (§1.2).
2. Se CPU-bound, divida em quatro segmentos: culling / submission / espera / custo fixo (§1.1).
3. Se GPU-bound, perfure por camadas: fill rate → arquitetura → métricas (§3–§5).

Três rotas gerais de redução de custo de submission de CPU (percorrem todo o documento):

- **Reduzir quantidade**: culling, LOD, controle de hierarquia, menos objetos duplicados;
- **Batching**: static batching / SRP Batcher / GPU Instancing / dynamic batching escolhidos por condições (§2);
- **Reduzir o custo por submission**: shaders com estado mais simples, menos Set/Upload repetidos (o SRP Batcher pertence a esta classe).

## 1. Composição do Custo de Renderização no Lado CPU

### 1.1 Decomposição em quatro segmentos do render CPU por frame

No Camera.Render do Unity Profiler, o custo de render CPU se decompõe em quatro segmentos — **localize o segmento antes de escolher a rota**:

| Segmento | Conteúdo | Sintomas típicos e destino |
|---|---|---|
| Segmento de culling | Determinação de visibilidade, culling de Canvas de UI, corte de shadow casters | Share de Culling empiricamente 10%–20%; **acima de 20% pede atenção** (§1.3) |
| Segmento de submission (preparação de Batching/DrawCall) | Static batching, dynamic batching, SRP Batcher, empacotamento de Instancing, state switches | Submission alto → sistema de batching em §2 |
| Segmento de espera (Wait/Present) | WaitForTargetFPS / BuildBatch / Gfx.WaitForPresent / WaitForGPU | Alto aqui geralmente **não é bottleneck de CPU** mas GPU-bound ou vsync (§1.2) |
| Segmento de custo fixo (preparação de render) | Overhead fixo por câmera: sombras, pós-processamento, gestão de oclusão, switches de RT | Fonte principal quando um modelo/câmera único sai caro — percorra cada controle e seu timing de habilitação |

### 1.2 Dinâmica do segmento de espera — julgando o gargalo real

- **WaitForTargetFPS e BuildBatch são mutuamente exclusivos**: com vsync ligado a espera aparece em WaitForTargetFPS, desligado aparece em BuildBatch; um dos dois alto isoladamente não é gargalo — olhe o elo seguinte da espera.
- **Gfx.WaitForPresent (render multithread) / Graphics.PresentAndSync (render monothread)**: espera de Present no main thread + espera de vsync; **valor alto = GPU sobpesada** — ataque por contagem de triângulos, shaders mais simples, resolução menor. Na maioria dos devices Android o vsync não é desligável.
- **WaitForGPU alto = GPU-bound**. Note que WaitForPresent discreto também não significa GPU ociosa — cruze com as métricas do lado GPU (§5).
- **RenderThread alto ≠ pressão de rendering**: pode estar esperando Jobs de MeshSkinning/Cloth.
- **WaitingForJob alto**: pode ser o Job de rebuild de Canvas de UI ainda não concluído segurando a thread de render (parte do cálculo do UGUI saiu do main thread em versões iniciais).

### 1.3 Lendo DrawCall vs Batches

- Geralmente **DrawCall ≥ Batches**; as duas bases de medida diferem (Batch fica mais perto do resultado pós-merge).
- **Regra de decisão chave: sob pipeline SRP, DrawCalls na casa de centenas ou até perto de mil, mas Batches em apenas duzentos e poucos e o tempo de render não alto → não persiga DC isoladamente.** Batches poucos significam menos state switches; o que o CPU realmente paga é o custo de switch e submission, não a contagem de DC em si.
- Contagens de submission a nível de driver (glDrawElements etc.) ≠ Batches — bases diferentes, não compare diretamente.
- **A estatística Triangle conta triângulos renderizados no frame atual**, não a contagem de modelos da cena: shaders multipass ou duas câmeras renderizando a mesma cena contam em dobro.
- Em cenas UGUI, leia o pico de Canvas.RenderSubBatch diretamente como contagem de submission de UI (medição mobile já viu centenas de submissions correspondendo a vários ms; em algumas versões o marker se chama CanvasBatchIntermediateRenderer.RenderSubBatch, mesma família).
- Âncora do lado culling: no drill-down do Camera.Render, share de Culling de 10%–20% é zona saudável; acima de 20% pede atenção.

### 1.4 Ordens de magnitude de referência (re-verificar no device-alvo)

| Métrica | Valor de referência |
|---|---|
| Faixa principal de DrawCall (low-end) | 0–150 (0–200 na base de cena total) |
| Pico de triângulos de cena | < 100k |
| Triângulos por skinned mesh | < 1500 tris |
| Tempo de render de partículas (Update + Draw) | < 3ms; pico de particle systems Playing ≤ 50 (base Active, devices de memória baixa) |
| Zona saudável de DC de UI (tela principal) | 20–30 |

### 1.5 Seleção do sistema de culling (após o drill-down do segmento de culling)

Quando o share de Culling passa o orçamento ou o volume de submission está inflado, escolha a rota pela família completa de algoritmos:

| Algoritmo | Estágio | Pontos e custos |
|---|---|---|
| Frustum culling | Aplicação | Teste de interseção de volumes contenedores; um dos meios mais eficazes, universalmente ligado |
| Distance culling | Aplicação | Cutuca direto por distância objeto-câmera; precisa de tuning por cena; serve para cenas com muita vegetação instanciada |
| Occluder culling por software | Aplicação | O CPU constrói um Z-Buffer de baixa resolução, desenha o grande ocluder e consulta bounding boxes dos objetos pequenos; precisa de ocluders designados pela arte, custa CPU, sem GPU stall — use quando a cena tem grandes ocluders |
| Occlusion Query (hardware) | Depth test → aplicação | Renderiza bounding boxes/proxies e lê a contagem de Samples; **a leitura volta por PCIe, lento — a solução universal = ler o resultado do frame anterior para decidir a visibilidade do frame atual** (bounding boxes conservadoras, erros de julgamento de pouco impacto) — cenas de escala média |
| Culling próprio / PVS | Aplicação | Mundos grandes pré-computam visibilidade por célula; combine com streaming de chunks |

- **Shadow casters são uma conta de culling oculta**: triângulos dos casters × resolução do Shadowmap são os dois grandes multiplicadores de sombra (§6) — em cenas grandes cheque o corte de shadow casters antes do culling do render principal.
- **A tensão entre batching e culling**: após merge manual de meshes enormes, o culling de CPU trabalha no bounding box do Renderer inteiro — qualquer interseção manda todos os dados para o front-end da GPU; mantenha a granularidade dividida para o culling funcionar e deixe o batching para SRP Batcher / Instancing (§2.5 é o contra-exemplo que confirma).
- **Interfaces do tipo CullingGroup** pagam linearmente por instância (~2ms para 4000 instâncias, base de device mid-range); objetos com muita troca de visibilidade devem preferi-lo a SetActive individual.

### 1.6 Impostors

O culling resolve "o que não desenhar"; o impostor resolve "trocar por algo mais barato de desenhar": substitua modelos completos distantes ou em grande volume por direction textures pré-baked, quads billboard ou point clouds (impostores/billboards), esmagando o custo de submission de vértices e de PS. Casos típicos: longe alcance de vegetação/grama/pedras e objetos "inúmeros, repetidos, mas interleaved" (o cenário do contra-exemplo de Instancing, §2.5 confirma). Custos e limites: as textures do impostor ocupam memória, o switch de direção com mudança de ângulo pode dar salto, luz e sombra perdem qualidade — outra rota de LOD de longe alcance; na seleção, pese por tier de distância-alvo e tolerância de qualidade, com validação no device.

## 2. Trade-offs de Batching e Instancing

### 2.1 Tabela de seleção dos quatro métodos

| Método | Condições de batch | Vantagens | Desvantagens / limites |
|---|---|---|---|
| Static batching | Meshes diferentes + **mesmo material** (Static ligado → mergeia num mesh combinado, cada um como SubMesh) | Poupaa vertex binding e transferência de geometria, elimina switches adjacentes de mesmo material | Merge offline inclui vértices duplicados → pacote e memória maiores; merge runtime tem pico curto de CPU; faces com lightmap não batcheiam classicamente (lightmapIndex ocupa UV2) |
| SRP Batcher | Meshes diferentes + **mesmo shader e mesmo variant** (ignora diferenças de propriedades do material) | Zero CPU write dentro do Batch; dados de material residem na VRAM sem re-upload | Overhead fixo de CBuffer na VRAM; não suporta MaterialPropertyBlock; só Mesh/SkinnedMeshRenderer; armadilha de silent failure no device (§2.4) |
| GPU Instancing | **Mesmo mesh + mesmo material**, grande volume repetido | Batch e economia de submission por objeto; diferenças por objeto via CBuffer/Instanced data | **Pode ser prejuízo líquido** (§2.5); quebrado fácil por interleaving; shaders multipass exigem código de instancing em cada pass |
| Dynamic batching | Meshes pequenos, vértices < 65536 | Zero configuração | O menos recomendado no pipeline novo; não suporta skinned meshes; o mesh mergeado é liberado após ir à VRAM (os originais seguem residentes) |

**Estratégia combinada (experiência em projetos URP)**: SRP Batcher como principal (excluindo falhas de batch por shader não suportado ou interleaving), auxiliado por static batching runtime (objetos pequenos concentrados e não repetidos) + GPU Instancing (modelos repetidos em volume). UI e partículas seguem seus próprios paths de batch e precisam de análise separada. Com dupla compatibilidade, SRP primeiro; MaterialPropertyBlock quebra o SRP — esses objetos caem para Instancing. Os dois combinam: cena 3D via SRP + objetos repetidos via Instancing.

### 2.2 Princípio do SRP Batcher

No pipeline tradicional, cada Draw repete muita preparação de dados de material (quanto mais materiais, mais pesado o CPU Setup). O SRP Batcher persiste os dados de material na VRAM e só re-uploa quando o conteúdo muda; propriedades built-in seguem um path de coleta rápida dedicado. No frame capture aparecem três cbuffers:

- cbuffer0 = variáveis globais do shader (refresh uma vez por frame);
- cbuffer1 = UnityPerDraw (buffer circular de tamanho fixo reusado, só o ponteiro de intervalo muda);
- cbuffer2 = UnityPerMaterial (idêntico e imutável para o mesmo material).

Com ele ligado, o número de eventos Draw pode cair quase pela metade, e objetos únicos também seguem draw instanciado. Contraparte empírica: **para otimizar submission de CPU, vigie "Set/Map/Upload repetidos", não o número de chamadas de API** — otimizações que eliminam chamadas redundantes podem quase não subir FPS, enquanto otimizações de buffer upload entregam ganho notável.

### 2.3 Checklist de quebradores de batch (quando não batcheia, cheque item a item)

1. **Posições interleaved** de objetos com materiais diferentes: a ordem de interleave rasga N Batches em N~2N.
2. **Cull state diferente** (qualquer diferença entre Off/Back/Front quebra): unifique o Cull; transparentes são difíceis de forçar por necessidade de sorting.
3. **unity_LightmapST diferente**: fix = static batching (unifica após UVs irem a world space) ou GPU Instancing (entrada no CBuffer batcheia).
4. **Lightmap index diferente**: não batcheia classicamente, exceto SRP Batcher.
5. **Keywords residuais no material** (bug do engine deixando keywords excedentes serializadas): após limpeza, medições mobile mostraram diferença de ~20% no custo de render CPU.
6. **Uniforms declarados no CBuffer mas ausentes no Properties**: SRP falha silenciosamente no device GLES enquanto o Editor mostra compatível (§2.4).
7. **MaterialPropertyBlock**: quebra o SRP direto.
8. **RenderQueues não adjacentes**: batches não adjacentes precisam de queues adjacentes para merge.
9. **Shaders multipass**: GPU Instancing exige código de instancing em todo pass.
10. Particle systems: sob SRP só o modo Mesh suporta instancing, com payoff limitado.

### 2.4 SRP: device vs Editor (armadilhas que só aparecem no hardware)

- Em devices GLES, um shader com Uniform "declarado no CBuffer mas ausente no Properties" → SRP Batcher falha silenciosamente enquanto o Editor mostra Compatible. Detecção: compare declarações do CBuffer com as listas de Properties shader por shader.
- Feature Blocks de SRP custom devem ser declarados alinhados aos offsets atribuídos pela Unity, senão cbuffer overlap embaralha dados.
- Comportamento por versão de engine, verifique contra a versão-alvo: regras de compatibilidade do SRP Batcher e comportamento no device mudam visivelmente entre versões.

### 2.5 Instancing Pode Ser Prejuízo Líquido (checklist pré-decisão)

O padrão medido em mobile, após switchar um lote de objetos instanciados para GPU Instancing:

- Poucos vértices (dezenas): submission de CPU cai ~metade, GPU Present sobe pouco, ganho líquido positivo;
- Muitos vértices (milhares): submission de CPU ainda cai, mas **GPU Present quase dobra e o framerate cai**.

Por quê: Instancing transfere o custo de submission por objeto para o processamento de vértices da GPU, e submeter dados por instância em bloco enfraquece a localidade espacial de que o culling fino depende. **Lição: confirme headroom no lado GPU antes de adotar Instancing; não mova ganhos entre problemas CPU-bound e GPU-bound.** A versão via CommandBuffer poupa ainda mais Update e GC.

Contra-exemplo relacionado — "menos DC ≠ GPU mais rápida": após merge manual de meshes pequenos de várias regiões num mesh enorme, o culling de CPU trabalha no bounding box do Renderer inteiro, qualquer interseção manda todos os dados para o front-end da GPU, e o custo de processamento e transferência de vértices já foi pago. **Fix: mantenha a granularidade dividida para a localidade espacial fazer o culling de CPU funcionar, e deixe o batching para Static Batching / GPU Instancing / SRP Batcher.**

### 2.6 Batching forçado via RenderQueue vs Early-Z

Ajustar RenderQueue para forçar opaques contíguos melhora o batching, mas o engine desenha opaques near-to-far por default para alimentar o Early-Z; **com a ordenação forçada quebrando o Early-Z, devices low-end (sem culling de hardware) passam toda a pressão de Overdraw para a GPU**. Pese "ganho de Batch de CPU vs pressão de fill rate de GPU". A ordem recomendada segue Opaque → AlphaTest → Transparent; opaques e AlphaTest interleaved disparam stalls de writeback de profundidade.

### 2.7 Static Batching e o Trade-off de Memória

- Static ligado → VBO grande + DC baixo; desligado → VBO baixo + DC alto. **Regra de dedo: com DC já baixo (~50 ou torno disso), trocar um pouco de DC por VBO é razoável, cortando banda e memória.**
- Vértices do mesh mergeado > 65535 → o engine troca para índices 32-bit; divida meshes proativamente.
- Nunca **combine meshes com atributos de vértice diferentes** — os atributos são preenchidos um contra o outro e desperdiçados; merge de modelos com Submeshes exige reespecificar triangles por CombineInstance.
- Load de AssetBundle pode perder o Static flag (bug do engine em múltiplas versões): use objetos via prefab ou chame a API de static batching manualmente após o load.
- Muitos objetos pequenos interleaved quebrando batches sem forma de reordenar: troque para material Texture2DArray unificando os múltiplos materiais; semi-transparentes interleaved quebrando o SRP: separe queues de material / mergeie materiais / degrade a distância longa para frame sequences.

## 3. Custo no Lado GPU: Fill Rate, Overdraw, Transparência e Pós-Processamento

### 3.1 Fill Rate e Overdraw

Fill rate = total de pixels sombreados (ou blendeados) por frame, determinado por "resolução × vezes que cada pixel é sombreado repetidamente". Overdraw não tem fórmula de medição consensual (a base comum é Σ pixels desenhados / Σ pixels de tela, facilmente distorcida por frames de share alto); **o valor está em ranking e comparação antes/depois dentro de uma base de medida consistente de uma única tool**.

Linhas de referência empíricas (re-verificar):

| Métrica | Valor de referência |
|---|---|
| Multiplicador médio de fill | > 3 pede atenção (relaxe para 4 com skybox) |
| Overdraw de frame de pico | > 5, leve a sério |
| Overdraw de partículas (mid/low-end) | ≤ 5 |

Rotina de troubleshooting: gráfico de Overdraw + screenshot do mesmo frame, caçando fontes "grandes em área, com camadas demais". Três eixos de cortar Overdraw: menos partículas e menos na tela, desligar Update de partículas offscreen/distantes, reduzir cobertura de tela (efeitos fullscreen menores, octógono em vez de quad, billboards multi-camada bakeados offline em frame sequences).

### 3.2 Camadas Transparentes

Alpha Blend não escreve profundidade → sem stall de pipeline mas todo o Overdraw de camadas empilhadas permanece, além de sorting por distância e blend por camada. Contagem de camadas transparentes é o primeiro amplificador de fill rate:

- Controle quantas camadas transparentes ficam visíveis simultaneamente (efeitos, glows de UI, água, vegetação semi-transparente);
- Converta semi-transparente em opaco onde der (vegetação o mais opaca possível + shapes que se encaixam);
- Alpha Test escreve profundidade mas "se renderiza espera o PS terminar" — GPUs antigas matam o Early-Z direto, GPUs modernas testam cedo e escrevem depois. Qual é mais rápido, case by case.
- **Downscaling de efeitos (renderizar transparentes em meia/baixa resolução)**: renderize a camada de efeito num RT de baixa resolução separado e resample para compor (comece em 1/2 ou 1/4), o custo de fill cai quadraticamente com a área, e o visual soft/borrado é quase sem perda para efeitos; mesma ideia do downsample de Bloom em §3.3. Custos: um Blit extra e banda de ida-e-volta do RT (conte, §3.3/§4), e efeitos de borda dura ou alto detalhe ficam macios — efeitos soft de área grande ganham muito; de borda dura, compare qualidade no device.

### 3.3 Pós-Processamento

- **Custo mobile do OnRenderImage**: mesmo um único Graphics.Blit derruba frames mensuravelmente. Alternativa: atribua um RenderTexture à câmera no OnPreRender e faça pós-processamento no OnPostRender — mesmos visuais, medido a recuperar a maior parte do framerate (mais óbvio em mid/low-end). Premissa = sem HDR (Gamma space com efeitos HDR pode regredir); os dois não se misturam numa câmera só.
- **Múltiplos efeitos precisam ser unificados**: vários Blits independentes com idas-e-voltas próprias é incidente de performance — consolide num Blit/shader único com keywords ligando efeitos. Cacheie os material property IDs usados por frame; não use chaves string.
- **Parâmetros sensíveis a performance**: custo de DOF é ditado pelo tamanho do blur (mínimo no mobile; Bokeh custa muito mais que Gaussian; para escurecer bordas, use Vignette em vez de DOF); Bloom com Quality e ScreenPercentage reduzidos é mais equilibrado que desligar, comece o downsample em 1/4 ou 1/8 de resolução; SSR pós-processado é basicamente impróprio para mobile.
- **Bloom local**: glow só nos efeitos — blur da região brilhante num RT de 1/4–1/8 da aresta direto (não downsample da resolução cheia), banda pode cair 75%–94% (figura da fonte, re-verifique no device); desligue filtragem anisotrópica/trilinear na texture do glow.
- **Tempo alto de Clear = sintoma de abuso de pós-processamento**: mais efeitos por frame significam mais buffers alocados. Separe frequentes vs ocasionais primeiro, depois bissecte com "todos off, ligue um por um".
- **Mistura de depth texture**: samplear _CameraDepthTexture num shader dispara o depth render daquela câmera e pode dobrar DrawCalls; em cenas multi-câmera prefira a cadeia "cor do RT da câmera posterior contra a profundidade da anterior".

### 3.4 RenderScale, Resolução Dinâmica e Upscaling

RenderScale **multiplica** com a resolução-alvo — o master switch mais direto de fill rate. Resolução dinâmica depende por baixo dos panos de platform Memory Aliasing (Vulkan/DX12; GLES não tem API de memória de baixo nível e degrada para scaling por software), com premissa de GPU-bound. Pós-processamento multi-pass em cadeia cria facilmente bottleneck de banda (medido em 20%+ do bandwidth total da GPU) — baixar RenderScale e cortar passes de pós devem andar juntos.

O fill rate economizado pela resolução menor pode ser recomprado com **super-resolution / upscaling**: renderize abaixo da resolução de output e reconstrua espacial ou temporalmente de volta à resolução-alvo (reconstrução espacial tipo FSR/NIS, temporal tipo SGSR/TAAU; a Unity tem SGSR entre outras). A reconstrução temporal depende de jitter de câmera + frames de histórico e geralmente supera a espacial, mas interage com TAA/MSAA e nitidez de UI; o pass de reconstrução em si carrega Blit de resample e banda de history RT que precisam de contabilização (ver as notas de readback em §3). A rota de corte de resolução e o upscaling são duas faces da mesma variável — contabilize juntos; valide no device-alvo.

## 4. Arquitetura de GPU Mobile e Banda

### 4.1 Três Arquiteturas e a Motivação da Evolução: Banda é Potência

O principal assassino das GPUs mobile não é compute mas **banda — banda converte direto em potência e calor** (regra de dedo: 10GB/s ≈ 1000mW, potencialmente 20%+ da potência total do device). Três arquiteturas existem por causa da banda:

- **IMR (mainstream desktop)**: throughput a qualquer custo; o framebuffer fullscreen é lido e escrito muitas vezes, pesado em banda;
- **TBR (mainstream mobile)**: fatia a tela em tiles (mainstream 32×32); Depth/Blend dentro do tile acontece todo on-chip — por isso o MSAA é barato;
- **TBDR**: adiciona um pass deferido (binning) sobre o TBR, adiando o shading de pixel até a visibilidade ser conhecida, matando ainda mais Overdraw.

**Duas armadilhas do TBR**: dados de vértice + listas de primitivas aterrissam na VRAM e são relidos → banda significativa com contagens de vértice enormes (a raiz do custo de tessellation/geometry shading no mobile); triângulos grandes atravessando muitos tiles são rasterizados repetidamente.

### 4.2 Culling de Hardware por Vendor: HSR / FPK / LRZ

- **HSR (família PowerVR)**: rendering imediato por pixel, mantendo mapeamento "pixel → primitiva" num Tag Buffer; ordem de draw irrelevante, Overdraw teoricamente zero.
- **FPK (família ARM Mali)**: culling de pixel forward-looking por quad (2×2) com dedup por depth FIFO (~128 entradas); **depende de Early-Z** — Early-Z desligado desliga o FPK; sem efeito em transparentes.
- **LRZ (família Qualcomm Adreno)**: culling de primitivas com Z-Buffer de baixa resolução no estágio de binning.

### 4.3 Quando HSR/FPK Falham — Não Dependa do Culling de Hardware

- **Flushes por capacidade cheia**: quando o Tag Buffer / depth FIFO não segura as relações de oclusão atuais, faz flush proativo e perde oclusão incrementalmente → Overdraw volta a subir. **Cenas com triângulos especialmente muitos são onde o TBDR é mais fraco.**
- Verificando HSR no device: empilhe quads opacos fullscreen frente à câmera (mais longe = RenderQueue menor) e observe se o framerate cai com a contagem de camadas — devices com HSR aguentam muitas camadas a framerate cheio; sem HSR, duas camadas já caem visivelmente. Low-end não garante ter → **grandes terrains ainda devem empurrar o RenderQueue para trás, deixando o Early-Z valer no low-end**; quando sorting estrito conflita com batching, pese por projeto.
- **Conclusão: HSR/FPK são "cumpra-bravo"; controle de complexidade de cena (tris, Overdraw, culling) continua sendo a raiz.** nem os próprios vendors recomendam depender tanto assim do culling de hardware (FPK depende de Early-Z e pede arquitetura mais nova; a doc oficial da Adreno ainda recomenda ordenação front-to-back).

### 4.4 Early-Z e Ordem de Renderização

- Depth test adiantado para antes do PS; quem não passa não executa PS. **Escrever profundidade no PS o desliga**; hardware antigo sem suporte na verdade regredisce.
- Ordem recomendada: **Opaque → AlphaTest → Transparent**; AlphaTest espera o PS terminar para saber se renderiza — GPUs antigas matam o Early-Z direto, GPUs modernas podem "testar cedo sem escrever, escrever após o PS", ao custo de bloquear primitivas posteriores no mesmo pixel.
- O caminho certo do deferred no mobile poupanado de banda: Vulkan com SubPasses dentro de RenderPass + InputAttachment mantendo o GBuffer on-chip e um único writeback; Metal com storage Memoryless + storeAction=Don'tCare como equivalente.

## 5. Leitura de Métricas de GPU

> Como obtê-las: Clocks, banda e Cycles são hardware counters de GPU que **o Unity Profiler não entrega** — precisam de tools de frame capture/tracing do vendor de GPU ou interfaces de counters da plataforma; a disponibilidade depende de device/driver — confirme no device-alvo que os counters correspondentes são legíveis antes de negociar a leitura.

### 5.1 Orçamento Quantitativo de Clocks

- **Clocks = o trabalho de GPU para renderizar uma imagem**, independente do framerate (se o conteúdo da imagem não muda, não muda).
- **Fórmula de decisão: Clocks por frame × framerate-alvo > frequência máxima da GPU do device → o framerate certamente não bate.**
- Para evitar throttling térmico na faixa de alta frequência, **regra de dedo: mantenha Clocks dentro de 80% da frequência máxima**. Alvo de otimização = baixar Clocks até "segurar exatamente o framerate-alvo".
- **Exemplo de orçamento 120fps**: com GPU máxima do device em 902MHz, 902÷120 ≈ 7,5M cycles/frame, ×80% ≈ **6M cycles/frame** de linha de orçamento. Mesmo método para 60fps/30fps.

### 5.2 Drill em Duas Dimensões: Primitivas e Fragmentos

- **Total de primitivas** ≈ total de triângulos submetidos pelo engine; **primitivas visíveis** = triangles de fato sombreados após o clip no lado GPU.
- **Share de primitivas visíveis, empiricamente ≥50%** (na maioria dos modelos ~metade das faces é culled por orientação). Share muito baixo = modelos de área grande (terrain/prédios) sem split adequado — poucos triângulos entram no frustum mas todos os dados seguem submetidos ao front-end da GPU. **Processamento excessivo de primitivas bate direto em banda e energia; culling deve terminar o mais no lado do programa possível.**
- **Fragment Shaded = total de execuções de Fragment Shader por frame**; converta em "números de tela" pela resolução de render: medido em mobile 35M–50M ≈ 14–20 fullscreen — acima disso é zona de alta pressão de fill rate; localize junto com o gráfico de Overdraw.

### 5.3 Métricas de Banda

- **Banda não bate no framerate diretamente, mas bate forte em energia e calor**; bottlenecks de banda variam por modelo de GPU, sem threshold universal.
- **Parâmetros de coleta diferem por vendor → métricas de banda só comparam verticalmente no mesmo device** (antes/depois da otimização). Comparação horizontal entre devices não vale.
- Sequência de troubleshooting para banda alta: **payoff de Mipmap > compressão de textura** (cheque primeiro se o Mipmap está ativo: share de sampling de Non-Base Level muito baixo = todo sampling bate no Mip0) → resolução e formato dos RTs como principais suspeitos → desligue item por item para verificar.
- Reserva empírica: **alvo de 30fps deve conseguir renderizar 40 (reservar 35% de performance)** para o alvo sobreviver ao throttling térmico.
- Sete componentes da banda de write da GPU: MRT, formatos HDR, writes de RT grandes, Clear por frame, Pre-Z redundante, writes em bloco de ComputeShader, multi-câmera.

### 5.4 Recursos de Rendering e Utilização

- A análise de renderizable resources escava recursos "sempre em memória mas nunca usados em rendering" (renderers invisíveis, más estratégias de packing/load).
- Acoplamento térmico: os chips de CPU e GPU são próximos — **carga alta de CPU também puxa o calor da GPU** — julgar calor de GPU junto com a carga de CPU.
- Teto convencional de RT: **resolução 1920×1080, ~2M pixels, 32-bit**. Acima disso é ladrão de banda.

### 5.5 Shader Cycles: Quatro Subdivisões

Divida o total de Cycles em **Arithmetic / Interpolator / LoadStore / Texture** para localizar rápido a unidade bottleneck. Suspeitos de alta complexidade: pós-processamento, grandes terrains, corpos d'água, modelos de personagem de alta precisão, efeitos de partículas. Direções de tratamento: Texture/LoadStore altos → reduzir precisão, menos samples, considerar meia precisão; Arithmetic alto → simplificar instruções e branches; Interpolator alto → menos varyings de saída. Re-meça na mesma base após o fix.

## 6. Custo de Sombras e Iluminação

### 6.1 Composição do Custo

- **Shadowmap em dois estágios**: render de profundidade em light space (casters × resolução do Shadowmap × contagem de cascatas) → no render principal, transforma para light space e compara profundidade (custo de sample × cobertura do receptor × taps de PCF). Sombra ≈ um "re-render da cena" escondido. Triângulos dos casters e resolução do Shadowmap são os dois grandes multiplicadores.
- **Cascatas (CSM)**: mais cascatas = mais precisão, com DrawCall e memória de Shadowmap crescendo multiplicativamente. Prática comum: divisão exponencial + blend manual de proporções. **Stabilize CSM** (AABB de light space sob rotação calculada da bounding sphere do frustum) vem ligado por default; o custo é alcance efetivo menor e precisão levemente reduzida. **Caching de CSM** — bajar a frequência de update das cascatas distantes (primeiras várias todo frame, últimas várias em turnos) amortiza o custo significativamente.
- **Sombras soft**: PCF expande o range com distribuição Poisson pré-computada + ruído rotativo por pixel (sampling em grid tem um defeito de banding). PCSS alarga a penumbra com a distância, com muitos samples instáveis — pouco uso em games.
- **Experiência de seleção (conclusão de comparação horizontal em devices mobile)**: Close Fit (alta resolução, leve jitter) tem boa qualidade mas CPU visivelmente alta e instável; **baixa resolução + 1 blur (Shadowmap 512² + dois gaussians num RT de baixa resolução) já atinge a expectativa da arte — o sweet spot**. Subir a resolução do Shadowmap isoladamente quase não significa nada. Blur é essencialmente um Blit a mais — conte na banda.
- **Shadowmaps filtráveis (VSM/ESM etc.)**: sombras soft carregam custo fixo no estágio de blur, cenas de sombra hard regredem, com leaks e limites de overflow numérico — no mobile não se recomenda como substituto do PCF; sombras bakeadas estáticas podem tentar blur pré-processado.

### 6.2 Bias e Precisão

- Três esquemas: Constant Bias (resíduo de erro em faces inclinadas); Slope Scaled (diverge quando θ→90°, clamp obrigatório); Normal Offset (offset ao longo da normal, sem divergência). A Unity usa na prática Constant + NormalOffset.
- Bias grande demais → Peter Panning (vazamento de luz). Premissas = modelos fechados, frente/verso corretos, evitar objetos finos.
- Pack de profundidade em RGBA usa 255, não 256 (precisão pior e comportamento de hardware inconsistente).

### 6.3 Soluções Baratas no Mobile

- **Espectro de técnicas de sombra**: quad de blob shadow (custo-benefício altíssimo) → projeção plana → projeção via Shadow Atlas (reusável frame a frame quando luz e casters não mudam) → Shadowmap. Cenas estáticas: prefira bake no Lightmap primeiro.
- **Sombra realtime via Projector + RT** (amplo em mobile games): RT em formato **R8** (2048² são só 4MB), AA off, Clamp, sem DepthBuffer; CommandBuffer.DrawRenderer dá batches melhores que SetReplacementShader; cutuque casters por frustum + visibilidade, duas condições.
- **PerObject/Modulated Shadow**: um Shadowmap pequeno por personagem cobrindo auto-sombra + projeção no chão ao mesmo tempo, blend DstColor Zero. Contras: tint multiplicativo não é oclusão real e tem erro, sobreposição de cópias erra, artefatos em ângulos específicos.
- **Contact Shadow**: raymarching de curta distância em screen space (0.1–0.5m) complementando a precisão de CSM de curta distância (a precisão de Shadowmap não serve para auto-sombra de folhas finas/fios de cabelo).
- Recepção de sombra em semi-transparentes: Transparent pula o path de sombra → shader próprio sampleia o Shadowmap e força o cálculo — **sombras ficam mais escuras onde se sobrepõem**.
- Culling de shadow casters: conteúdo desenhado via ComputeShader/GPU Instancing (árvores/grama) não tem caster culling coberto pelo engine — construa clipping próprio de AABB em light space (cuidado com o caso "corpo fora do frustum mas projeção cai dentro dele").

### 6.4 Lado da Iluminação

- Custo de iluminação per-pixel ≈ contagem de lights × cobertura de tela × samples; muitas lights use Forward+ / clusters, ou degrade para per-vertex.
- Rota bakeada: Stationary/Mixed bakes sombra estática e luz indireta no Lightmap/Shadowmask, e o dinâmico desenha só a diferença. Sobreposição de múltiplos tipos de sombra → bake no Shadowmask primeiro, sobreponha o dinâmico depois.
- Aplicabilidade de PBR: PBR só para protagonista/NPCs costuma ser aceitável (pouca cobertura de tela, pouca permanência). **PBR em objetos de área grande como terrain: cuidado no low-end.** Tiers low-spec podem degradar wholesale para Blinn-Phong.

## 7. Checklist de Armadilhas Comuns

**Armadilhas de medição**

1. No build de renderização multithread, o main thread só mostra o RenderLoop Job e o tempo real de submission fica oculto — **QA/locação use o build não-multithread**.
2. BuildBatch alto pode ser desalinhamento estatístico de "esperando o Present do frame anterior", não submission lento deste frame.
3. WaitForPresent discreto ≠ GPU ociosa. Deep Profiler infla. Dados de memória/rendering do Editor ≠ device.
4. A estatística Triangle é a de triângulos renderizados no frame atual; multipass/câmeras duplas dobram — não bate com o DCC? cheque aqui primeiro.

**Batching e instancing**

5. Silent failure do SRP Batcher no device: Uniform declarado no CBuffer mas ausente no Properties (especificidade GLES; o Editor mostra compatible).
6. Keywords excedentes residuais em material serializado cortando batching; após limpeza, custo com ~20% de diferença.
7. MaterialPropertyBlock cortando o SRP; esquecendo código de instancing num dos passes de shader multipass; AssetBundle load perdendo o Static flag.
8. Instancing com prejuízo líquido: CPU cai, GPU Present sobe, framerate cai — cenas de muitos vértices confirmem headroom no lado GPU primeiro.
9. Batching forçado ajustando RenderQueue quebrando o Early-Z, transferindo Overdraw do low-end para a GPU; merge manual de mesh enorme quebrando a localidade espacial e desligando o culling de CPU.

**Lado GPU**

10. Samplear _CameraDepthTexture num shader dispara re-render de profundidade e dobra DrawCalls.
11. R11G11B10 não tem canal alpha → a cadeia de pós perde alpha. Pós multi-pass em cadeia come banda.
12. Métricas de banda não comparam horizontalmente entre devices — só vertical no mesmo. Mipmap inativo (todo sampling no Mip0) é ladrão de banda disfarçado.
13. Dependência de culling de hardware HSR/FPK: flush por capacidade cheia, Early-Z desligado mata, transparentes não valem — controle de complexidade de cena continua a raiz.
14. CommandBuffer nem sempre é mais rápido: copyback de Blit pode disparar o Present, RT thrashing é caso a caso — valide item por item no device.

**Regras gerais de decisão**

15. DC grande, Batches pequenos, tempo medíocre → não persiga DC.
16. Share de primitivas visíveis < 50% → spliteie modelos grandes para manter granularidade de culling.
17. Antes de otimizar, localize o segmento (culling/submission/espera/custo fixo) e o lado (CPU/GPU). Segmento de espera alto → primeiro as métricas de GPU.
18. Todos os thresholds são referências: rode o "método de desligar item por item" uma vez no device-alvo e estabeleça seu próprio baseline.
