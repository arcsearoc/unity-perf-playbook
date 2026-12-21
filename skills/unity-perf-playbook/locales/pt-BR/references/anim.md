# Playbook de Otimização de Animação

> Playbook agnóstico de engine. Todos os números são valores de referência empíricos; re-valida nos dispositivos alvo antes de confiar neles.
> Este arquivo cobre apenas mecanismos, regras de decisão e padrões de otimização; os passos concretos de investigação seguem a toolchain do projeto.

## 1. Composição do Custo de Animação

### 1.1 Decomposição por tipo de custo (veja para qual etapa o dinheiro vai)

O custo de animação CPU/GPU por frame se divide em pelo menos seis etapas, cada uma mapeando para uma entrada diferente do Profiler — emparelhe-as antes de investigar:

| Etapa | Conteúdos | Características de custo |
|---|---|---|
| Amostragem/avaliação | Amostragem das curvas do clip no tempo, avaliação da state machine, blending de layers | Correlaciona com contagem de clips, ossos, layers, Animators; Mecanim pode ser multithreaded |
| Rebinding | Animator.Initialize / RebuildInternalState: carregamento de clips + criação da estrutura interna | Spike one-off no Instantiate / SetActive; instanciação frequente amplifica em custo sostenido |
| Skinning | SkinnedMeshRenderer transformando vértices pelas matrizes dos ossos | Custo ≈ triângulos do skinned-mesh × contagem de ossos — o pesado de CPU nas cenas de "muitos personagens" |
| Constraints | Constraints pai-filho, solving de Aim/Constraint | Um solve de matriz por constraint; escala linear com a contagem de cadeias |
| IK | Solving de IK de pés/mãos | Contagem de personagens × contagem de cadeias de IK; personagens off-screen pagam integralmente salvo culling |
| Culling | Culling de visibilidade do Animator (Cull Update Transforms / Cull Completely) | A política de culling decide se os personagens off-screen continuam avaliando/skinneando |

Os dois sistemas de animação aparecem listados separadamente no Profiler: `Animator.Update` (Mecanim) e `Animation.Update` (Legacy) são módulos diferentes — confirme qual o projeto usa antes de atribuir custo.

### 1.2 O que ler e o que conta como estouro de orçamento

- **Quatro leituras centrais do módulo de animação** (convenção de Profiler de device / relatório de performance): peak de contagem de clips de animação, Animator.Update CPU média, Animation.Update CPU média, MeshSkinning.Update CPU média.
- **Leia os thresholds pelo main-range, não pela média**: pegue os valores do main-range 5%–95%; a referência empírica é a média do main-range de CPU de cada leitura < 3ms. Uma média normal não significa ausência de problema — a cauda longa se achata na média.
- **Responsabilidade do custo de skinning**: MeshSkinning.Update é dirigido por triângulos × contagem de ossos; a contagem de ossos afeta principalmente o ProcessAnimationsJob, enquanto o Optimize Game Object (OGO) afeta a etapa de dirty-object/write-back — não há correlação necessária entre os dois; a medição no device é a autoridade, não infira todo o custo de animação pela contagem de ossos.
- Avisos do tipo "skinned meshes demais" afetam principalmente MeshSkinning.Update e Animator.Update; se a fatia de CPU da página de animação não está alta, não se preocupe.

### 1.3 Métricas de memória de AnimationClip (não pegue a régua errada)

| Leitura | Significado | Conclusão |
|---|---|---|
| FileSize | Tamanho do arquivo em disco | Irrelevante em runtime |
| MemorySize (Profiler) | Leitura de memória em runtime | Sob Editor inclui serialização + arquivo original, duas cópias — **não confiável**; no device aproxima o BlobSize |
| BlobSize (Inspector Size) | Tamanho binário desserializado | **A referência confiável de memória no device** |

Regra: re-meça no device antes de tirar qualquer conclusão de memória de animação; sob Editor, leia o tamanho exibido no Inspector para o footprint no device.

**Mecanismo de compressão de memória**: a compressão de animação essencialmente zera valores próximos demais de zero, transformando curvas em curvas constantes — não é meramente reduzir casas decimais. Portanto:

- A compressão genérica de animação se paga claramente; a info de animação Humanoid já vive no espaço de Muscle (já aparado, poucos valores quase-zero), então reduzir precisão rende pouco — para encolher mais, suba o Error da compressão.
- Referência empírica: redução de keyframes + compressão de precisão em animação importada de FBX economiza ~80%–90% de memória; processamento pós-importação por cima da melhor compressão do engine (remover curvas de scale, truncar precisão de float) economiza mais ~40%. AnimationClips construídos à mão já são pequenos — pule.
- O erro de compressão de rotação é em graus; o erro de compressão de Position/Scale é percentual de desvio, nominalmente 1–100 mas pode ser maior na prática e ainda funcionar. Critério de ajuste: o menor tamanho com desvio visualmente aceitável.

### 1.4 Mecânica de carregamento e empacotamento

- Carregamento de asset do Unity = desserialização; o arquivo de serialização do AnimationClip FBX já contém os dados de curva e carrega direto; **.anim standalone não guarda dados de curva e aponta para o arquivo de origem**, passando por parsing do arquivo de origem + conversão de formato no load.
- Consequência (referência empírica): sob serialização em texto, o load de .anim standalone pode custar 50×+ o caso embutido no FBX (pior se editado e salvo), ~2–3× sob binary. Prejudica principalmente o play mode do Editor; impacto limitado após o packing.
- Destruir um AnimatorController não libera os Clips que ele referencia — precisa de contagens de referência zerando + UnloadUnusedAssets.
- Timing de eventos de animação: os eventos disparam depois da avaliação — um Animator instanciado dentro de um callback de evento só avalia no frame seguinte; para efeito no mesmo frame chame `Animator.Update(0)` no novo Animator.

## 2. Skinning e Muitos Personagens Homogêneos: Três Rotas

Todas as rotas partem da mesma fórmula: custo de skinning ≈ triângulos do skinned-mesh × contagem de ossos, mais a multiplicação da hierarquia de Transform por frame e o write-back. A otimização se divide em dois níveis: **nível de patch (otimização de skinning em CPU — faça isto primeiro)** e **nível de arquitetura (mover skinning e avaliação de animação para fora do pipeline regular)**. Todas as três rotas de arquitetura são retrabalhos maiores, não patches mínimos — **proto-tipize e meça antes de decidir**; não desplague de uma vez.

### 2.1 Otimização de skinning em CPU (nível de patch)

| Técnica | Mecanismo | Magnitude de referência |
|---|---|---|
| Otimização de update de Transform | Leituras/escritas globais de Transform (multiplicação recursiva de matrizes locais, sem caminho de cache) podem tomar ~30% do CPU do frame de ossos dinâmicos/skinning; cacheie matrizes locais, reduza multiplicações, una write-backs | Fatia de ~30% já é alvo de otimização |
| Batching de matrizes com SIMD | Calcula em batch os produtos matriz de osso × matriz BindPose com instruções SIMD, substituindo a multiplicação elemento a elemento | Economiza 40%–50% (referência medida no device) |
| Job-ização + dispatch precoce | Move o loop por-osso do LateUpdate do main thread para Worker threads; o script de dispatch usa a ordem de execução para despachar os Jobs o mais cedo possível, maximizando a utilização das worker threads | O custo do main thread pode cair para porcentagem de dígitos únicos da original |
| Baking e compressão | Separar as partes estáticas das cadeias dinâmicas; reduzir contagem de ossos; baixar a influência de ossos por vértice (2 ossos bastam no low-end) | Cai linearmente com triângulos × contagem de ossos |

- Alternativa de vertex-animation: efeitos mínimos de bandeiras/grama/ondulação podem ser baked em meshes de sequência de frames via BakeMesh (memória em troca de compute); o bake demora então faça durante o loading; unidades de centenas × poucas centenas de triângulos rodam lisas em dispositivos low-end.

### 2.2 Animação em GPU: três rotas (nível de arquitetura)

| Dimensão | Rota A: texture skinning | Rota B: Instancing + ComputeBuffer | Rota C: deformação DOTS/ECS |
|---|---|---|---|
| Suporte das matrizes de ossos | Matrizes de ossos do frame inteiro escritas numa texture (packing 3×4 economiza bandwidth) | Texture (linhas de osso / colunas de keyframe) | ByteAddressBuffer, parseado pelo Shader |
| Submission | O Shader amostra a texture e skinna | Submission via DrawMeshInstancedIndirect | Submission instanced mista |
| Dados de vértice | Skinned mesh regular | boneIDs + pesos baked em UV2/UV3, só 2 ossos por vértice; ComputeBuffer de dados por-instância na ordem de poucas dezenas de bytes por vértice | No máximo 4 ossos por vértice |
| Barra gráfica | Compatível com GLES 2.0 | Instancing em GLES 3.x | **SM5 obrigatório** |
| Batching e escala | Contorna o teto de contagem de ossos do uniform-array; Android mid/low-end 2600 tris / 24 ossos × 300 personagens supera Mecanim significativamente (medido no device) | Submission instanced; demos chegam a milhares a dezenas de milhares de personagens | 200+ personagens num único Batch |
| Custo | Mais bandwidth/fill de GPU; eventos de animação e blending exigem trabalho custom | Pipeline custom | Sistema de animação inteiro construído do zero (formato de clip, layers, blending) |

Notas de rota:

- **Rota A**: depois de escrever as matrizes de ossos de todos os frames numa texture, personagens diferentes amostram faixas de frames diferentes — o dessincronismo multi-personagem se resolve naturalmente; a última linha da matriz é sempre (0,0,0,1), então a transmissão 3×4 economiza bandwidth. Armadilha: extrair a rotação de um clip — confirme euler vs quaternion; os quaternions de rotação precisam ter norma unitária.
- **Rota B**: índices e pesos de ossos por vértice baked nos canais de UV, dados de instância comprimidos a poucas dezenas de bytes por vértice; draws Indirect de milhares de personagens numa única call.
- **Rota C**: o lado CPU calcula SkinMatrix = (inversa da matriz world do osso raiz × LocalToWorld do osso) × BindPose em Burst Jobs em paralelo, e manda para a GPU; convenção de camadas "tocar só a camada de topo"; Cross Fade via interpolação linear das curvas velha/nova; Additive não implementado; ainda não há um componente Animator DOTS genérico — o sistema inteiro precisa ser construído.

### 2.3 Batching e troca de outfits (problema adjacente)

- Pré-condição do batching de skinned = **ossos compartilhados + material idêntico**; SkinnedMesh não suporta batching static/dynamic — a única saída é reconstruir a mesh.
- Troca de outfits: caseie por nome de osso e depois CombineMeshes para reconstruir o SkinnedMeshRenderer — conte os ganhos de batching somados ao custo de rebuild da mesh.
- Sobrescrever o sharedMesh tem efeito direto (o SkinnedMeshRenderer não tem função de "refresh"), mas dispara um rebuild interno do renderer — analise caso a caso sob uso intenso e de alta frequência.

## 3. State Machines e Blending de Animator

### 3.1 Avaliação com frame-skipping e interpolação de ossos

- Custo de avaliação de animação = amostragem + multiplicação de hierarquia — essencialmente independente da contagem de frames renderizados. Um padrão de otimização em nível de engine (prática madura nos módulos de animação de engines externos): rode a avaliação numa frequência baixa fixa (ex.: 30Hz) e faça o lado de render aplicar **interpolação de frame-skipping via LerpBoneTransforms** nas transformações dos ossos, desacoplando as combinações de quatro estados da state machine da frequência de avaliação — o CPU de avaliação deixa de crescer proporcionalmente com a contagem de frames de render.
- Conclusão transferível: em devices Unity de framerate alto (60/120fps), os ganhos no lado de animação vêm principalmente de skinning/Transform; a avaliação pode ser down-clockada e amortizada; ao construir um framework de animação próprio, projete a frequência de avaliação e a frequência de submission como knobs separados.

### 3.2 Simplificação da state machine = economia de memória + loading dinâmico

- Um Controller gigante carregando todos os Clips: residente em memória, inicialização lenta (Initialize/RebuildInternalState). Padrão de divisão: mantenha só um conjunto pequeno e central de Clips na state machine; Clips de ação periféricos carregam/trocam dinamicamente sob demanda — **simplificar a state machine é em si uma otimização de memória e de inicialização**.

<!-- source: …/articles/85324.md L55–57（NPC masivo）；ECS2.txt L19–45（máquina de estados）；774887-...l-51.md L18（override 50ms）；657042-...l-51.md L11（AddClip timing）；833429-...l-51.md L28（retargeting Humanoid）；735704-...l-51.md L13（AnimatorUpdate 3.8ms） -->

- **Endgame da substituição em runtime**: o custo do `override[name]=clip` item a item cresce com a contagem de Clips do Controller (escala de 50ms no device com 70+ clips); `ApplyOverrides` não é bala de prata — continua lento e produz heap allocations. Endgame = **pré-construir N AnimatorOverrideControllers prontos e trocar a referência runtimeAnimatorController inteira em runtime**, esquivando a dupla cobra do override item a item + ApplyOverrides.
- Regra de timing: AddClip / substituição dinâmica acontecem nas trocas de cena, não com frequência em combate.
- Memória de cena de NPCs: o retargeting Humanoid deixa vários personagens compartilharem um mesmo conjunto de Clips (idle/wave comuns etc.), reduzindo o volume de animação mantido de "personagens × ações" para "ações".

### 3.3 Armadilhas de comportamento de blending e state machine

- **Peso do BlendTree** = média ponderada sobre Clips normalizados no tempo;blendar **Clips de durações diferentes** faz a duração de saída derivar com os parâmetros — lógica que depende de eventos de animação ou lê Duration precisa ficar atenta.
- **Animações de abrir/fechar de UI**: estado vazio que não faz nada + desabilitar componentes no OnStateExit; armadilha = a reentrada passa de novo pelo estado vazio, e **o Write Defaults vem checado por padrão → as propriedades animadas não restauram**; flash no primeiro frame → salve o Prefab no estado totalmente aberto.
- **Check de update off-screen**: Cull Update Transforms / Cull Completely decidem se os personagens off-screen continuam avaliando/skinneando; **Cull Completely congela personagens com RootMotion off-screen** — qualquer política de culling precisa verificar o comportamento "off-screen → de volta à tela"; o updateWhenOffscreen também afeta os updates de Bounds do SMR por frame.
- Lado de ferramentas: ao editar Transitions em batch via API UnityEditor.Animations, sub-state-machines e BlendTrees precisam de travessia recursiva.

## 4. Partículas

### 4.1 Decomposição de custo por métrica

| Etapa | Conteúdos | Características de custo |
|---|---|---|
| Emissão | rate × lifetime, startCount, Burst | A origem das contagens de partículas; observe os peaks de frame único do Burst separadamente |
| Simulação | Updates por partícula + módulos (cor/tamanho/UV/resposta de colisão) | Lado CPU, linear com a contagem de partículas na tela; a contagem de módulos empilha |
| Colisão | Colisão com o mundo / colisão partícula-partícula | Caro — habilite sob demanda, não tudo ligado por padrão |
| Cobertura de tela | Partículas grandes alpha-transparentes sobrepostas | O pesado de fill de GPU, muitas vezes mais dolorido que a simulação |
| Renderização | Contagem de partículas × materiais/textures | Cada material e cada partícula de mesh é candidato a Batch |

### 4.2 Regras de decisão

- **Pause off-screen**: partículas fora da câmera devem pausar/parar para economizar CPU; mas **há um spike no momento em que elas voltam para a tela** — retomada da simulação, catch-up e rebuilds de Batch se concentram em um ou dois frames. Validar uma política de pause exige gravar a curva de framerate atravessando "duração off-screen → retorno"; só o estado estacionário não basta.
- **Tetos de referência de contagem de partículas na tela**: valores de referência empíricos — total de partículas ativas na tela ≤400, peak de contagem de sistemas de partículas ≤600 (low-end) / ≤1000 (mid-high-end), emissor único ≤50 (mesma base de métrica das linhas de partículas de thresholds.md §2/4); além disso, divida emissores e faça fade-in/out em batch. No device, leia o main-range 5%–95%, não os peaks instantâneos.
- **Interação com Overdraw**: partículas menores, bordas mais suaves e curvas de fade-out reduzem a cobertura de tela — frequentemente ganhos maiores do que cortar contagens de partículas. Primeiro diga se a página de partículas está alta em CPU (simulação) ou GPU (fill/batching); não misture as duas métricas.
- **GC em callbacks**: as APIs de callback/evento de ParticleSystem que retornam arrays por padrão produzem heap allocations — use os overloads NonAlloc.
- **Divisão pai/filho no pooling**: componentes no nó pai, ParticleSystem nos filhos; Activate/Deactivate opera só nos filhos, o pai usa Enable/Disable de componentes — esconder via Scale=0 mantém as partículas rodando e desperdiça CPU.

## 5. Checklist de Armadilhas Comuns

1. Tomar o MemorySize de AnimationClip do Profiler como valor de device sob Editor (a serialização o dobra, não confiável) — conclusões de device leem o tamanho exibido no Inspector.
2. Arquivos .anim standalone carregam muito mais devagar que os embutidos no FBX (parsing do arquivo de origem + conversão de formato); prejudica principalmente o play mode do Editor.
3. Destruir um AnimatorController não libera seus Clips — precisa de contagens de referência em zero + UnloadUnusedAssets.
4. Eventos de animação disparam depois da avaliação: um Animator instanciado num callback de evento avalia no frame seguinte; para efeito no mesmo frame chame `Animator.Update(0)`.
5. Cull Completely + personagens com RootMotion congelam off-screen; qualquer mudança de política de culling precisa verificar o comportamento off-screen → de volta à tela.
6. BlendTree blendando Clips de durações diferentes — a duração de saída deriva com os parâmetros.
7. Reentrada de animação de UI pelo estado vazio + Write Defaults checado por padrão: as propriedades não restauram; o flash do primeiro frame exige o Prefab salvo totalmente aberto.
8. Meshes de vertex-animation puro sofrem frustum culling falso — corrija os bounds manualmente.
9. Ossos são cobrados pela configuração: 40 configurados mas 30 usados ainda custam como 40.
10. Quaternions de rotação extraídos nas rotas de skinning em GPU com norma ≠ 1 dão erro direto; a adaptação de amostragem tex2Dlod no low-end precisa de medição.
11. Sobrescrever o SkinnedMeshRenderer.sharedMesh não tem função de refresh — tem efeito direto mas dispara um rebuild interno.