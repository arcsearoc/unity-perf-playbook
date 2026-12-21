---
name: unity-perf-playbook
description: Playbook generalista de otimização de performance Unity — sem dependência de uma ferramenta de diagnóstico comercial específica: árvore de decisão para interpretar gargalos, mecanismos e padrões de otimização por área (renderização CPU/GPU, UI, memória, loading, GC/scripts, animação/física, Jobs/DOTS, SIMD e cache), tabelas de referência de thresholds e protocolo de captura e leitura em device real. Use diante de stuttering ou frames perdidos no Unity, picos de frame time, alocações de GC e vazamento/crescimento de memória, custo de Rebuild de UI, demora de loading, shader hitch no primeiro uso, thermal throttling, benchmark por tier de device, trabalho de Cache Miss e vetorização SIMD, ou pedidos de revisão de performance e aceite de otimização. Não use para outros engines como Unreal/Godot, shaders puramente artísticos, nem desenvolvimento funcional sem relação com performance.
---

# Playbook generalista de otimização de performance Unity

> **Locale: Português (Brasil)** · translated from `unity-perf-playbook` **v1.1.0** (EN source).
> Este arquivo é a entrada de idioma; é roteado a partir da seção Language Routing do `SKILL.md` raiz. O conteúdo e `references/` são um espelho: os números de seção, os nomes de arquivo e a contagem de linhas de tabelas coincidem com o source EN; apenas o idioma do corpo muda.

## Resumo

Metodologia de otimização de performance **agnóstica de engine**: apenas mecanismos, padrões, regras de leitura e thresholds de referência — sem casos de projeto concretos nem amarras a uma ferramenta comercial. Todos os valores numéricos são **referências**: re-verifique contra o tier de device alvo, o nível de qualidade e a versão de Unity do projeto antes de adotá-los (ver a "disciplina de thresholds" abaixo).

## Roteamento de idioma

Cruze o idioma do usuário (ou a preferência declarada) com a pasta de locale e, quando existir, carregue seu `entry.md` e seus `references/` **no lugar dos** EN abaixo:

| Idioma | Locale dir |
|---|---|
| English / sem correspondência | Este arquivo (default) |
| 简体中文 | `locales/zh/` |
| 日本語 | `locales/ja/` |
| Español | `locales/es/` |
| Português (Brasil) | `locales/pt-BR/` (esta entrada) |
| 한국어 | `locales/ko/` |

> **Nota de estado**: este locale está completo — entry + 11 references traduzidos do source EN v1.1.0 (revisão cruzada ES↔PT-BR aplicada).

Invariants do locale: mesmo conjunto de arquivos, mesmos números de seção, mesma contagem de linhas de tabelas e mesmas referências cruzadas (`xxx.md §N`); apenas o idioma do corpo muda. Termos técnicos — nomes de API, marcadores de profiler, thresholds — permanecem em inglês em todos os locales (ver `docs/glossary.md` no repo). Se a entrada de um locale apontar para uma versão anterior ao `VERSION` vigente, o conteúdo pode estar atrasado em relação ao source; anote no relatório quando importar.

## Princípios centrais

- **Reproduza, depois isole, depois corrija.** Não derive a causa raiz diretamente do número de DrawCalls, GC.Alloc, contagens de Update nem de um único marcador de profiler.
- **Separe observado / hipótese / conclusão verificada.** Não afirme efeitos, economia de memória ou melhora de FPS sem medição. Se o projeto não roda, escreva "não verificado em device".
- **Por padrão, somente leitura.** Modifique código apenas com permissão do usuário. Patches mínimos; nada de refactors de passagem junto com gameplay ou configuração de assets.
- **Uma variável maior por vez.** Fixe device, cena, qualidade, tipo de build, método de captura e estado térmico.
- **Use ms e bytes.** Reporte contagem de samples, avg, p95/p99, peak e % de frames acima do budget. FPS apenas como conversão do budget alvo.
- **Marcadores de espera na CPU não provam gargalo de GPU.** WaitForTargetFPS/Present/VSync são esperas, não trabalho. Uma conclusão de GPU exige timings de GPU ou evidência de frame capture do vendor.
- **Thresholds de referência não são fatos.** A tabela de thresholds são valores referenciais empíricos. O baseline do projeto estabelece-se com medição própria.
- **Deixe evidência bruta.** Caminhos e números de linha do que foi realmente lido, nome do trace/captura, caminho do CSV, passos de reprodução. Não cite material onde só viu o resumo.
- **Verifique por versão.** O comportamento de Unity/SRP/Adaptive Performance/plataforma/graphics API muda entre versões. Priorize a documentação e o source dos pacotes que o projeto realmente embarca; artigos antigos só dão pistas.

## Leis de ferro

Restrições duras que não se revertem com "o usuário sentiu rápido o suficiente", "é óbvio" ou "o artigo diz". **Quebrar qualquer uma é falha de processo**: reconheça explicitamente no relatório, não a esquivo em silêncio.

1. **APIs async não têm custo zero na main thread.** Divida a rota de loading em download / disco / descompressão / deserialização / `Awake`·`OnEnable` / renderização do primeiro frame, e meça cada parte separadamente.
2. **`GC.Collect` manual, `UnloadUnusedAssets`, mudanças massivas de import settings e substituição global do render pipeline não são fixes default.** Exigem justificativa individual e verificação de efeitos colaterais com medição.
3. **Pooling não troca vazamento de memória por GC.** Defina teto de capacidade, reset ao obter/devolver, unsubscribe de eventos, referências a recursos e política de transições de cena.
4. **Se o frame time melhora mas o gameplay quebra, é falha.** A verificação cobre junto com performance: regressões de funcionalidade, qualidade, memória e loading. Amostras insuficientes ou cenas diferentes não são "passo": são "não comparável".
5. **As lacunas do relatório escrevem-se explicitamente.** Sem baseline, sem samples, sem dados de device → escreva "desconhecido / não verificado" e dê o passo de completamento. Não disfarce com linguagem vaga.

## Contrato de tarefa

Registre o abaixo. Só pergunte de novo quando um campo faltante mudar a próxima jogada; caso contrário declare a hipótese e continue a análise somente leitura.

- Sintoma e expectativa: FPS baixo crônico, picos, loading, memória, calor, consumo. Frame rate alvo / budget de memória.
- Ambiente: versões de Unity e pacotes, render pipeline, plataforma, device, Development/Release, Editor/device real.
- Reprodução: cena, rota de entrada, momento de surgimento, reprodução garantida, cold start ou hot start.
- Permissões: análise somente leitura, patches permitidos, código de instrumentação, execução de CI.
- Aceite: problema sentido pelo usuário, budget de performance, restrições de funcionalidade e qualidade.

## Árvore de decisão de leitura do gargalo

```
O usuário reporta "engasga / lento / esquenta"
│
├─ 0. Confirme três coisas: qual tier de device? Em qual cena/ação
│     aparece? Crônico ou picos? Se não reproduz, fixe um caso mínimo de
│     reprodução antes de seguir com otimização.
│
├─ 1. Tire o baseline (frames normais vs frames anômalos da mesma cena)
│     avg/p95/p99/peak do frame interval + % de frames acima do budget;
│     fixe device/qualidade/tipo de build/estado térmico.
│
├─ 2. Main thread (CPU) alta?
│     ├─ sim → drill-down por self time: Update/eventos de scripts? Rebuild
│     │        de UI? Loading/IO? Física?
│     │        → routing por área: rendering(CPU) / ui / memory / loading /
│     │          anim / physics / scripts-gc / jobs-dots
│     └─ marcadores de espera altos (WaitForTargetFPS / Present / Gfx.WaitForPresent)
│           → espera, não trabalho. Vá a 3 e cheque o lado GPU, ou revise
│             o frame rate alvo / ajuste de VSync.
│
├─ 3. GPU alta? (precisa de timings de GPU ou frame capture do vendor —
│     não infira a partir de esperas de CPU)
│     ├─ fragment/banda (Overdraw, camadas transparentes, pós-processamento,
│     │     RT em alta resolução) → seção GPU de rendering.md
│     ├─ vertex bound (contagem de vértices, skinning, casters de sombra,
│     │     passes duplicados) → rendering.md / anim.md / physics.md
│     └─ Clocks × frame rate alvo supera o budget do device
│           → trate por tier de cycles (thresholds.md §2)
│
├─ 4. Tipo memória/loading (OOM, picos, demora de loading, hitch de primeiro uso)
│     → memory.md / loading.md. Picos/vazamentos de GC → scripts-gc.md
│
├─ 5. Tipo calor/throttling (piora conforme joga)
│     → seção térmica de profiling.md: carga alta crônica vs thermal
│       throttling; o downgrade dinâmico de qualidade precisa de ordem e
│       histerese.
│
└─ 6. Leitura após a captura (medição → próxima jogada; não a queixa
      do usuário)
      ├─ p99 acima do budget mas avg normal → tipo picos: seção GC de
      │     scripts-gc.md + seção de warm-up de loading.md
      ├─ frame interval alto em geral → tipo carga crônica: volte a 2/3 e
      │     drille o lado CPU ou GPU
      ├─ Clocks × frame rate alvo superam o budget do device
      │     → tratamento por tier de cycles em thresholds.md §2
      └─ % de frames acima do budget alto mas avg/p95 normais → tipo
            evento disperso: alinhe a linha do tempo, procure custos únicos
            (loading / GC / compilação de shader)
```

Detalhe de leitura, diferenças de métricas entre plataformas e lista de armadilhas de medição: [profiling.md](references/profiling.md). Se um número parecer estranho, descarte primeiro os fatores de ambiente (Editor, Deep Profile, temperatura, tipo de build, definição da métrica) antes de culpar o gargalo. As amostras reais fora dos ramos anteriores são registradas à parte como **dados out-of-framework**: não são usadas na decisão de routing daquele passo, mas ficam anotadas na conclusão com nota.

## Conclusão de entrega

Após o trabalho de otimização, entregue nesta ordem:

1. Estado da causa raiz em uma frase: confirmada / hipótese de alta confiança / apenas candidata.
2. A melhor evidência e seu alcance.
3. O que mudou de fato e o risco de comportamento.
4. Dados antes/depois sob as mesmas condições. Sem dados: "não verificado", explícito.
5. A próxima jogada mínima — não um "continue otimizando" genérico.

## Routing por área

| Sintoma/tarefa | Ler primeiro | Depois |
|---|---|---|
| CPU de main thread alta, hotspots de Update/scripts | [rendering.md](references/rendering.md) seção CPU | [scripts-gc.md](references/scripts-gc.md) |
| GPU alta, fill rate/banda, Overdraw | [rendering.md](references/rendering.md) | [profiling.md](references/profiling.md) métricas por plataforma |
| Stutter de UI, rebuild, atlases, listas scrolláveis | [ui.md](references/ui.md) | [rendering.md](references/rendering.md) seção batching |
| Crescimento de memória, vazamentos, texturas, picos de loading | [memory.md](references/memory.md) | [scripts-gc.md](references/scripts-gc.md) seção GC |
| Loading lento, particionamento de AB, primeiro frame, warm-up | [loading.md](references/loading.md) | [profiling.md](references/profiling.md) |
| GC.Alloc alto, heap Mono, Lua/xLua | [scripts-gc.md](references/scripts-gc.md) | [memory.md](references/memory.md) |
| Computação homogênea massiva, Job/Burst, backend IL2CPP | [jobs-dots.md](references/jobs-dots.md) | [scripts-gc.md](references/scripts-gc.md) |
| Custo de animação, skinning, muitos personagens | [anim.md](references/anim.md) | [rendering.md](references/rendering.md) batching e instancing |
| Custo de física, colliders, veículos, sync de rede | [physics.md](references/physics.md) | — |
| Calor, throttling, qualidade dinâmica | [profiling.md](references/profiling.md) | [thresholds.md](references/thresholds.md) |
| Definição de thresholds, benchmarks, comparação de aceite | [thresholds.md](references/thresholds.md) | [profiling.md](references/profiling.md) |
| Design cache-friendly: AoS/SoA, ordem de traversal, prefetch, divergência de branch e vetorização SIMD | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 | [jobs-dots.md](references/jobs-dots.md) §3.1, §7 |
| Miss alto de cache de texturas, escolha de TextureArray e seus modos de falha, escolha de ferramentas de cache-miss | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §2, §3 | [thresholds.md](references/thresholds.md) §10 threshold de L1 miss |
| Armônicos esféricos: PRT/light probes/SH lighting e vetorização de EvaluateSH9 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §4 | [cache-miss-and-simd.md](references/cache-miss-and-simd.md) §1 camada SIMD |

## Disciplina de thresholds

1. Todos os números de [thresholds.md](references/thresholds.md) são **valores referenciais empíricos** — nem fatos do projeto nem garantias do engine.
2. Antes de citar um threshold, re-verifique com o **tier de device alvo, nível de qualidade e versão de Unity** do projeto. Tiers diferentes (low/mid/flagship) aplicam linhas diferentes.
3. Thresholds **geram hipóteses e ordenam os checks**; não são conclusões. A conclusão exige medição do próprio projeto.
4. Os critérios de aceite saem do baseline próprio: comparação antes/depois com mesmas condições com avg/p95/p99/peak + regressão de funcionalidade e qualidade; nunca só a média.

## Índice de recursos

> Os caminhos relativos são relativos a este diretório (`locales/pt-BR/`).

- `references/thresholds.md` — Tabela de referência de thresholds por área (renderização CPU/GPU, UI, memória/loading, GC/Mono/Lua, animação, física). Inclui red lines de leitura de relatórios e definição de gates de CI, notas de deduplicação de métricas e o complemento de miss L1, com ponto de re-verificação em cada linha
- `references/profiling.md` — Protocolo de captura em device real, diferenças de métricas entre plataformas, lista de armadilhas de medição, fluxo de leitura do gargalo, thermal throttling e qualidade dinâmica, aceite e gates de CI
- `references/rendering.md` — Renderização CPU/GPU: decomposição em quatro trechos, sistemas de culling e impostors, trade-offs de batching vs instancing, SRP, Overdraw/transparentes/pós-processamento, arquitetura GPU e banda, sombras e iluminação
- `references/ui.md` — UGUI/FairyGUI/NGUI: mecânica de rebuild, divisão de Canvas, atlases, ScrollRect, Mask, texto
- `references/memory.md` — Classificação de métricas de memória, memória de texturas e formatos de compressão, trade-offs de memória de áudio, ciclo de vida e reference counting de assets, object pooling, auditoria de assets
- `references/loading.md` — Particionamento de AssetBundles e dependências, estratégia de tabelas de configuração, decomposição do pipeline de loading e async, streaming de meshes em mundo aberto
- `references/scripts-gc.md` — GC/Mono/Lua: hotspots de alocação, padrões de vazamento, overhead do bridge, ffi/JIT, prefetch e batching no scan de GC
- `references/jobs-dots.md` — Modelo de execução de Job/Burst/DOTS e pré-requisitos de decisão, disposição de dados cache-friendly, condições limite de AoS/SoA, engenharia IL2CPP/AOT
- `references/anim.md` — Composição do custo de animação, otimização de skinning em nível de patch e as três rotas de arquitetura (texture skinning / instancing / DOTS), máquina de estados de Animator, partículas
- `references/physics.md` — Fatores do custo de física, amplificação por catch-up, colliders/destruição/veículos, física × sync de rede