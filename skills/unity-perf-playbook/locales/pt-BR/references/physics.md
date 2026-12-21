# Playbook de Otimização de Física

> Playbook agnóstico de engine. Todos os números são valores referenciais empíricos; re-valide nos dispositivos-alvo antes de confiar neles.
> Este arquivo cobre só mecanismos, regras de decisão e padrões de otimização; os passos de investigação concretos seguem a toolchain do projeto.

## 1. Fatores de custo de física

### 1.1 Orçamento e decomposição

- CPU do Physics.Simulate: **referência <3ms**, e leia sempre o intervalo corporal 5%–95% — uma média normal ≠ sem problema; a cauda longa é mediada.
- O custo do Physics.Processing tem três fatores: ① **Contagem de contatos** (o mais comum; cada par de colliders colidindo produz um par — uma contagem alta é verificada por pares para plausibilidade); ② **Uso da API de Rigidbody** (movimento por velocity/center em muitos personagens é caro; prefira Transform.position para apresentação estática); ③ **chamadas por frame** (ver 1.2).
- Fluxo de pré-cheque: valor sobre orçamento → separa tempo de Simulate/Processing da **contagem de chamadas** → decide "genuinamente caro por chamada" (Contacts/API/forma) vs "contagem de chamadas inflada" (amplificação por catch-up) → só então se fala em substituição no nível de componente.

### 1.2 Amplificação por catch-up: o tempo de física é sintoma, não causa

- Defaults: Fixed Timestep 0.02s (física + FixedUpdate rodam a cada 20ms) + Maximum Allowed Timestep 0.333s (sem mais chamadas de física uma vez que um frame passa 333ms) → até 17 chamadas por frame; um frame de 200ms dispara a física 10 vezes.
- Corolário: **quanto pior o projeto engasga, mais alto o custo de física** — a cena inteira engasga primeiro, a física faz catch-up e amplifica. Cheque primeiro as contagens de chamadas por frame; não salte para suspectar o engine de física.
- Ajuste do timestep: projetos sem necessidade de física podem ir a 0.05–0.1; projetos com física leve testam 0.033–0.05 e verificam o comportamento em dispositivo.
- **Aviso de efeito dominó**: mudar o Fixed Timestep também muda a **frequência do FixedUpdate** — audite as dependências de FixedUpdate do projeto antes de mudar.

### 1.3 Linhas de referência de ordem de magnitude (empíricas, verificar em dispositivo)

| Item | Referência |
|---|---|
| Média de CPU do Physics.Simulate | <3ms (leia o intervalo corporal) |
| Contagem de Rigidbody (móvel) | <50 |
| Contagem de colliders estáticos | <100 cada um, melhor menos |
| Contagem de colliders dinâmicos | <100 cada um, melhor menos (estático = sem Rigidbody, dinâmico = com) |
| 100 rigidbodies colidindo entre si a fundo, low-end | <10 frames; acima é sinal de sobre-orçamento |

### 1.4 Seleção de componente e forma

- Ordem de seleção: **CharacterController > Rigidbody**; Box/Sphere/Capsule > MeshCollider (marque Convex quando inevitável); "terrain irregular + apresentação de gravidade" pode se levar com NavMesh, pulando o cálculo de física.
- Ordem de eficiência de forma em queries: **Sphere > Capsule > Box >> Convex (GJK) >>>> TriangleMesh (BVH + por triângulo)**; use colliders simples dedicados para queries — não querye com formas de colisão complexas.
- **Interruptor de simulação**: a física se auto-ativa por default; com zero necessidade de física, desative autoSimulation (mas **falha ao desativar quando a cena contém Triggers ou cloth**), ou ponha Simulation Mode em Script (raycasts e colisões de partículas continuam funcionando). **Um Collider estático cobra tempo enquanto estiver na cena** — uma cena de boxes puramente estáticos + raycast pode desativá-la por completo.
- **Colliders fantasma de UI**: os frameworks de UI costumam auto-anexar BoxColliders (incluso Rigids) a cada elemento para detecção de click; UIs na tela colidindo entre si faz a página de física disparar ao abrir um painel — apague a auto-colisão da camada UI na matriz de colisão de Layers.
- **Culling por distância**: objetos que estão Active + com Rigidbody/CC + não Sleeping **simulam a qualquer distância**; mundos abertos devem controlar o enable de Rigidbody por distância à mão.

### 1.5 Queries, callbacks e NonAlloc

- Custo de raycast ∝ contagem de triângulos da cena: estreite com maxDistance + LayerMask; um objeto AABB enorme (terrain/edifício grande) compartilhando a mesma estrutura de query com objetos pequenos atrasa cada ray.
- **Semântica de capacidade NonAlloc**: a capacidade do buffer de Raycast/OverlapNonAlloc é o teto — **trunca em silêncio ao encher, sem erro**; o valor de retorno é só a contagem real de hits. Buffer muito pequeno perde hits, muito grande desperdiça memória; pré-a aloque no nível de módulo, não `new` por frame.
- **ContactOffset**: dois colliders contam como tocando-se quando a distância cai abaixo da soma dos seus Offsets (default 0.01); "BoxCast claramente não tocou mas reporta contato" não é erro de ponto flutuante — reduza o valor para estreitar a borda.
- **A fatura dos callbacks**: instanciação e alocações GC dentro de callbacks OnTrigger/OnCollision contam todas para o módulo de física — "os dados de física parecem bem mas o custo é alto": cheque o código de callbacks primeiro; os callbacks managed 2D têm alocações de wrapper do lado do sistema inevitáveis — passe os contatos de alta frequência para estilo pull com GetContacts.

## 2. Cloth / Destruição / Veículos

### 2.1 Cloth e spring bones

- Duas rotas: **spring cloth de cadeia de ossos** (os ossos agem como dobradiças de física; muitos menos ossos que vértices — a besta de carga móvel) vs **cloth de vértices** (componente Cloth, modelo massa-mola + constraints, mais fino mas mais pesado). Carga de leve para pesado: spring bones < bone cloth < springs de mesh sem ossos < cloth de vértices de mesh.
- Escala de custo (referência de dispositivo): o cloth de vértices ao mesmo efeito custa ~**4×** a cadeia de ossos (relação em escala móvel); no PC os dois são comparáveis. As rotas de plugin/framework não são almoço grátis.
- Limites da cadeia de ossos: o componente deve ir sobre o **nó pai do Animator** para surtir efeito; não combina com Optimize Game Object (a camada C# precisa de referências de ossos); só 1–2 cadeias mostram flexão evidente — a qualidade depende da contagem de cadeias.
- **A armadilha maior: Deactivate não Para** — desativar o componente de cloth ou o GameObject não para o solve de física (continuidade física); o personagem deve **sair da cena** para pará-lo. O cloth apresentacional também anula a desativação manual de autoSimulation. O cloth é o "fenômeno não fechável" canônico da física.
- Armadilha de authoring: não dividir regiões de cloth e simular o mesh inteiro — memória e performance altas ao mesmo tempo.
- Modo de aceleração (abordagem Jobs): um scheduler unificado move o cálculo de física para Worker threads; despacha Jobs antes; marca vértices/ossos não físicos como estáticos para culle-los; muda um frame de atraso + predição por interpolação no tempo (custo: precisão de colisão um pouco menor); aumenta a distância de merge de vértices para reduzir partículas; desativa atualização de normais/tangentes quando o render não as precisa.
- Base matemática dos springs: exponencial explícita / **amortecedor implícito parametrizado por halflife** (estável a qualquer dt); dos três estados de amortecimento, o **amortecimento crítico** (o mais rápido, sem oscilação) é o mais usado em jogos com os menos parâmetros; quando vários springs compartilham parâmetros, pré-compute os termos decaimento exp e batcheie-os.
- Anti-clipping e bordas: penetração de superfície, colliders manuais, ossos combinados/divididos por modo de conexão, limites de deslocamento/rotação máxima. Mas a animação de grande amplitude (gêneros rhythm/dance) precisa de backstops do **lado do design** no fim — planeje extensões por região corporal, troque múltiplos outfits por tamanho; os springs só cobrem a camada de movimento geral.

### 2.2 Destruição e deformação

- **Primeiro princípio: pré-gere fragmentos, não compute em runtime.** A geração de fragmentos em runtime produz um pico visível no frame do gatilho e infla também o tempo de descarga de assets; a versão de fragmentos pré-posicionados é claramente melhor em frame rate.
- Mecanismo de fracture: **os vértices do Collider são os pontos de fratura** — otimize primeiro os vértices do Collider (tire os desnecessários), economizando cálculo e sanidade; os passos de fratura secundária **≤2** (usualmente 1 basta); mais Extra Points = fragmentos menores e mais cálculo.
- Fatura de assets: o renderizado transparente de fragmentos custa ~0.5ms mais que sem fragmentos (referência de escala); fragmentos gerados por script não podem ser salvos como assets — resolva o custo do pipeline de "pré-geração" você mesmo (pré-posicione na cena ou reconstrua durante o carregamento).
- Frameworks de deformação de mesh: deformação CPU-side com Jobs+Burst (estilo Blend/Twist/Bulge) é rápida, mas **cada instância de deformação = uma cópia de mesh** — N na tela = N cópias de memória, deve ser contabilizado; teto de seleção — **para velocidade use Shaders (vertex/fragment); um framework de deformação CPU só por modularidade e facilidade de uso**. O teto do lado CPU sempre é a abordagem GPU.

### 2.3 Veículos e "personagem parado sobre uma plataforma móvel"

- Padrão assentado: CharacterController + **todo o deslocamento no FixedUpdate** (senão jitter); não precisa parentar ao veículo — registre o deslocamento relativo por frame do veículo e some-o ao personagem; altura do solo via um raycast vertical sobre a superfície superior do veículo, não gravidade simulada.
- Três anti-regras para FixedUpdate: o Input vai no Update (os eventos de input no FixedUpdate se repetem ou se pulam); durante o engasgo o catch-up o roda várias vezes por frame, piorando quedas e calor; FixedUpdate não pode fixar o frame rate dinamicamente — tarefas de baixa frequência usam coroutines/timers, não FixedUpdate.

### 2.4 Física × netcode: onde a física roda em jogos fortemente sincronizados

A física em projetos online/servidor-authoritative é uma pergunta de arquitetura; aqui só conclusões no nível de decisão:

- **Seleção do modelo de sync**: mapas de 100+ jogadores (battle-royale style) não escolhem lockstep — o feel de shooter precisa de feedback instantâneo, os broadcasts completos criam aimbots/wallhacks e a distribuição de input é data-heavy; **o state sync é mais realista** (lógica no servidor, clientes desenham a partir do estado). Lockstep só volta a ser viável na escala MOBA de ~10 jogadores.
- **Servidores rodando PhysX completo são caros demais → espectro de cinco opções** (custo baixo a alto): ① matemática 3D simplificada só para checks críticos de hit; ② **física 2D substituindo 3D** (solta o eixo de altura, colisão plana apenas — alto valor); ③ client-authoritative + validação de dados do servidor; ④ client-authoritative + anti-cheat estrito (os checks de cheat podem ser re-executados offline, tornando a física 3D viável porque não é real-time); ⑤ ainda não faça.
- **Contadores principais de latência**: lag compensation + predição de input do cliente (standard em arquiteturas de state sync); um compromisso de feel — os clientes mostram predição primeiro enquanto os números authoritative continuam vindo do servidor.
- **Precisão de float × lockstep**: 2–4 decimais para sync de posição bastam; ×1000 e arredonde antes de computar fixa o desync cross-endpoint (cuide dos limites de overflow); o ponto fixo é mais seguro — o erro de float acumula até níveis inaceitáveis. Avaliação de equipe pequena: abaixo da escala top-tier, a precisão frequentemente não é o gargalo do sistema — **a separação lógica/apresentação é o maior custo**.
- **Ganchos de interpretação de performance**: meça o custo de lógica por match do servidor em "ms por match", não em frame rate do processo (20ms/match é uma linha de pressão comum); reduza a carga do servidor com validação por voto (o cliente envolvido envia o resultado + vários clientes recomputam e votam).

## 3. Checklist de armadilhas comuns

1. O custo de física alto é na verdade amplificação por catch-up — quanto pior engasga, pior a física; cheque as contagens de chamadas por frame primeiro.
2. UI auto-anexando BoxColliders/Rigids — a página de física dispara ao abrir um painel.
3. autoSimulation falha ao desativar quando a cena contém cloth ou Triggers.
4. Deactivate não para a física de cloth/destruição — tire o objeto da cena.
5. O buffer de RaycastNonAlloc trunca em silêncio ao encher — hits perdidos, sem erro.
6. As somas de ContactOffset causam "contato sem cálculo mas reportado".
7. Colliders enormes compartilhando o query de layer com objetos pequenos atrasam cada ray; rays sem maxDistance/LayerMask.
8. Physics.CheckCapsule multithread de alta frequência crashando o PhysX (observado no PhysX 5.3.x; verifique contra a versão-alvo do engine) — dois CheckSpheres o rodeiam.
9. Instanciação e alocações GC escritas dentro de callbacks de colisão/trigger contam todas como custo de física.
10. As alocações de wrapper do lado do sistema em callbacks managed de colisão 2D são inevitáveis — passe os contatos de alta frequência para GetContacts pull-style.
11. Usar Collider.bounds para culling por distância — é um AABB em world-space que muda com a rotação.
12. Rigids Active distantes simulam igual — falta culling por distância.
13. Muitos personagens movidos via Rigidbody.velocity — a apresentação estática deveria usar Transform.position.
14. Efeitos de deformação/destruição: N instâncias = N cópias de memória de mesh.