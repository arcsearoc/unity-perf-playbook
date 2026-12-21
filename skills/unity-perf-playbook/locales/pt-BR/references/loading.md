# Playbook de Carregamento e Empacotamento de Assets Unity

> Metodologia agnóstica de engine, sem amarração a um projeto concreto. Todos os thresholds são valores referenciais empíricos e devem ser re-validados com medições do projeto.

## ① Particionamento de AssetBundles e dependências

### 1.1 Trade-offs de granularidade

- **"Um asset por AB" é um anti-padrão**: a contagem de IO explode, e no Android antigo cada SerializedFile de AB carrega overhead fixo (~512KB/arquivo — 160 ABs = 80MB); mais de 16.000 arquivos ainda deixa a instalação mais lenta.
- **Partir estritamente por tamanho também está errado**: quantos mais assets por pacote, maior a memória de cabeçalhos (medido: um pacote com 7.000+ materiais gastou ~2,5MB só em cabeçalhos); o IO multi-pacote é menos eficiente que um pacote único. **Partir por módulo funcional > partir por tamanho de forma uniforme**.
- A velha regra "AB único ≤1MB" vinha da conta de descompressão WebStream (o estado descomprimido chega a 4–5× o tamanho em disco); **pode ser relaxada na era LZ4** (só os blocos necessários são lidos sob demanda). Duas restrições após relaxar: o tamanho do pacote de hot-update continua controlável; assets pequenos e fragmentados empacotados juntos carregam melhor num LoadAll do que um por um.
- Referência de merge: GB-scale, 20.000 arquivos (50KB de média) reduzíveis a ~10.000 ABs pequenos é alvo aceitável; opção mais agressiva: um arquivo grande + offsets como quasi-sistema de arquivos virtual (cabeçalho auto-mantido, leitura por offset, sem file handles extras).
- Caso especial de plataforma: as plataformas de mini-games costumam limitar a concorrência de download a ~10 — recomendam-se 2–5MB por arquivo.

### 1.2 Organização da árvore de dependências

Rode uma análise da árvore de dependências antes de empacotar (Root = asset principal):

- Assets compartilhados por várias Roots vão para **um AB comum dedicado**; consolide os Shaders num pacote; assets de alto fan-in (muito dependidos) devem ir standalone, ou ficam "na linha de fogo" durante hot updates.
- **A declaração manual de dependências vence o packing implícito do engine**: poner BundleName só num Prefab copia implicitamente suas dependências para cada pacote que o referencia — a fonte nº 1 de redundância, e Shaders duplicados por pacote provocam WarmUp repetido.
- **Partir por lifetime**: um pacote long-lived que contém texturas de um pacote short-lived é o contraexemplo clássico. Regra de agrupamento: grupo comum + sem dependências entre grupos.
- Detalhes de higiene: materiais que conservam referências de textura velhas após uma troca de Shader contaminam a árvore; sem dependências entre Prefabs; só assets com nome explícito entram no índice do pacote.

### 1.3 Governança de dependências duplicadas

- Mecanismo nº 1: **um asset referenciado que não foi empacotado num AB é copiado em cada AB que o referencia**. Fix: tire-o para um pacote standalone (ou extraia recursos built-in) e carregue-o primeiro; a redundância residual é na maioria assets built-in por default do engine.
- Critério de detecção: **picos de contagem de assets >1 = redundância suspeita**; sinal de fuga = a contagem não cai ao trocar de cena; as estatísticas de indústria mostram que ABs com redundância podem chegar a ~1/5 — rode a comparação de detecção em cada build de pacote.
- Locais comuns de redundância: RawImage referenciando um Sprite diretamente (pulando a camada Sprite para referenciar a textura, quebrando o atlas comum); Sprites sob uma pasta Resources empacotados num AB sem gerar atlas; um atlas comum carregado/descarregado em rodízio por várias UIs deixando assets órfãos que depois carregam uma segunda cópia; assets de render pipeline entrando duas vezes via settings e fonte AB.
- Critério de engenharia: **redundância abaixo de 2% da capacidade real é aceitável — não conserte**; escala do payoff de fix manual: texturas de UI 50–60MB → 20–30MB.
- Fix de raiz: pipeline de build que auto-extraia dependências comuns (capacidade estilo CollectDependencies) + dupla convenção de recursos built-in.

### 1.4 Estratégia de tabelas de configuração

- **Não as empacote como ABs**: a conversão de serialização produz GC pesado e infla a memória Mono; a abordagem SO+AB carrega mais rápido mas **não suporta hot-update da estrutura da tabela** (qualquer mudança estrutural corrompe o pacote velho).
- **Vá para binário**: um layout de três seções (cabeçalho + seção VALUE + seção KEY) suporta "ler só KEY, trazer VALUE sob demanda"; combinado com leitura escalonada por coroutine (umas quantas centenas de entries), a memória de pico cai para escala de KB e o tempo para dezenas de ms baixos (mesmo volume total, repartido entre frames). Quatro estratégias de seleção: tabela pequena lida completa / tabela média com KEY sob demanda / tabela grande com preload async / **IO separado do parse**.
- **Mmap no nível C++**: após binarizar as configs, leia via mmap na camada nativa, pulando a residência no heap Mono.
- **Lazy loading por offset-comprimento por linha**: calcula offset/comprimento por linha na exportação; em runtime carrega só a tabela ID+offset e desserializa na chamada — o impacto medido em velocidade de acesso é pequeno (a quantidade de config usada por sessão é limitada).
- **Empacote vários valores num int**: ataque/defesa/HP cada um no seu próprio int é desperdício — co-armazene em int32/int64; tire dados duplicados (especialmente strings) na exportação e escolha os tipos de dados mais estreitos.
- **Escala comparativa de libs Json** (só parse, entries em escala de milhões): Newtonsoft é a melhor tudo-terreno (escala 7,7MB / 267ms); LitJson é alta tanto em memória quanto em tempo; FastJson é a mais rápida mas com GC pesado; System.Net.Json é a pior (escala 151MB / 1,6s, explosão de GC no UTF8.GetString) — **selecione pelos três eixos parse + GC + memória, medidos; não olhe só a velocidade**.
- **Escala de estrutura de tabelas no lado Lua**: por linha com keys 95KB → keys retiradas 65KB → colunar 24KB (escala de multiline de um milhão de pontos) — quanto mais colunar, menor; troca legibilidade por memória. Combinado com cinco truques de uniquificação (strip de defaults + fallback `__index`, id-ificação de strings a @id, uniquificação de sub-tabelas, pré-alocação com createtable, proteção de somente leitura) o tamanho costuma cair a menos da metade — desde que toda a tabela seja de somente leitura.
- Red line de residência: residência de heap de tabelas de configuração **≤20MB** (referência empírica).

## ② Pipeline de carregamento e carregamento async

### 2.1 Decomposição do pipeline de carregamento em sete etapas

Um carregamento de asset = **cache hit → IO de disco → descompressão → desserialização → criação de objeto → Awake/OnEnable → upload/render do primeiro frame**. Para localizar um hitch, divida primeiro em etapas:

- O custo pesado no fim do carregamento costuma ser **AwakeFromLoad + parse de Shaders**; o hitch da primeira instanciação (dezenas de ms) tem três causas = AwakeFromLoad / Shader.Parse / inicialização de componentes.
- O gargalo de carregamento de Shaders é **o parse de Keywords, não o tamanho** (dezenas de variantes podem chegar a centenas de ms); o modo de maior ROI de cortar Keywords é tirar o Fallback.
- Um período de carregamento bloqueado = um asset LoadAsync grande demais — parta-o.

### 2.2 APIs de carregamento e estratégia de compressão

- **LoadFromFileAsync**: a mais eficiente, preferida para residência em disco — sob LZ4 só os blocos e o cabeçalho necessários são lidos.
- **LoadFromMemory / web streaming**: três cópias de redundância (bytes brutos + estado descomprimido + estado de objetos); não recomendada em escala; usos legítimos só configs pequenas/DLLs pequenas. O carregamento por streaming legacy pode chegar a 4–5× o tamanho em disco no estado descomprimido.
- **UnityWebRequest**: descomprime num worker thread, encaixa "download + carregamento em memória" como um fluxo só; Dispose o download por completo ao terminar.
- A rota de cache hit pula a descompressão; uma fila própria só compensa acima de ~5 requests.
- Trade-offs de compressão em cinco eixos: **tamanho do pacote, tempo de carregamento, memória, ocupação do thread de carregamento, suporte de plataforma** (WebGL só aceita LZ4; ETC1 no Android antigo não tem variante com alpha). Crunch economiza tamanho de pacote mas cobra em tempo de descompressão, e empilhado sobre a compressão do AB o benefício tende a zero.
- Os time slices de carregamento se mapeiam aos tiers 50/10/4/2ms por prioridade de thread; **AUP (async upload) só governa o Upload para GPU** e não tem nada a ver com carregamento sync/async — em cenas com UI pesada o default async pode fragmentar mais; ajuste TimeSlice/BufferSize e meça.

### 2.3 Sync/async e carregamento escalonado

- Async não é absolutamente suave: que LoadSceneAsync seja ~40% mais lento que sync é normal; um Prefab complexo pode hitch-ar 200ms+ por uma única instância.
- Localização em duas fases (p. ex. stutter de segundos ao trocar de UI): primeiro divida em "fase de carregamento de assets / fase de build de UI"; a **acumulação de frames** do async repartido é uma causa comum — passe para sync ou aumente a quantidade por frame.
- Carregamento escalonado + GC durante o período de Loading + ordem de dependências: três contramedidas para comprimir o pico de PSS.
- **Timing do warmup**: o primeiro lançamento lento ≈ compilação de Shaders (rápido uma vez cacheado) — use Shader Variant Collection (SVC) ou renderize um primeiro frame para mover CreateGPUProgram antes; Shaders num pacote standalone pequeno com LoadAll no início e mantidos residentes (dezenas de tipos costumam ser <2MB) + WarmUp.
- A pasta Resources é um imposto de boot: a tabela de índices é construída no lançamento e cresce mais lento com a contagem de arquivos (10.000+ assets podem custar 5–10s de inicialização em dispositivos low-end); 10.000+ ABs em StreamingAssets arrastam o boot igual. Os web requests **devem fixar timeout** (sem fixar cai no default do sistema — tela preta por quase um minuto no low-end).

### 2.4 Cancelamento de requests async e pareamento de handles

- A maioria das APIs de carregamento async **não tem interface de cancelamento** — envolva a semântica interrompível no load manager (enqueue/fusão/descarte de requests) em vez de cada caller inventar a sua.
- **O orçamento de handles**: cada stream de arquivo aberto consome um handle; sob o ulimit 1024 default do Android, ~500 ABs residentes batem no teto (Too many open files); os limites do iOS foram historicamente mais baixos. Contramedidas: convergir ABs residentes + reusar handles com leituras por offset em arquivos grandes.
- Audite o **pareamento de handles** de load/unload (Load↔Release, Request↔Dispose): handles filtrados e assets sem Release compartilham a mesma raiz.

### 2.5 Streaming de meshes em mundo aberto (MeshStreaming)

O LODGroup tem três defeitos sob objetos massivos de mundo aberto: ① LOD por Prefab único — as contagens de vértices distantes caem mas **a contagem de objetos não**, então DCs/switches de estado não diminuem; ② um Prefab distante renderizado no seu LOD mínimo ou até culleado ainda carrega todos os seus níveis LOD para a memória de uma vez; ③ os níveis LOD são calculados todo frame — rápido demais (além de 100m, atualizar uma vez por segundo bastaria).

- **Fix com MeshStreaming** (para os defeitos ②③): reference counting do mesh LOD0 + load/unload dinâmico + repartido por frames conforme a distância — os objetos distantes mantêm só low-poly residente e o high-poly entra sob demanda.
- Emparelhe com carregamento dinâmico de nine-grid/Chunk: cache LRU ao cruzar bordas de célula para evitar thrash; dados cross-chunk como NavMesh vão numa camada Base que nunca é descarregada.
- Ganchos de interpretação: picos de DC/memória em transições de chunk — primeiro divida "fase de carregamento vs fase de instanciação" (localização em duas fases, 2.3); totais de mesh residente subindo constantemente — cheque se os reference counts chegam a zero.

## ③ Checklist de armadilhas comuns

1. Uma tabela de configuração grande lida de uma vez infla o pico Mono sem cair — carregamento escalonado + lazy por linha (estratégias em 1.4).
2. Assets com sufixos de versão nos caminhos dentro do pacote (pasta Packages) precisam do sufixo retirado antes de fixar BundleName.
3. O stripping de variantes de Shader coleta das cenas abertas no build: empacotar com cena vazia perde variantes de Lightmap/Fog/Instancing — ponha Lightmap Stripping em Manual e respalde Instancing com um material vazio + Shader no mesmo pacote.
4. Audite o pareamento de handles de load/unload — handles filtrados e assets sem Release compartilham a mesma raiz (ver 2.4).
5. Web requests sem timeout — sem fixar cai no default do sistema; tela preta por quase um minuto no low-end (ver 2.3).