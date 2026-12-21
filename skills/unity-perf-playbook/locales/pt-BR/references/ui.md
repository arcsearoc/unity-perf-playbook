# Playbook de Otimização de UI Unity

Este playbook mira projetos Unity mobile e cobre os problemas de performance comuns a UGUI / NGUI / FairyGUI. Todos os thresholds são valores de referência empíricos — re-verifique contra o device tier-alvo do projeto (high/mid/low-end) antes de adotar.

## 1. Métricas de Performance de UI e Thresholds de Referência

Performance de UI não tem red line única — leia em grupos por base de medida. Os valores abaixo são referências empíricas e **devem ser re-verificados por medição no device tier do projeto (high/mid/low-end)** antes de virarem padrão de projeto.

### 1.1 CPU / DrawCall

| Métrica | Valor de referência | Notas |
|---|---|---|
| UI DrawCall (pico no momento da troca de tela) | < 40 (red line) | Valor empírico medido em mobile |
| UI DrawCall (alvo em regime por tela) | 20–30 | Dentro de 30, o rendering de UI normalmente fica abaixo de 3ms |
| DrawCall total da cena | 0–200 apenas referência (faixa principal low-end 0–150) | Fortemente correlacionado com o tipo de gargalo; não é valor seguro |
| UI CPU time (SendWillRenderCanvases + BuildBatch etc.) | 0–5ms preferido | Faixa medida em mobile; low-end precisa de teto próprio |
| Share de UI Culling | 10%–20% | Anormalmente alto → cheque profundidade da hierarquia de UI e contagem total de elementos |

**Notas de base de medida de DC**: na comparação entre tools, defira às estatísticas de Batch do Frame Debugger / engine; a contagem de DrawCall do Unity Profiler aproxima o número de chamadas glDrawElements e não é diretamente conversível para a base de medida Batch. Ao localizar DCs em excesso, olhe como o CanvasBatchIntermediateRenderer.RenderSubBatch faz o split.

### 1.2 Ordens de magnitude de memória

| Métrica | Valor de referência | Notas |
|---|---|---|
| UI heap memory (módulo de UI) | ≤ 3MB | Amostra saudável medida em mobile na escala de ~1.3MB |
| NGUI heap memory | Total ≤ 30MB (forçar 20MB) | Base de medida de alocação cumulativa em teste; mesh buffers do NGUI rodam inerentemente maiores — relaxe ~uma ordem de magnitude |
| Font texture memory | < 10MB | Contra-exemplo: dois sets de fonte chinesa a +50MB cada; evite atlases de fonte dedicados para texto artístico/impacto |

### 1.3 Âncoras estruturais

- Vértices por Canvas: **< 1000 não precisa split** (nível de painel de feature típico); **2000+ precisa split** (nível de painel complexo multi-página). Calibre com os painéis típicos do projeto por medição.
- Vértices por elemento de texto: **> 300 quebra dynamic batching** (Outline/Shadow multiplicam vértices; uma regressão medida de 2→7 DC).

**Princípio de leitura**: todo threshold é apenas o ponto de partida de "localizar → confirmar no Profiler → atribuição frame a frame"; o veredito final volta à medição no device-alvo.

## 2. Mecânica de Rebuild: Rebuild e Dirty Flags

O custo de rebuild do UGUI se divide em duas fases com bases de medida e remédios diferentes:

- **Fase Rebuild** (`Canvas.SendWillRenderCanvases`): por elemento de UI. Mudar Color, largura/altura, Alpha, Enable ou scale tudo dispara, e atualiza o estado de Transform de todos os elementos do Canvas como efeito colateral. **Um move puro não dispara SendWill.**
- **Fase Rebatch** (`Canvas.BuildBatch`): por Canvas. **Qualquer mudança de elemento (inclusive moves de posição)** dispara o re-merge do mesh inteiro do Canvas, acompanhado de SortJob/GeometryJob na era das sub-threads.

Localização: selecionar Canvas.BuildBatch no Profiler mostra à direita a lista de Canvases rebatched no frame, mas *quem causou* é invisível — afine com a separação estático/dinâmico.

### Conceitos centrais

1. **Atualização de mesh ≠ rebuild de mesh**: reescrever atributos de vértice de um único elemento é barato; re-mergear o mesh inteiro do Canvas é caro.
2. **Uma UI totalmente estática ainda submite DrawCalls todo frame** — DC é base de medida de submission, não "só quando muda". Esta é a base teórica da separação estático/dinâmico.
3. **Custo de rebuild é não-linear**: à medida que os meshes dentro de um Panel crescem, o tempo de rebuild sobe superlinearmente — controlar a escala de elementos por Canvas é a primeira alavanca.
4. **Assinatura de espera de rebuild sub-thread**: `PutGeometryJobFence` + `WaitingForJob` aparecendo em par com tempo alto → a UI está esperando rebuild em sub-thread (mais óbvio no Android); um share pareado > 80% é basicamente atribuível a rebuild de UGUI.

### Armadilhas comuns de dirty flags

- **RectTransform.Scale dirigido por Animator suja na atribuição**: dispara SendWill todo frame; o "hide falso" estilo Scale=0 não economiza rebuild e na verdade custa mais (ver §4) — a única saída é parar o Animator ou o GameObject inteiro.
- **Reescrever o mesmo valor**: escrever o mesmo Color/valor de volta num componente todo frame ainda roda o fluxo de dirty flags — remova o update redundante primeiro.
- **ScrollRect.LateUpdate** dispara SendWill cedo via EnsureLayoutHasRebuilt — cheque aqui primeiro quando o rebuild de uma tela scrollável está alto.

### Correspondência NGUI

O NGUI carrega rebuild em quatro funções: `UIPanel.LateUpdate` (atualização de estado + rebuild de mesh + merge de DCs, a principal), `UICamera.Update` (durante a detecção de click), `UIRect.Update` (modo de anchor OnUpdate), `UIRect.Start` (na instanciação). **Tempo alto de CreateVBO = sinal de rebuild do NGUI**; rebuilds de TextMesh não-UI também aparecem em CreateVBO.

## 3. Divisão de Canvas e Separação Estático/Dinâmico

Separação estático/dinâmico é a primeira lei da otimização UGUI (premissa: Unity 5.2+), mas primeiro tenha claro o que ela governa e o que não governa.

### O que o split governa: BuildBatch, não Rebuild

- Separação estático/dinâmico mira **BuildBatch (a fase Rebatch)**: quando um elemento dinâmico muda, apenas os elementos no mesmo Canvas re-mergem o mesh — isolar elementos dinâmicos encolhe o raio de explosão.
- **Recálculo de UV/layout dentro de SendWillRenderCanvases não é salvo pelo split** — só controle de frequência de update ajuda (throttling, remoção de writes redundantes).
- **Não-linearidade de mesh**: à medida que os meshes dentro de um único Canvas crescem, o tempo de rebuild sobe superlinearmente — controlar a escala de elementos por Canvas é o motivo primário do split (âncoras em §1.3: < 1000 verts sem split, 2000+ split).

### Princípios de split

- Batches são por-Canvas, re-ordenados por material + render order; telas complexas (múltiplas tabs, múltiplos sub-painéis) ganham Canvas próprio.
- **Divida de novo por frequência de update**: elementos de alta frequência (contagens regressivas, health bars, peças dirigidas por animação) ganham Canvas próprio para não arrastar os estáticos.
- **Não fragmente em excesso**: over-splitting → DC mais alto + gerenciamento de oclusão cross-Canvas mais difícil. Quando há muitos elementos dinâmicos minúsculos, o endgame costuma ser UI shader-driven (trocar computação do lado GPU/vértices por CPU rebuild — não vem sempre de graça; confirme primeiro que o gargalo é do lado rebuild).
- Escoppe o split só aos elementos necessários; quando objetos 3D precisam intercalar com as layers de UI, note que `Image.sortingOrder` é sobrescrito pelo batching de UGUI — splitte o Canvas e sette o sortingOrder no Canvas.

### Localizando o raio de explosão de um elemento dinâmico

- Com conteúdo estático/dinâmico misto, qualquer mudança de elemento dinâmico → o Canvas inteiro rebatcheia.
- Selecione `Canvas.BuildBatch` no Profiler para ver a lista de Canvases rebatched do frame; combine com o modo wireframe do SceneView + painel de UI do Profiler para checar contagens de vértice por Canvas por Batch, estreitando Canvas por Canvas.

### Vertex color vs TintColor (o par de trade-off para recoloração frequente)

| Método de recolouração | Custo de Rebuild | Custo de DrawCall |
|---|---|---|
| `Image.color` (vertex color) | Dispara Rebuild | DC extra nenhum |
| Material Tint Color | Sem Rebuild | +1 DC por material |

Mudanças de alta frequência → vertex color; ícones grandes de baixa frequência podem usar Tint.

### Detalhes de apoio

- Custo de `EventSystem.Update` = disparo de eventos + detecção de eventos; para detecção, anexe um GraphicRaycaster dedicado a Canvases filhos para estreitar a busca de raycast, e limpe Raycast Target nos elementos não-interativos.
- ScrollRect com Pixel Perfect também ligado → OnDimensionChanged mantém SendWill persistentemente alto (detalhes em §7).
- As cinco leis da separação estático/dinâmico: Unity ≥ 5.2 / estático-dinâmico em Canvases separados e ainda divididos por frequência de update / controle rigoroso da contagem de elementos por Canvas / RectMask2D sobre Mask / textures enxutas.

## 4. Espectro de Estratégias de Show/Hide

Não existe setting grátis para esconder uma tela/elemento — do mais barato ao completo é um espectro: **SetActive → mover off-screen → disable de Canvas → hide de Layer/Culling Mask → esquema completo Canvas dedicado + Culling Layer**. Escolha um tier por frequência de switch e escala de elementos.

| Tier | Método | Notas |
|---|---|---|
| Mais barato (uma ilusão) | `SetActive(false)` | No hide: OnDisable para todos os filhos + cadeia de rebuild no mesmo frame; no show: a cadeia inteira em reverso — "esconder é barato" é uma ilusão |
| Mover off-screen | Move o RectTransform para fora do viewport | Um move não dispara SendWill mas dispara Rebatch; e **DC pode não cair** — a CPU ainda submite, o lado GPU é indiferente |
| Disable de Canvas | Para o rendering do Canvas | Poupa rendering mas o Profiler para de vê-lo, e os vértices ainda contam para o mesh compartilhado — **a memória segue nos livros** |
| Hide de Layer | Switcha o Culling Mask | Só efectivo combinado com um Canvas dedicado |
| Esquema completo | Canvas dedicado + hide de Culling Layer + desabilita GraphicRaycaster + para explicitamente Animator/Tween | SendWill/BuildBatch genuinamente caem após o hide |

### O contra-exemplo Scale=0

"Escalar a 0 como hide" não funciona: os vértices são zerados → o bloco inteiro rebuilderia no re-show, custando mais que ficar visível; e se o Scale é dirigido por Animator, a atribuição sua flag todo frame → SendWill todo frame, pior ainda. A única saída é parar o Animator ou o GameObject inteiro.

### Critérios

- Para checar se uma estratégia de hide foi bem escolhida, veja se `SendWillRenderCanvases` / `BuildBatch` caem após o switch.
- UI poolada só desprende overhead quando genuinamente é SetActive-escondida ou switchada de layer; desabilitar o Canvas sozinho não poupa memória.
- Mover off-screen só conviene às poucas telas de switch de alta frequência (o custo ongoing permanece).

### Diferenças do lado NGUI

- O Panel é a unidade de rebuild do NGUI: mover um UIPanel standalone não o rebuilderia, então "esconder movendo" funciona.
- O hiding é a granularidade do UIPanel (o Layer dos elementos filhos é force-followed ao Panel em runtime), combinado com mover off-screen como "trocar o Layer do Panel".
- Mas o custo ongoing de `UIPanel.LateUpdate` permanece — de novo, telas de switch de alta frequência apenas.

## 5. Atlases e Formatos de Textura

### O mecanismo shell do SpritePacker

- **Um Sprite é um shell; o Atlas é o que entra no pacote**: dois AssetBundles cada um referenciando um Sprite com o mesmo Packing Tag → cada um builda seu próprio Atlas (uma causa principal de redundância de AB). A regra anti-redundância: textures de origem compartilhando um Packing Tag vão para o mesmo nome de AB.
- Só sprites com o mesmo Packing Tag packeiam juntos; o Packer Mode decide o timing do merge (merge no pack time / merge de Editor runtime).
- **Semântica de Include in Build**: checado, o atlas entra no pacote do app (não no AB); quando o atlas já é gerenciado por um AB, **não cheque** — ou o asset existe duas vezes.
- Late bind de SpriteAtlas: checar Include in Build remove o binding manual mas pareia com issues de redundância de Bundle; o callback `atlasRequested` habilita binding async.
- Telas usando poucos sprites podem usar textures standalone direto (sem atlas); spliteie atlases por convenção só quando muitos sprites compartilham tela.

### Convenções de divisão e tamanho

1. Atlases devem ser quadrados com tamanhos potência de 2 (hard requirement do PVRTC, ver abaixo).
2. Não misture ETC2 com ETC1 (a mistura co-existe dois formatos para transparente/opaco).
3. Padronize o naming das imagens; os planners atribuem a propriedade do atlas via tabelas de config para os artists não precisarem se preocupar.
4. Tiers de atlases comuns persistentes + atlases por feature; as telas carregam um índice de referência de atlas; limite o escopo de uso.
5. Tiers de tamanho: atlases comuns persistentes 2048/4096; por feature ≤ 1024; suba para 2048 só após acumular 3×1024.
6. Custo-efetividade de mover sprites pequenos para um dynamic atlas: só vale quando mata 20+ DCs; abaixo de 10 não vale (10–20 é zona cinzenta de julgamento).
7. MeshType: **Full Rect** (a detecção de contorno do Tight pode custar memória extra); Clamp sampling + pixels de padding transparentes nas bordas do atlas para prevenir bleed.

### Cadeia de decisão de formato de textura

- **iOS PVRTC**: deve ser quadrado + potência de 2. A má distorção de transparência é um issue do lado decode → pode splitear o canal Alpha (carregar um alpha atlas separado em runtime, ou escrever Sprite.alphaTexture no pré-processamento de pack-time — o último é consistente cross-platform e preferido). PVRTC RGB e RGBA têm memória idêntica — splitear canais troca qualidade de decode por distorção; conte ambos os lados como "distorção vs memória".
- **Android**: ETC1 não tem alpha; imagens transparentes podem usar 2×ETC1 (RGB + Alpha separados) ≈ 1/4 da memória do RGBA32. Quando um device carece de ETC2, fallback para RGBA32 (~4×); ASTC precisa de GLES 3.2, devices velhos caem para ETC2.
- **Downscale Dither565**: difusão de erro Floyd-Steinberg de 32-bit para RGB565, distorção quase invisível; o pipeline é triggerado por convenções de file-name para pós-processamento, **um nome faltando = skipeado silenciosamente**; remate comprimindo para RGB565.
- **Padrão de verificação**: confie no formato final exibido no painel de preview de compressão, não nos import settings (as toolchains de compressão de diferentes versões de Unity têm armadilhas de fallback).
- Se o AB de uma bitmap font referencia um Atlas, causa redundância — fix setando AssetBundleName explicitamente.

## 6. Texto e Fontes

Texto é um dos três hotspots de UI (um custo em cada um de CPU, GC e memória).

### GC: a cadeia de instanciação e a cadeia de refresh

- **Mesh arrays no OnEnable**: instanciar um Prefab contendo Text frequentemente causa pico de GC pela atribuição do mesh array de texto — para criação de alta frequência, pool-ear objetos / reusar via SetActive em vez de Instantiate.
- **Zero-GC refresh chain**: três fontes de atribuição = concatenação de strings / número-para-string / boxing de formatação. Use os `SetText(StringBuilder / char[] / overloads numéricos)` do TMP para bypassear a string, refazendo a lógica de formatação para escrever direto num buffer reutilizável. Nota: **o Editor frequentemente deixa blocos de debug code alocando** — julgue zero-GC no device.
- Princípio de refresh: atualize só quando o valor exibido realmente mudou — remova primeiro os write-backs redundantes de mesmo valor.

### Memória: expansão de FontTexture

- Um único text mesh cacheTaking > 2s (`Font.CacheFontForText`) = uma expansão de FontTexture em progresso.
- Muitos sets de fonte e cobertura ampla de glifos → inflado de font texture; dois sets de fonte chinesa a +50MB cada é um contra-exemplo medido, alvo < 10MB (ver §1.2). Evite atlases de fonte dedicados para texto artístico/impacto — prefira imagens bakeadas.
- Duas causas de corrupção de fonte NGUI: expandir muitos caracteres de uma vez (um FontTexture grande desde o início) e colidir com o rendering multithread.

### Vértices e efeitos

- **Mais de 300 vértices por elemento de texto quebra dynamic batching**; Outline/Shadow multiplicam vértices (uma regressão medida de 2→7 DC).
- Downgrade de outline em quatro passos: confirme a necessidade → switch para fonte estática com outline bakeado → baixe a frequência de update → swap para Shadow no low-end.
- **Perda de variante TMP**: outline/shadow faltando num build costumam ser um shader_feature keyword não-coletado — adicione a Always Included Shaders ou colete via IPreprocessShaders.
- A verdade do bold: bold em dynamic fonts = glifos esticados simulados a partir dos faltantes; o bold verdadeiro exige shippar o peso bold.
- Duas causas de blur: pixels/texturas desalinhados, e o scaling global do Canvas Scaler forçando sampling não-inteiro em dynamic fonts.

### Texto-imagem e texto HUD

- Títulos grandes / texto de impacto em escala → use **texto-imagem**: renderize imagens por idioma/conteúdo, com Textures carregadas por idioma para variantes; convenção de design que texto-imagem fica fora de atlases.
- Nomes de texto TextMesh em world-space custam 1 DC por nome → calcule a posição de tela e dobre-os num Canvas HUD para rendering unificado.

## 7. ScrollRect e Listas Virtuais

### Três fontes de jank

1. **Muitos elementos se movendo num frame** → o Canvas inteiro rebatcheia.
2. **Pixel Perfect** → OnDimensionChanged mantém SendWill persistentemente alto.
3. **Mask** → DCs de stencil por elemento (switch para RectMask2D, ver §8).

### Essenciais de reuso (lista virtual)

- O sizing exato de cell é o núcleo: ContentSizeFitter/LayoutElement deve incluir padding — sizes imprecisos causam jitter ou jumps.
- Adicione/remova entries por threshold de área visível + buffer; **após inserções/remoções de topo, corrija content.anchoredPosition para prevenir jumps**.
- Object pool + refresh de dados/estado de seleção via callbacks de índice no reuso; em casos extremos chame `Canvas.ForceUpdateCanvases()` após add/remove.
- Não mute propriedades de elementos no meio de um rebuild de Canvas.
- Pontos de re-teste: tempo de primeiro-open, frame-time p95 durante scroll contínuo, atribuições por frame; scroll-back rápido, tap-para-selecionar, e estabilidade de posição sob insert/remove dinâmico.

### Âncoras de tempo

Quando as cells carregam animações Animator, **o estado scrolling e o estado idle são duas contas separadas**: medições em movimento mostram ~1.9ms de `Animators.Update` + ~1.6ms de `SendWillRenderCanvases` scrollando vs só 0.3ms / < 0.05ms idle — várias vezes de diferença. Use esta âncora para distinguir primeiro "jank scrollando" de "jank residente"; cells dirigidas por Animator só convêm a cenas com headroom de CPU razoável — mantenha as state machines simples.

### Espectro de soluções

- Patches básicos estilo LoopScrollRect: clone um ScrollRect e papelaize para reuso em loop.
- Soluções baseadas em componentes (ex. libraries estilo FancyScrollView): as Cells fornecem fases de update de conteúdo/posição, um Scroller direciona os totais e o fetching de valores, com suporte a Loop e snapping.
- Armadilha de loop-list NGUI: não dependa do selectedIndex para posicionamento (misalignment por módulo).
- Três moves para listas pequenas de alta frequência estilo overhead-name: desinche os vértices de Outline/Effect → spliteie grupos de Canvas → throttleie updates por threshold de distância de movimento.

## 8. Mask e Clipping

Um Mask tem três contas: **DC** (stencil de duas passadas), **rebuild** (o alcance de mudanças de região de clipping) e **implementação** (Mask real / RectMask2D / fake de forma / Shader).

### RectMask2D primeiro

RectMask2D sobre Mask é consenso que cruza cenas (recorre nas leis de separação estático/dinâmico, na otimização de ScrollRect e no conselho de listas scrolladas): sem stencil, mais barato em DC e rebuild. Trade-offs:

- O Mask bate no DC de cada elemento mascarado; com muitos elementos o impacto de rebuild também é grande — escolha pela forma da tela.
- RectMask2D só suporta clipping retangular; círculos e outras formas regulares → aproxime com **fakes Filled/polígono** (muitos vértices, devem viver num Panel estático).
- Um UI Shader custom sob RectMask2D não é clipado automaticamente — adicione `UnityGet2DClipping` manualmente.

### Inverse masking

"A área fora do mask é visível" — duas abordagens: copie o UI-Default.shader e mude o `Comp` do Stencil para `NotEqual`; ou derive uma subclass de Image e overridee `GetModifiedMaterial` para setar CompareFunction para NotEqual.

### UI sobre partículas

Três métodos: UI-ização pura de sequência de frames / RenderTexture + rendering de câmera / stencil Shader + SortingLayer.

### Armadilhas de material

- Atribuir um material custom direto num Image dentro de um Mask é sobrescrito pelo material do Mask — a abordagem de material deve encaixar com a técnica de stencil.
- Transparent blending + Clamp sampling + pixels de padding transparentes nas bordas do atlas para prevenir bleed.

## 9. FairyGUI / NGUI: Essenciais e Troubleshooting

### FairyGUI

Posicionamento: um "pós-otimização dinâmica" com batching automático de runtime (layout livre no editor, re-sort de batches em runtime), complementar à "disciplina de authoring alta, desastre sem otimização" do UGUI.

- **Critérios de seleção**: com um render pipeline builtin ambos funcionam; FairyGUI tem eficiência maior de dev/refactor (uma vantagem clara sob refactors frequentes de UI); **no URP sem um time dedicado de otimização de UI, escolha UGUI** — as regras de sort do SRP batching diferem das do dynamic batching e são difíceis de tunear; sem batchear, pode render pior que UGUI. Custos: um editor extra, os componentes não são MonoBehaviours (o debugging é uma camada indireta), e o caching builtin pode criar uma "ilusão de memory leak".
- **Superfície de re-trigger de rebatch** (a lista de invalidação do FairyBatching): adicionar/remover nós filhos, visibilidade, mudanças de blend-mode, um Image swappeando Texture, playback de animação, clipping/masking, draw modes etc. — ante anomalias de batch, caminhe esta lista primeiro.
- **Cadeia de troubleshooting**: falha de batching de imagem + texto → cheque a etapa de editor primeiro (resíduo de placeholder/region spec) → o interleaving de efeitos é um caso conhecido não-solucionável → o Frame Debugger hinta "over 300 verts, no dynamic batching" → cheque o dobramento de vértices de Shadow/Outline; se precisar de todos os efeitos, aceite.
- Armadilhas: loop lists não deveriam usar selectedIndex (misalignment por módulo); um COLOR_FILTER em cada Image gera novos materiais que destroem o batching; o batching por camadas pode splitear título/fundo/ícone em múltiplos List scrolls sincronizados com só uma camada recebendo touches.

### NGUI

- **Divisão de rebuild em quatro funções**: ver §2 "Correspondência NGUI" — `UIPanel.LateUpdate` é a principal; tempo alto de `Mesh.CreateVBO` = sinal de rebuild (rebuilds de TextMesh não-UI também aparecem aqui).
- **DC é por Panel**: sprites do mesmo Atlas em diferentes Panels não mergeiam; o crescimento do mesh de um Panel faz o custo de rebuild subir não-linearmente — o agrupamento de Panel é a primeira alavanca.
- **Direção de redução de heap**: pool-ear vertex buffers, usar unmanaged lists para IndexBuffers dinâmicos, pré-alocar List.capacity; o heap medido pode cair de 23.5MB para a escala de 9.7MB.
- **Multi-resolução**: UIRoot Scaling Style + anchors + imagens de fundo com margens de crop; três fixes para UI torta = scaling Flexible, sprites sizeados sobre a resolução-alvo, Mipmaps.
- **Ilusão do editor**: o GC do UICamera no Profiler do Editor (alocações de proxy MissingComponent) não existe no device — uma amostra clássica Editor-vs-device.
- Adaptação de safe-area (notches): prefira ajustes de anchor de RectTransform com leituras nativas de SafeArea; trocar o ViewPort da câmera ou o scale global via Tween/switch tem armadilhas.

## 10. UI 3D e UI Shader-Driven: o Endgame da Separação Estático/Dinâmico

Splitear elementos dinâmicos minúsculos em Canvases eventualmente backfira (DC mais alto + oclusão cross-Canvas mais difícil) — o endgame então é trocar as animações de alta frequência de "mesh de UI + rebuild" para **material/shader-driven**, trocando computação do lado GPU/vértices por CPU rebuild. Confirme que o gargalo é do lado rebuild primeiro (sinalado em §3).

- **Mask de minimap → RawImage + UV offset**: faça o UV offset dentro do vertex shader para movimento de viewport (zero rebuild); mergear a moldura no mesmo material poupa mais DC.
- **Animação de rotação → matriz de rotação vs UV**: use fmod sobre `_Time.y` para prevenir drift de precisão; note que worldPosition é Canvas-local (calcule o centro via ScreenPointToLocalPointInRectangle).
- **Progress bar → alpha cutoff no PS**: bar/ring (atan2) switcheados por macro; Clamp sampling + padding de borda transparente para prevenir bleed.
- **Custos de suporte**: a UI shader-driven caminha seu próprio render path, contabilizado separadamente do sistema de batching UGUI; o uso de canais de vértice como `mesh.uv2 = null` afeta diretamente as contagens de Batch (ver a lista de armadilhas de §11); shaders custom sob RectMask2D precisam de 2DClipping adicionado.
- **Leitura**: registre um par "tempo de rebuild + DC" antes/depois — o payoff deveria mostrar SendWill/BuildBatch caindo com um leve uptick de GPU; um rise perceptível de GPU significa que a cobertura de tela saiu de controle — segure a granularidade e a cobertura.

## 11. Checklist de Mal-Entendidos Comuns

Busca rápida por "sintoma → causa raiz":

**Rebuild / CPU**

- Estático e dinâmico misturados num Canvas: uma animação puxa um rebuild grande → spliteie Canvases por frequência de update.
- Mesmo Color/valor reescrito todo frame → dirty flags à toa; remova os updates redundantes primeiro.
- Animator dirigindo RectTransform.Scale: a atribuição sua flag, SendWill todo frame.
- ScrollRect + Pixel Perfect: SendWill persistentemente alto; desabilite Pixel Perfect por ora.
- `PutGeometryJobFence` + `WaitingForJob` pareados e altos: a UI espera rebuild sub-thread (mais óbvio no Android) — atribua a rebuild de UGUI.
- Checando SendWill mas não BuildBatch: uma base de medida pouco clara significa direção de remédio errada (splitting vs throttling).

**Show/hide**

- Scale=0 como hide: o rebuild do bloco inteiro no restore custa mais.
- Achando que mover off-screen baixa DC: a CPU ainda submite, DC não cai.
- Achando que desabilitar Canvas poupa memória: os vértices ainda contam para o mesh compartilhado.
- A cadeia completa de SetActive: OnEnable + cadeia de rebuild no mesmo frame — "esconder é barato" é uma ilusão.

**DrawCall / batching**

- Um elemento de texto acima de 300 vértices quebra dynamic batching; Outline/Shadow dobram os vértices.
- `Image.sortingOrder` sobrescrito pelo batching — sette a layer no Canvas em vez disso.
- Recolouração frequente via Material Tint: +1 DC por material — switch para vertex color.
- Material custom num Image dentro de um Mask falha silenciosamente; um shader custom sob RectMask2D sem 2DClipping.
- FairyGUI COLOR_FILTER em cada Image gerando novos materiais.
- Em experimentos de shader-ização `mesh.uv2 = null` até reduziu um Batch — olhe o uso de canais de vértice.

**Atlases / memória**

- Dois ABs cada um referenciando um Sprite same-Tag → redundância de Atlas duplicado.
- Um atlas gerenciado por AB também checado Include in Build → assets duplicados.
- ETC2 misturado com ETC1 → dois sets de formato coexistem; naming de Dither faltando → skipeado silenciosamente.
- Um AB de atlas comum frequentemente Load/Unload-ado → duas cópias de assets órfãos.
- Cinco checks para memória de UI que não libera: cadeias de referência não resolvidas (uma contagem Destroyed persistentemente subindo é early warning) / HideFlags errado / o AB do atlas não completamente unloaded / RenderTexture não Released / fragmentação por atribuição byte[] de alta frequência.
- Dois sets de fonte chinesa a +50MB cada: sets de font texture sem controle.

**Listas / texto**

- Lista virtual com insert/remove de topo esquecendo de corrigir anchoredPosition → jumps.
- NGUI/loop lists posicionando via selectedIndex → misalignment por módulo.
- Instantiate de alta frequência de Prefabs contendo Text → picos de GC de mesh-array; switch para reuso.
- TMP perdendo outline/shadow num build → shader_feature keyword não-coletado.
- Zero-GC falhando só no Editor → cheque primeiro os blocos de debug code residuais.