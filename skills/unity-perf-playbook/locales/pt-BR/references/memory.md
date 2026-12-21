# Playbook de Otimização de Memória do Unity

> Metodologia genérica, não amarrada a um projeto específico. Todos os thresholds são valores de referência empíricos e devem ser revalidados contra medições do projeto.

## ① Taxonomia de Métricas de Memória

### 1.1 As quatro camadas

Unity é um engine rodando sobre um sistema: os corpos dos assets vivem no lado Native/gráficos, enquanto o heap Mono guarda apenas objects "shell" leves (os dados de pixels de uma Texture não estão no Mono — o header de Class está). Lê memória separando primeiro as quatro camadas, só então falando de otimização:

1. **Heap Mono (alocações managed)**: objects do lado C#/Lua. Olha Total / Used / Reserved: Reserved subindo de forma estável = sinal de leak; GC só amplia o espaço livre, nunca devolve o total. Se o heap pode encolher depende do backend (conclusão empírica): Mono 2.x só cresce; .NET 4.x e IL2CPP podem encolher mas não com frequência, e a camada de sistema (PSS) não necessariamente acompanha para baixo de imediato.
2. **Memória Native**: alocações C++ do engine e de plugins third-party — Mesh, Font, áudio, cópias CPU de textures R&W, Materials, corpos de Shader, etc.
3. **Recursos gráficos (GfxDriver)**: majoritariamente textures + buffers de vértice/índice, excluindo RenderTargets e buffers de nível de driver; alocados pelo driver da GPU no device, com vendors dividindo convenções de forma diferente (GL mtrack / Gfx dev variam por chip e versão de OS; algumas versões contam em dobro, inflando as leituras).
4. **Memória de sistema**: iOS lê Footprint (= Dirty + Compressed, a métrica recomendada pela Apple); Android lê PSS (páginas compartilhadas rateadas; VSS ≥ RSS ≥ PSS ≥ USS). A camada de sistema é o juiz final.

### 1.2 Conversão cross-convenção e regras de leitura (valores de referência empíricos)

- O crescimento de PSS é cerca de **1.5–2×** o crescimento registrado pelo engine: uma texture +4MB no engine pode ser PSS +6–8MB, decidido por OS e driver.
- **Profiler flat enquanto PSS continua subindo** → leaks fora do engine (libs third-party / Lua VM / plugins nativos) — o Profiler não enxerga as alocações deles.
- PSS acima de Reserved é normal; se aproximando de 2× sugere libs third-party oversized.
- Leitura da view detalhada: **Assets grandes = muita carga/referência; Scene Memory grande = muita instanciação/new** — direções de otimização diferentes (um asset pode ser referenciado sem ser instanciado, então Mesh aparecendo dos dois lados é normal).
- View de migração de memória de Shader: no CreateGPUProgram o corpo Native vira dados no lado GPU — Shaders caindo na lista de recursos enquanto o GFX da camada de sistema sobe é migração normal, não leak.

### 1.3 Distinguindo pico, residência e leak monótono

- Três formatos: **pico** (uma grande alocação única empurrando para cima sem voltar), **residência** (reuse legítimo residente/cache de carga), **leak monótono** (curva de ciclo de vida que só sobe).
- Dois mal-entendidos de julgamento: ① memória não caindo totalmente entre entradas/saídas de cena (+40 voltando a 30MB) ≠ leak; ② Profiler caindo normalmente mas PSS não caindo ≠ leak (política de cache do OS e mecânicas do LMK).
- Método recomendado: curvas de **ciclo de vida** dos assets + **comparação de pares de cenas** (mesma cena: compara deltas; cenas diferentes: os assets comuns são todos residentes intencionais?) + **alternando entre** duas cenas para ver se a flutuação do PSS assenta; suspeitos de crescimento sustentado são leaks de plugins third-party (mais provável que o engine em si).
- **Um cache de container manual nunca Cleared** é a causa principal de curvas "sempre crescentes" — uma vez referenciado por um container, toda API de unload vira no-op.
- **Contagem peak > 1** significa redundância suspeita (o mesmo asset presente múltiplas vezes num frame); na prática 2–3 cópias são altamente suspeitas — mesmo com impacto de memória pequeno, atrasam o loading.

### 1.4 Orçamento e tiers de risco de OOM (valores de referência empíricos; verifica no device)

Devices mid-range têm ~4–6GB de memória utilizável, mas um único processo ainda tem tetos duros:

- **iOS**: Footprint se aproximando da linha do Limit → memory warnings → morto após warnings repetidos sem alívio (política opaca; a única alavanca é baixar o Dirty). Linha de crash medida ~1.8GB em devices 4GB+ (levantável via entitlement). Fatia de crash dentro do mesmo tier de RAM é ~50%–80%, maior com mais RAM — define red lines por tier do modelo mais baixo suportado.
- **Android**: o LMK mata processos por prioridade oom_adj; requisitos de canal frequentemente exigem PSS <200MB.
- **Red lines do lado engine**: Reserved Total <150MB (para o pacote inteiro ficar <200MB após as libs de sistema); sub-alocação de referência: textures 50 / meshes 20 / animation clips 15 / audio clips 15 / **heap Mono 40** / outros 10 (MB); pico mobile Total Mono <40MB. Erra no estrito durante o desenvolvimento.
- Alocações individuais de heap **>2MB merecem cautela, >8MB devem ser evitadas** — inflam o pico e não voltam.

## ② Textures, Áudio e Compressão

### 2.1 Por que comprimir: a conta dupla de memória e bandwidth

Compressão de texture resolve duas coisas: **memória** (RGBA32 é 4 bytes/pixel; 2048² é 16MB) e **bandwidth** (a culpada do calor, o gargalo do barramento). A essência algorítmica é "quantização vetorial com perdas de taxa fixa": blocos de pixels 4×4 codificados em blocos de bytes fixos (comumente 2–8bpp); a codificação pode ser lenta (uma vez no pack time) mas a decodificação deve suportar acesso aleatório a qualquer pixel — por isso PNG/JPG não servem direto como formato de texture.

### 2.2 Famílias de formato e decisões de seleção

- **Família ETC** (padrão Android): ETC1 4bpp sem alpha; ETC2 precisa de ES3.0/GL4.3+, RGBA 8bpp, cutout alpha 1-bit 4bpp; devices antigos (GLES2.0) sem ETC2 caem para RGBA32 em runtime — perdendo **4× tanto em memória quanto em loading**.
- **Família DXT/BC** (PC/Windows): BC1/BC3 comuns; BC7 qualidade maior mas decodificação mais pesada.
- **PVRTC** (tradição Apple/PowerVR): não block-based — mix de baixa frequência + modulação, a partir de 4bpp; sua natureza de baixa frequência o torna **inapto para maps de detalhe de alta frequência**; suporte NPOT limitado (regra da Apple).
- **ASTC** (default universal moderno): blocos de 128-bit, blocos de pixels 4×4–12×12 variáveis (3:1–27:1), suporta alpha/HDR/NPOT, sem empecilho de patente; cobertura alta em Android 5.0+, iOS A8+. Tempo de decode levemente maior.

**Regras de seleção (referência medida em mobile)**:

| Uso | Recomendação |
|---|---|
| Cor sem alpha | ASTC 8x8 (~45% menor que 6x6, qualidade ainda acima do ETC2 4bpp) |
| Normal maps | ASTC 5x5 (4x4 para casos exigentes; nota: algumas medições favorecem ETC2 4bpp — self-test) |
| Rostos/chão, alta demanda | ASTC 6x6 |
| Com alpha (efeitos/UI) | ASTC 5x5 (4x4 para casos exigentes; canais alpha esparsos podem cair para ETC2 8bpp) |

- **Disciplina de alpha**: seta o Import Alpha Source como None em imagens sem necessidade de alpha — a qualidade então matcheia 24-bit; cuidado com o fill default — com default "preto", o ETC lê A=0 enquanto o **ASTC lê A=1**; os defaults do Shader devem casar.
- **Packaging por plataforma**: embaralha formatos iOS e Android separadamente; misturar compromete as duas pontas; com qualidade próxima, prefere compressão de hardware a RGBA16.
- **Prefere POT**: potências de duas são melhores para block storage; NPOT funciona em formatos com suporte de hardware mas estica/padded internamente.

### 2.3 O padrão de conta de bandwidth do ASTC

Uma leitura ASTC de 16 bytes cobre mais texels (RGBA32 na mesma largura cobre só 4), e as taxas de cache hit saltam — **trocar tempo de decode por bandwidth é um bom negócio**, especialmente em SoCs mobile sensíveis a bandwidth. Aviso de contra-exemplo: alguns modelos low-end soft-decodeiam certo ASTC e crasham ou degradam — testing de cobertura de devices necessário.

### 2.4 Ganhos de Mipmap > compressão: calcula antes de escolher

- Mipmapping custa **×1.33** de memória (o adicional), mas a amostragem com level-skipping corta bandwidth e sobe os cache hits — **para textures de cena 3D, o ganho combinado de Mipmap geralmente excede um formato de compressão mais agressivo**.
- **Textures de UI raramente precisam de Mipmaps**: habilitá-las desperdiça 1/3 de memória e atrasa o loading; ordena por Mipmap nas auditorias para achar imagens de UI.
- **Essenciais de Texture Streaming** (avançado; muitas armadilhas): precisa ser habilitado **em código** (o checkbox do Editor falha no device); o Budget defaulta 512MB mas configura dentro de ~200MB em mid/low-end — e Budget não é um teto; **Max Level Reduction tem prioridade sobre Budget** (setar 2 derruba Mip0/1 no máximo); só afeta assets Gfx-side carregados imediatamente de AB/Resources (cópias CPU R&W não afetadas); desabilita para UI e anexa controllers só às câmeras de cena; o unload é disparado passivamente (puxar a câmera de volta não downgradia de imediato — fácil de ler como bug); adoção tardia no projeto é arriscada — avalia com cuidado.

### 2.5 Definição de pixel density e governança de textures over-spec

- **Definição de pixel density**: o tamanho de texture que um Cube de um metro cúbico deveria usar — **define cedo na produção da cena**, escrito na spec de arte, evitando apagincio por texture depois.
- Ordem de governança: **redundância primeiro, formatos segundo**. Primeiro checa peaks de contagem 2–3 (packing duplicado), depois formatos: RGBA16 de alta resolução → compressão de hardware quando a qualidade permite; uma única texture 2048² chega a 16MB enquanto um mesh de cena de 60.000 triângulos frequentemente fica abaixo de 10MB — textures são a pesada de memória (memória de asset 70%+ do total, por convenção).
- Alvo empírico: sub-alocação de textures mobile ≤50MB (um caso medido governado de 87MB para abaixo de 50MB).
- **Read/Write dobra textures** (cópia CPU); desliga globalmente só quando não é preciso; Crunch encolhe o disco mas R&W igualmente soma uma cópia descomprimida.

### 2.6 Armadilhas de NPOT e degradação (convenções de device)

- **ASTC + Mipmap + NPOT** degrada para RGBA32 em alguns devices — memória **×4** (conclusão pacificada); os limites de NPOT do PVRTC são regras de plataforma.
- Dupla armadilha Alpha8/R8: sem suporte em versões baixas → fallback RGBA32 ×4; problemas de misdentificação de Swizzle em alguns modelos Mali também ×4.
- Aritmética extrema: um 300² subido a 512² ETC2-RGBA pode exceder um 300² RGBA16 — faz a conta antes de upgradar.
- Cubemap = 6 Texture2Ds para a contabilidade; a memória é independente do tamanho do arquivo fonte, determinada só por **contagem de pixels × formato**.
- A memória de textures do Editor Profiler roda ~2× a do device — toda aritmética de formato lê no device.

### 2.7 Memória de áudio e trade-offs de formato

Áudio é uma sub-alocação fixa dentro do Reserved Total (~15MB de referência empírica), com o grosso em samples decodificados e banks de middleware:

- **Tiers de Load Type do áudio built-in**: **Streaming** = memória minúscula mas mais CPU; **Decompressed On Load** = efeitos curtos tocados com frequência em combate (quando memória não é o gargalo, protege a CPU primeiro); default geral = desmarca Preload Audio Data, Android por plataforma com Override + Streaming. Música (BGM) não tocada imediatamente: checa Load In Background.
- **Dicotomia de formato**: WAV serve a efeitos curtos (menor memória sob as opções Compressed in Memory e Vorbis); MP3 serve música de fundo mais longa (pacote menor) — **tamanho de pacote e memória não podem ser ganados ambos**; trade off entre tamanho de pacote / memória / velocidade de load / pressão de runtime.
- **FMOD**: no Android, LoadBank com um bank path não iniciando com `file:///android_asset` faz loading bloqueante e aloca heap pesado — carrega via paths de streaming; sem loadSampleData o metadata do próprio bank é pequeno (as alocações de heap de áudio do projeto inteiro comprimem para a escala de 1–2MB), com samples em streaming. O unload com reference counting do RuntimeManager não necessariamente descarrega todos os banks — antes de hot updates, clearbank tudo, então carrega.
- **Wwise**: três determinantes do crescimento de memória — versão (disponibilidade do gerenciamento dinâmico de memória), modo de leitura do asset (lido na memória conta; leituras de stream passam por IO e não), escolha do codec; os três visíveis no Profiler que ele traz. Alta frequência de trigger / resposta rápida pede: PCM/ADPCM; Vorbis pode adicionar latência do tempo de processamento de CPU; streaming de arquivos longos pode usar Zero Latency + prefetch maior para cortar latência (prefetch excessivamente longo em arquivos curtos na verdade erroa).
- **Leitura**: a memória de áudio aparece separada sob a entrada FMOD na view Simple do Profiler e conta na fórmula de sub-alocação do Reserved Total (1.4); o lado Lua/managed não a escuta — para crescimento de áudio, checa primeiro as convenções de sistema e o Profiler do middleware.

## ③ Ciclo de Vida de Assets e Reference Counting

### 3.1 Identidade em três camadas e o modelo de quebra de elo

- Três camadas de identidade: **GUID** (arquivo em disco) → **LocalID** (posição dentro do pacote) → **InstanceID** (object em runtime).
- `AssetBundle.Unload(false)` quebra o elo LocalID→InstanceID: os objects sobrevivem mas perdem a casa — **recarregar o mesmo asset reconstrói um segundo InstanceID** — deixando os objects velhos sem limpeza, produzem "textures fantasma / assets duplicados".
- Um AB de dependência e seus usuários precisam estar em memória juntos (assets dependentes são endereçados via o SerializedFile do pacote de dependência) — "carregar e imediatamente Unload(false) o pacote de dependência" está errado; o sintoma clássico é efeitos perdendo texturas após algumas entradas de view.

### 3.2 Seleção de unload: false / true / RUUA

- **Unload(false)**: quebra elos, mantém objects. Economia de memória limitada, duplicatas de re-load fáceis, e uma referência C# o torna "leaked" (RUUA não salva objects referenciados).
- **Unload(true)**: destrói os objects também — caro (cada object vivo é Destroyed); pacotes de cena não podem descarregar de imediato.
- **A virada de consenso da era LZ4**: sob LZ4 a memória que Unload(false) retém é minúscula (leituras só de header, sem descompressão total), então false economiza pouco enquanto os custos de duplicata e hitch sobem — **recomendado: reference counting auto-gerenciado + Unload(true)**.
- Ordem de release: `Destroy objects → AB.Unload → UnloadUnusedAssets`.
- **Pacotes de dependência não descarregam de imediato**: carrega todas as cenas → LoadLevelAsync → Unload unificado, desde que nada mais dependa deles depois.

### 3.3 Essenciais do framework de reference counting

- Entrada unificada de load/unload + reference counting (governa até load sites espalhados); **o mesmo asset é carregado exatamente uma vez, sempre**.
- **Delay de release de alguns segundos após as contagens zerarem** para prevenir thrash de fronteira (load/unload repetido através de transições de cena).
- Sistemas endereçados (estilo Addressables) precisam parear Release/Handle: referências que nunca passaram pelo fluxo de Load (ex.: um Sprite referenciado direto dentro de um Prefab) fazem o Release reportar "not previously aware"; ReleaseInstance em instances no fim só Destroia.
- Dois padrões de timing de unload: fazer poll de uma fila frame-spread; ou varrer ativamente X segundos após as contagens reachessem zero.

### 3.4 O custo real do RUUA (Resources.UnloadUnusedAssets)

- No fluxo de cinco etapas, "varredura de referências estáticas + marking de dependências" juntos tomam ~90% do tempo; uma chamada única roda **300–2000ms**.
- **"Async falso"**: frame-spreading só divide a etapa de Cleanup; a etapa de marking permanece uma pesada de frame único.
- Timing: o LoadScene carrega um internamente — chamar manualmente logo depois duplica; uma vez após descarregar uma cena antiga additive é razoável; estilo MMO a cada **5–10 minutos** basta; chamadas regulares de alta frequência (até metade de um frame) são uma culpada comum de tempo de loading.
- **Chamar RUUA dentro do callback de lowMemory é um erro comum** (alocar mais objects temporários de volta backfira) — usa UnloadAsset / Unload(true) direcionados para emergências de low-memory.

### 3.5 A família de semânticas de unload e a lista "não descarrega"

- Deletar um GameObject **não deleta** seus materials e textures; igual para DestroyImmediate — Destroy manual ou espera pelo RUUA.
- `UnloadAsset` só atua sobre **assets raw em disco**: descarregar um Sprite não toca sua Texture; textures sactx geradas dentro de um SpriteAtlas não podem ser descarregadas (única forma: limpar referências então RUUA, ou packar o atlas standalone e Unload(true)).
- Texture/Mesh/Material criados por `new` no code não morrem com o GO — Destroy explícito necessário.
- Meshes temporários de partículas mesh-emitting não têm referências — RUUA only.
- **Não é um fix default**: memória sobe → recorre a `GC.Collect + UnloadUnusedAssets` — GC não baixa o total do Mono, só amplia o espaço livre; RUUA pode tomar segundos por chamada e não salva objects referenciados; ambos tratam sintomas — faz análise de referência e ciclo de vida primeiro.

### 3.6 Gestão de residência e localização de leaks

- Legitimar residência: assets de cena de login/fonts/Shaders e outros residentes precisam de gestão **consciente**, não abandonada — assets de cena de login frequentemente vivem tanto num AB quanto sob referência direta do fluxo de startup, naturalmente duplicados.
- Três sondas de leak: tendência de ciclo de vida / delta do mesmo tipo, iguais de tipos diferentes / comparação de samples cross-frame; long tests ao menos tão longos quanto sessões reais de player.
- Não descarte leaks como "pequenos"; a localização no lado Mono usa snapshot diffing + reverse call stacks (frames top 1–3 mapeiam direto para código).

## ④ Object Pooling e Gestão de Instâncias

### 4.1 Duas leis de ferro dos pools

- **Teto de pool**: pools precisam de limites de capacidade (ex.: Mesh de cena governado desde 200MB — regra um);
- **Limpeza por timeout**: instances em idle que expiram são reclamadas de volta à memória, não encalhadas para sempre (regra duas).
- Um pool que só admite é um pool de memória disfarçado de pool de objects.

### 4.2 Reset completo

- Voltar ao pool ≠ só desabilitar o GameObject: subscrições de event/delegate, coroutines, referências cross-object, e campos de cache temporários devem todos ser limpos no caminho de retorno — senão o pool também é uma fonte de leak.
- O caminho de take também precisa inicializar completamente — não depende do "estado em que foi deixado".

### 4.3 Referências cross-scene

- Quando objects de pool sobrevivem através de cenas, os **assets in-scene** que referenciam (textures/Mesh/materials) viram invasores após a cena descarregar — ou os libera no retorno do pool, ou os lista como residentes no lado do asset.
- Referências de static / singleton / DontDestroyOnLoad travando o heap são fontes comuns do "Mono só cresce"; quando pools ficam em containers estáticos, dá aos containers um timing de Clear.
- UI poolada que só hideia sem SetActive ainda conta seus vértices no Mesh de UI compartilhado — controla via SetActive (ou desabilitando o Canvas).

### 4.4 Instanciação vs referências compartilhadas vs instâncias de Material

- Assets referenciáveis (Mesh/Texture/Material) renderizados muitas vezes precisam só de mais Renderers compartilhando uma cópia; **Instantiate e new são o que produzem deltas de Scene Memory**.
- Mudar uma propriedade de Material em runtime auto-instancia o material — quando necessário, **pré-builda alguns Materials e swapa em runtime** em vez de mudar propriedades; mantém o count de materials instanciados <10 — centenas puxam para baixo a eficiência de marking/unloading.
- Buffers grandes (byte[]/classe MemoryStream) deveriam ser poolados: são pesados de GC Alloc e propensos a fragmentação ambos.

## ⑤ Auditoria de Assets e Checks de Pre-build

### 5.1 Só reporta, não auto-fixa

Ferramentas de auditoria existem para **produzir relatórios + pistas de localização**; as decisões de fix ficam com humanos:

- Auto-rewrite (resetando BundleName, mudando referências, limpando meta) é arriscado — sob agrupamento de atlas, Prefabs aninhados, coleta de SVC etc., auto-Fix pode fazer dano; as mudanças da ferramenta devem ser enumeráveis e reversíveis.
- Relatórios ordenados por "suspeição": peaks de contagem, ciclos de vida não-decrescentes, listas over-budget, poluição de dependência — cada um com localização por reference chain.

### 5.2 Checklist (roda a cada build)

- Lado de asset: redundância de count-peak >1; leaks que não caem através de switches de cena; textures over-spec (tamanho × spec de density, formato, Mipmap mal-habilitado, R&W); risco de degradação NPOT/canal único; tamanho e trimming de font; residência de config table (≤20MB); redundância de ShaderLab/Shader built-in (Import Materials default materials, âncoras Default-Material).
- Lado de packaging: análise de dependency tree (assets comuns standalone? assets de alto fan-in pegando o fogo cruzado? inventário de implicit packing); count de ABs e distribuição de tamanho por pacote; estimativas de header memory.
- Lado de cena: totais de Lightmap e planos de loading segmentado; RT/Depth textures das câmeras todas habilitadas?; contagens de triângulos de Max Particle e Mesh embutidos das partículas.

### 5.3 Ideias de CI gate

- **Rodar uma comparação de detecção com todo build** (figuras de indústria mostram ABs com redundância podendo chegar a ~1/5 — humanos vão perder alguns); os gates mantêm poucas métricas duras: nova redundância > threshold avisa, fatia de capacidade de redundância >2% bloqueia, Reserved Total / pico Mono sobre a red line bloqueia.
- Specs de arte precisam de um **princípio de detectabilidade**: uma spec que não pode ser checada programaticamente não é spec — pixel density, tiers de tamanho de texture, specs de atlas (quadrado + potência de duas) todos script-Validados.
- Baselines mantêm headroom: escolhe o tier alvo por scores de benchmark devices, e seta as red lines 10%–20% acima dele.

## ⑥ Checklist de Armadilhas Comuns

**Lightmaps & iluminação**

- Mundos abertos bakeando **centenas de Lightmaps não podem todos ser carregados** (a memória explode direto) — **carrega em segmentos** por coordenadas, com cache LRU em travessias de fronteira (capacidade dimensionada pelos blocos piores-case entrados/saídos de uma vez).
- Com múltiplos chunks numa cena, os índices de cada chunk começam em 0: precisa de uma tabela de índice global (um ScriptableObject segurando um array de paths, subscrito = índice global), resetando os arrays de Lightmap no load/unload de chunk.
- Armadilha um: atribuir `LightmapSettings.lightmaps` direto não surte efeito — **newa um array**; armadilha dois: **um slot de índice vazio 0 escurece a cena inteira** — preenche o slot 0 com qualquer texture existente e checa a cada load/unload.
- Ao gerir Lightmaps manualmente, nota: os dados de mesh mergeados do Static Batching vivem no LightingDataAsset — só os parâmetros do Renderer dão UVs errados; Combine manual recomendado.
- Banding de cor de Lightmap no Android: EXR auto-converte para baixa precisão sem aviso; causa raiz = textures de baixa luminância + bake de alta luminosidade; fix = bake na luminosidade padrão (~187).
- Lightmaps suportam Streaming mas regenerar o lighting reseta as configurações; a marcação Static Batch gera dados mergeados extras inflando o AB — batching manual post-load troca tempo por espaço.

**Medição & leitura**

- Inflação de memória do Editor (uma entrada grande "Unity" é normal), memória de texture do editor ~×2, convenções de Streaming Editor 300MB vs device 30MB — **tudo lê no build de shipping no device**.
- Para leaks, lê **itens de contagem**, não só tamanhos de memória: uma vez um total de Sprite de só 20MB com contagens disparadas mascarou a verdadeira culpada de 300MB no GfxDriver.
- Mnemônico: **GfxDriver subindo enquanto Textures/Meshes ficam flat → a camada de código continua criando** (investiga Auto Graphics API → GPU Instancing → condicionais classe runtime Sprite.Create).
- O mesmo bug aparece diferente cross-GPU (um disparando, um flat) — aparências de device não são confiáveis.
- O tamanho do Mesh de UI compartilhado = **contagem total de vértices de todos os elementos de UI ativos**; amplificadores: imagens Tiled, texto Outline (×5), estilos RichText; um componente Canvas desabilitado desaparece do Profiler mas ainda conta.
- Partículas mesh-emitting são limitadas por exatamente três coisas: contagem do componente de partícula, Max Particle, contagem de triângulos do Mesh; o crescimento pode exceder "contagem × memória por Mesh", sem API de unload direcionada.
- Contabilidade de RT: depth24 na verdade contém 8-bit de Stencil — conta (4+4) bytes/pixel; o trio de RT = desabilita Color/Depth Texture de câmera não usados, ARGB32→R11G11B10, downsample de Bloom.

**Miscelânea de runtime**

- `Debug.LogWarning` é um "maior leak de memória" comum: strings de log acumulam num índice global.
- RUUA dentro do callback de lowMemory backfira; usa unload direcionado.
- **Fonts de fallback não usados na chain de Fallback do TMP todos entram na memória** — após confirmar que a font primária basta, limpa as três configurações de Fallback.
- Fonts dinâmicas buildando Font Textures por character hitch: cresce a font texture no startup com os caracteres reais do projeto (usa a lista de caracteres do projeto, não milhares de caracteres comuns).
- Assets de cena de login e dependências in-AB são naturalmente duplicados (fonts mais típicos): aparra os character sets por cena.