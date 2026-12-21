# Playbook de Profiling e Interpretação

> Este documento define um protocolo agnóstico de ferramenta para captura, interpretação e aceitação de dados de performance. Aplica-se ao Unity Profiler, Frame Debugger, RenderDoc, Systrace/perfetto, Instruments, ferramentas de frame-capture de vendors de GPU e à toolchain geral. Sem dependência de diagnósticos comerciais.

## 1. Classificação do Propósito de Captura e Checklist de Comparabilidade

### 1.1 Dois propósitos de captura

| Dimensão | Captura diagnóstica | Captura de aceitação |
|---|---|---|
| Objetivo | Achar a cadeia de chamadas e a causa raiz | Decidir se o problema melhorou e se as metas foram atingidas |
| Build | Development Build + Profiler + allocation call stacks + ProfilerMarkers customizados | Um build Release próximo do shipping real, com qualidade e carga de gameplay reais |
| Autoridade numérica | Valores absolutos não são evidência de aceitação (instrumentação tem overhead) | Válidos como evidência de aceitação e de gate |
| Disciplina | Deep Profile off por default; acrescente alguns markers quando cadeias de chamada finas forem necessárias; registre o overhead de instrumentação — não confunda custo de captura com custo do jogo | Meça primeiro com a configuração de shipping; capturas uncapped (frame-rate cap retirado) servem só para headroom extra de análise ou separação de gargalos, não como substituto dos resultados de config de shipping |

Na captura diagnóstica, mantenha amostras pareadas de frames normais/ruins com números de frame, timestamps, cena e interações registrados, para comparação lado a lado. Resultados do Editor servem só para localização; quando o alvo é Player mobile/console/standalone, re-meça no ambiente correspondente.

### 1.2 Checklist de comparabilidade (tem de casar antes/depois e ir para o registro)

- Dispositivo: modelo, SoC/GPU, memória, versão de OS, refresh rate, modos de energia e battery-saver.
- Build: versão do Unity, render pipeline e versões de pacotes-chave, tipo de build, backend de scripts (Mono/IL2CPP), ABI alvo/graphics API.
- Carga: cena, save data, seed aleatória ou script de replay, sequência de interação, ruta de câmera, contagens de objetos.
- Qualidade: resolução, Render Scale, tier de qualidade, VSync, targetFrameRate, toggle de resolução dinâmica.
- Estado: cold/hot start, cache de assets, cache de Shader/PSO, estado de rede e download.
- Captura: módulos de captura, método de conexão do Profiler, toggles de Deep Profile/allocation-call-stack.
- Ambiente: temperatura ambiente, estado térmico do dispositivo, tarefas em background, nível de bateria, debugger adjunto ou não.

Quando qualquer fator-chave muda, não calcule um percentual de melhoria direto — ou recapture o baseline ou marque explicitamente "não comparável".

## 2. Procedimento de Captura no Device e Convenções Estatísticas

### 2.1 Procedimento padrão

1. **Escreva o test case e os critérios de aprovação primeiro**: um script de interação repetível ou replay, cena e estado inicial fixos, convenção explícita de budget e critérios de aprovação. Ex.: "replay de combate A, p95 de frame interval ≤ o budget do framerate alvo, sem regressão funcional". O budget vem do projeto; sem budget de projeto, use `1000 / targetFrameRate` para converter a baseline de frame interval.
2. **Fixe o ambiente do dispositivo**: feche apps de background não relacionados e auto-updates do sistema, fixe brilho, rede, energia e modo battery-saver; registre bateria e estado térmico iniciais.
3. **Aqueça**: rode o caminho de gameplay para aquecer caches de assets, caches de compilação JIT/driver e caches de PSO. Teste problemas de cold-start como cold starts — dados aquecidos não substituem.
4. **Captura formal**: cada round capturado de forma independente; pelo menos 3 runs independentes por versão/candidato; cada round longo o suficiente para cobrir o ciclo completo do sintoma (um combate, um segmento de loading, um trecho sustentado de gameplay) — alguns frames não representam uma sessão inteira.
5. **Registre o mesmo conjunto de métricas cada round**: frame interval, memória (convenções de plataforma em §3), custo de CPU, opcionais de energia e temperatura; testes térmicos também precisam de tempo de steady-state suficiente e estados térmicos iniciais casados.
6. **Princípio da variável única**: mude uma variável maior por vez; quando várias precisarem mudar juntas, rotule o resultado como mudança combinada e não atribua ganhos a itens individuais.
7. **Arquive**: guarde CSVs/traces brutos, frame captures, números de build e commits de código — não só tabelas de resumo.

### 2.2 Convenções estatísticas

Dados por frame devem reportar pelo menos: **média, mediana, p95, p99, peak (max)**, mais o **ratio de frames acima do budget** e o ratio de frames acima de 2× o budget. Percentis usam interpolação linear; cheque as unidades (segundos vs milissegundos) antes de calcular.

Cabeçalho CSV recomendado (adapte aos nomes de coluna da ferramenta, mas as colunas de número de frame e frame interval são obrigatórias):

```csv
scenario,frame,time_s,frame_ms,managed_bytes,unity_allocated_bytes
```

Disciplina de interpretação:

- **Uma melhoria de média não deve mascarar uma regressão de p99**; ao contrário, melhorias de p95/p99 não provam que todo o stutter sumiu. Problemas de stutter lideram pelos percentis; problemas de throughput usam a média como secundária.
- Resuma múltiplos runs separadamente e observe a estabilidade run a run; **runs com contagens de amostra diferentes emendados não podem se passar por réplicas independentes**.
- Frame intervals vêm do timing de frame inteiro (incluindo esperas e scheduling), não do custo de item único de CPU ou GPU — não os leia direto como custo de renderizado.
- Testes longos (10+ minutos repetindo a mesma carga) checam se as curvas de memória e frame interval sobem monotonicamente, para investigação de leak e acumulação térmica; testes curtos de estado estável não substituem.
- Estatísticas provam a mudança naquele test case apenas — não automaticamente a causa raiz, nem extrapoladas a todas as cenas e dispositivos.

### 2.3 Captura leve de frame interval

Sem conectividade de Profiler, um coletor mínimo em runtime (arrays pré-alocados, CSV despejado no fim) sustenta repro e comparação antes/depois. Serve para regressão rápida e **não substitui** o Profiler, o Frame Debugger, o RenderDoc ou as ferramentas de GPU capture da plataforma.

## 3. Convenções de Métricas por Plataforma (iOS vs Android)

Alinhe as convenções antes da comparação cross-platform, ou os números não são comparáveis.

### 3.1 Convenções de memória

- **iOS: Footprint é a autoridade**. Footprint = Dirty + Compressed, a métrica recomendada pela Apple; tocar o Limit dispara memory warnings até o kill OOM; Resident = Footprint + Clean, e as páginas Clean são rescindidas primeiro — então leia a pressão pelo Footprint, não pelo Resident. No VM tracker, as regiões classe IOKit correspondem a memória do driver gráfico (RT/texturas/meshes); as grandes regiões anônimas de alocação aproximam o heap managed. Nota: mudanças de convenção por versão de sistema (se o espaço kernel conta) fazem as leituras "da mesma máquina" saltarem.
- **Android: PSS é a autoridade**. Quatro métricas, VSS ≥ RSS ≥ PSS ≥ USS; o PSS rateia páginas compartilhadas — não perfeitamente exato mas a convenção mais balanceada. No lado Unity, Reserved/Used do Profiler é a view do engine; o PSS do sistema é a view do processo.
- **Referência de conversão de convenção engine ↔ sistema**: o aumento na convenção do sistema é ~1.5–2× o aumento registrado pelo engine (ex.: carregando uma textura de 4MB: engine +4MB, sistema +6–8MB); o sistema exceder o Reserved do engine é normal, e se aproximar de 2× sugere libs nativas third-party oversized; **memória do engine chapada enquanto a métrica do sistema continua subindo → cace leaks fora do engine** (libs third-party, VMs de script, plugins nativos).
- Armadilhas conhecidas do sistema: Androids mais novos fazem throttle das queries de memória de processo (amostrando ~1× a cada 5 minutos por default); em alguns modelos o PSS fica anomalamente abaixo do Reserved do engine — nesses dispositivos confie na convenção do engine.

### 3.2 Disponibilidade de GPU timing

- **iOS**: o framework de GPU do Instruments da plataforma e o Metal System Trace dão GPU time e contadores direto; toolchain madura de frame-capture; GPU timing em geral é obtível.
- **Android**: GPU timing depende de extensões de vendor — Arm/Mali, Qualcomm/Adreno, PowerVR/Vivante têm cada um contadores e ferramentas de capture, nenhuma portável entre SoCs; em alguns modelos o Profiler não pega GPU time confiável e só as ferramentas de plataforma ou de vendor pegam. **No Android sem evidência de GPU-timing, escreva sempre "GPU pendente de confirmação"** (ver §5).
- Leituras de contadores/clock de GPU só significam dentro do mesmo dispositivo e arquitetura — arquiteturas de GPU diferentes têm throughput por ciclo diferente; sem comparação direta cross-device.

### 3.3 Semântica de framerate e VSync

- **Onde as esperas de VSync aterrissam differem**: sob renderização multithread geralmente aparecem como um marker de espera Present na render thread/Gfx; single-threaded ou em certas configurações dobram na etapa de submission/BuildBatch. Em valores de espera altos, separe primeiro ferramenta e configuração de pipeline, depois olhe o "próximo elo" da espera.
- **VSync em geral não é desligável na maioria dos dispositivos Android**, então as esperas se misturam aos frame intervals; captura uncapped no Android muitas vezes exige meios extras (switches de driver/APIs específicas) — quando não obtível, analise com a configuração de shipping.
- Em dispositivos de refresh alto (90/120Hz), targetFrameRate e refresh real descompassados causam quedas de frame regulares — confirme a semântica da combinação VSync/targetFrameRate antes de chamar de "frame perdido".
- Callbacks de low-memory do iOS não são confiáveis: os warnings são adiados quando o main thread está ocupado, e o sistema pode matar antes do callback; apps foreground no Android 14+ deixa de receber alguns callbacks de low-memory. Sinais de low-memory nas duas plataformas são pistas, não critérios.

## 4. Checklist de Armadilhas de Medição

| # | Armadilha | Sintoma | Disciplina |
|---|---|---|---|
| 1 | **Marker de espera ≠ trabalho** | Tempos altos em WaitForTargetFPS, Gfx.WaitForPresent, PresentAndSync, WaitForGPU etc. só significam espera | Esperas são "indicadores", não "lesões": WaitForTargetFPS alto → cheque caps de frame-rate/VSync; Present/WaitForGPU altos → cheque a GPU; esperas classe BuildBatch → cheque a submission do frame anterior. Siga o "próximo elo" da espera; não conte a espera em si como custo |
| 2 | **CPU/GPU mascarando um ao outro** | Quando a CPU está pesada, a render thread chega ao sync point depois da GPU já ter terminado — markers de espera discretos ≠ ausência de pressão de GPU; com CPU extremamente pesada, esperas de GPU podem nem ser mensuráveis | Sob pressão de CPU alta, adicione capturas uncapped ou reduza carga e re-meça; conclusões de GPU vêm de framerate + clocks + framerate alvo juntos, não de um único valor de espera |
| 3 | **Emendar números entre testes** | Média do teste A pareada com p99 do teste B, números de GPU do build velho com CPU do build novo | **Números de dois testes independentes não se misturam**; a comparação antes/depois tem de vir de duas capturas completas mesmas condições — recapture o lado que faltar |
| 4 | **Instantâneo vs steady state** | Peaks de quem acabou de entrar na cena, residency que nunca volta depois do loading, peaks de alocação pré-GC lidos como a norma | Separe três convenções: peak, steady state, peak de loading; registre tanto a residency máxima quanto o peak de loading nas comparações — não otimize o steady state subindo o peak instantâneo |
| 5 | **Editor ≠ device** | Full loads do Editor / cópias dobradas de assets do editor / memória inchada (memória do Profiler do editor costuma ser ~×2) / sem ruta de qualidade de device | **Resultados do Editor localizam apenas**; memória, loading e conclusões de GPU têm de ser re-medidos no device; algumas estatísticas têm distorções conhecidas do Editor (sombras, tamanhos de AnimationClip etc.) — cheque o comportamento da versão antes de citar |
| 6 | **Concluir de uma ferramenta/um marker** | Qualificar pelas Batches de uma ferramenta ou de um marker só | Contagens de submission de Batches/DrawCall/glDraw são três convenções (submissions de driver-level vs contagens de batch podem differir em vários fatores) — sem comparação direta cross-tool; memória classe "Other" pede validação cruzada engine + sistema |
| 7 | **Overhead de Deep Profile virando custo real** | Números incham em vários fatores com Deep Profile on | Off por default em builds de diagnóstico; quando on, registre o overhead e trate os valores só como ordem de magnitude |
| 8 | **Tempo de report/nó ≠ duração do hitch de frame inteiro** | Um módulo picando a 800ms ≠ o jogador sentindo 800ms de stutter | Compare contra a timeline de frame inteiro e as fases do jogo naquele frame; cabeçalhos/áreas de resumo do report podem ser resquícios de template — leia a timeline do corpo |
| 9 | **Tiering de dispositivos sem estratos** | Declarar vitória medindo 60fps num único flagship | **Tiering por Device Model no iOS, por modelo de GPU no Android** (a mesma GPU se comporta parecida em SoCs diferentes; sem extrapolação entre GPUs). Um dispositivo de teste padrão fixo por tier. **Para tiers que aprovam por framerate, tome o tier de maior qualidade que cumpra a condição como conclusão daquele tier** |

Adendo: ao medir performance de scripts (soluções Lua/hot-update/bytecode), cuide dos debug symbols e da info de número de linha — bytecode com line numbers tudo zero torna as stacks não atribuíveis; use builds com símbolos para testes de performance.

## 5. Árvore de Decisão do Fluxo de Interpretação de Gargalo

### 5.0 Disciplina geral

1. **Confirme primeiro que a medição é válida** (tipo de build, método de conexão, convenções estatísticas, checklist de comparabilidade), só depois confirme se a otimização surtiu efeito, e então tune parâmetros; toggle um item por vez, mesmo dispositivo mesmo procedimento, comparação on/off re-medida.
2. Na mesma cena, tire **amostras pareadas de frames normais/ruins** e localize por self time e contagens de chamada — não um marker só.
3. Leia call stacks profundas **ao contrário, frames de topo 1–3**, para surfaces a sub-função profunda mais cara.
4. **Sem evidência de GPU-timing, escreva sempre "GPU pendente de confirmação"**.

### 5.1 Camada um: frame interval → três ramos

```
Frame interval over budget
├─ Main thread high? ──────→ CPU Bound branch (5.2)
├─ Render thread high? ────→ First separate "working" from "waiting on a Job"
│                           (Present wait → GPU branch; WaitingForJob → find the
│                            owning Job: skinning/cloth/UI rebuild etc.)
└─ Main thread low but FPS low? → GPU Bound / VSync / frame-cap branch (5.3)
```

Regra de flutuação do segmento de espera: com VSync on, as esperas aparecem em markers classe Present/WaitForTargetFPS; off, podem dobrar-se na etapa de submission. Que uma das duas esteja alta não é em si o gargalo — siga o "próximo elo" da espera.

### 5.2 Ramo CPU Bound

- Encoste a partir do custo de renderizado relacionado via Camera.Render em quatro etapas: **etapa de culling** (cota de referência de Culling 10%–20%, ojo sobre 20%) / **etapa de submission** (Batch, SetPass, switches de material; cuide das diferenças de convenção, ver 4-6) / **etapa de espera** / **etapa de custo fixo** (sombras, post FX, switches de RT).
- Lado de scripts: call stacks Top de CPU-time (ordem reversa), separando self time do tempo total.
- Problemas de GC: taxa de atribuição e frequência de pausa — "atribuindo todo frame" dispara GC mais facilmente que "um pico grande".

### 5.3 Ramo GPU Bound

- **O juízo precisa de uma cadeia de evidência**: GPU timing (ferramentas de vendor/plataforma) ou evidência indireta (GPU Clocks × framerate alvo estimado contra o ratio do teto de frequência da GPU; resposta de framerate através de tiers de qualidade). Convenção de referência: computação requerida ≥ ~80% do teto de frequência é gargalo próximo.
- Critério reverso: uma CPU extremamente pesada mascara as esperas de GPU; **a otimização de CPU não faz nada pelos frames GPU Bound** (valor de espera = total GPU − tempo CPU; eles se compensam).
- Evidência dura via ferramentas de captura primeiro (Frame Debugger/RenderDoc/captura GPU de plataforma): tempo por passada, Overdraw (Blits full-screen/camadas transparentes são os suspeitos habituais), contagem de fragments vs resolução.
- Sinais de apoio: multiplicador de fill (contagem de fragments ÷ contagem de pixels) acima de 3 no global ou 5 num frame único precisa de atenção; uma cota baixa de primitivas visíveis significa culling insuficiente.

### 5.4 Ramo memória & carga (referência rápida)

- **A memória continua subindo / crashes**: ① o vale da métrica do sistema (PSS/Footprint) está subindo ② as contagens de assets realmente caem em torno dos unloads (UnloadUnusedAssets sem cair = no-op) ③ a brecha entre o Reserved do engine e a métrica do sistema está alargando (alargando = memória que o engine não trackeia está crescendo — cheque third-party/nativo)?
- **Carga / primeiro hitch**: divida download, lookup de cache, leitura de disco, descompressão, deserialização, criação de objetos, Awake/OnEnable, render do primeiro frame, preparação de Shader/PSO; meça cada etapa; reporte cold/hot starts separadamente.

## 6. Calor, Throttling e Qualidade Dinâmica

### 6.1 Registro do estado térmico

- Registre cada round: estado térmico inicial (quanto tempo o dispositivo ficou frio, temperatura corporal ou a API de estado térmico do sistema), temperatura ambiente, brilho de tela, estado de energia.
- Testes longos registram de forma sincronizada **frame interval, clocks/frequência de GPU e curvas de energia/temperatura** e observam os quatro se movendo juntos; framerate caindo com clocks estáveis é majoritariamente mudança de carga, não throttling.

### 6.2 Carga alta sustentada vs thermal throttling

O mesmo "declínio de framerate" tem duas etiologias completamente diferentes com tratamentos opostos:

| Traço | Carga alta sustentada | Thermal throttling |
|---|---|---|
| Timeline | Baixo desde o primeiro minuto, depois chapado | Normal nos primeiros minutos, declínio monotônico com o tempo |
| Clocks de GPU/CPU | Estáveis | Caindo conforme a temperatura sobe |
| Re-teste após esfriar | Continua baixo | Volta ao nível inicial |
| Tratamento | Reduza trabalho (triângulos/passadas/Overdraw/scripts) | Reduza energia (resolução, alvo de framerate, brilho, fontes de calor) |

Não escreva correlação como causalidade unidirecional: o calor pode causar carga alta, ou acompanhar o estado pós-throttle.

### 6.3 Headroom térmico (thermal budget)

- Prática de referência: **uma cena alvo de 30fps deve renderizar em torno de 40fps num dispositivo frio**, isto é, ~35% de headroom de computação para absorver throttling (valor de referência; re-calibre por projeto). Um projeto exatamente em 30fps a frio cai inevitavelmente na zona de 20fps minutos adentro.
- Critério: o ratio do p95 de frame interval do segmento de cauda ao do segmento de cabeça em testes longos; degradação de cauda além de ~15% (referência de critério de engenharia; calibre por projeto) significa headroom insuficiente — ou corte carga ou aceite com qualidade dinâmica como respaldo.

### 6.4 Estratégia de degradação de qualidade dinâmica

- **Ordem de degradação** (menos notável, maior recuperação primeiro): resolução/Render Scale (pode empilhar com reconstrução super-resolution, ver rendering.md §3.4) → distância e resolução de sombras → toggles de post FX → densidade de partículas/tiers de efeito → LOD de modelos/downgrade de texturas.
- **Histerese**: o threshold de upgrade tem de sentar acima do threshold de downgrade (ex.: cair abaixo de 28fps dispara um downgrade; voltar acima de 34fps por N segundos sustentados faz upgrade), ou a oscilação perto do threshold machuca a experiência mais que um tier inferior estável.
- **Condição de recuperação**: upgrades permitidos só depois de a temperatura cair de volta — não leia o framerate instantâneo só; observe um trecho de timeline após o upgrade para confirmar que não vem um segundo downgrade.
- Registre cada evento de switch de tier (tempo, valor de disparo, valor de recuperação) e sobreponha com as curvas de temperatura/framerate ao interpretar.

## 7. Aceitação e Gates de Regressão

### 7.1 Aceitação antes/depois

1. **Recaptura mesmas condições**: baseline e pós-mudança capturados conforme o checklist de comparabilidade de §1.2 — mesmo dispositivo, cena, qualidade, tipo de build, estado térmico, ≥3 rounds cada; quando a comparabilidade falha, recapture o baseline ou marque "não comparável" — sem emendas cross-round (4-3).
2. **Juízo de três métricas**: compare média, p95, p99 item a item — uma melhoria de média não deve mascarar uma regressão de p99; as três têm de passar, e qualquer regressão significativa em uma precisa de explicação.
3. **Ratio de frames acima do budget**: a cota de frames acima do budget e acima de 2× o budget são as métricas primárias de percepção de stutter; liste por round.
4. **Estabilidade**: cheque a variância run a run — a dispersão pós-mudança não deve ser visivelmente pior que a do baseline.

### 7.2 Checks de regressão funcional e de qualidade

Passar nos números de performance ≠ passar na aceitação; confirme dentro do mesmo batch de capturas:

- Regressão funcional: a ruta de replay executa completa, sem erros/congelamentos/saltos de frames de lógica, UI e interação normais.
- Regressão de qualidade: resolução e Render Scale não trocados silenciosamente por degradação dinâmica, tiers de qualidade consistentes, comparações de screenshot/frame nos frames-chave sem degradação visível (especialmente quando sombras/post FX/partículas foram desligadas para performance — confirme que é um downgrade intencional, não uma regressão).
- Regressão de memória: compare as duas convenções de peak e steady-state — evite "steady state melhorou, peak piorou".

### 7.3 Ideias de gate de CI

- **Gate de candidatos estáticos**: o primeiro scan completo estabelece uma lista de baseline, revisada e aceita por humano; depois só novos candidatos podem falhar; novos candidatos de refactors são revisados e então dobrados ao baseline, não contornados às cegas.
- **Gate de auditoria de assets**: as ferramentas de auditoria do lado editor vêm por default em modo report-only; habilite o modo "warning = failure" depois que o projeto confirmar os thresholds.
- **Gate de budget de performance**: dispositivo/emulador fixo + script de replay fixo rodando captura de frame interval; o CI computa avg/p95/p99 e ratios acima do budget, falhando sobre o budget. Estabeleça a faixa de variância num dispositivo confiável antes de fixar budgets; não use um único run de Editor ou contagens de hit de scan estático como conclusões de performance de release.
- Output de gate falho: ruta do CSV bruto + JSON de resumo + diff contra o baseline — rastreável até o frame.