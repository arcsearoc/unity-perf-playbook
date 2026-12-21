# Playbook de Otimização de Performance de Scripts & GC

> Um playbook de otimização de performance para a camada de scripts managed do Unity (C# / Lua): hotspots de CPU e alocação, mecânicas de GC, leaks do heap Mono, bridging Lua, caminhos de alta performance via ffi, e mal-entendidos comuns. Sem dependência de diagnósticos comerciais — cada princípio e técnica de localização aterrissa com o Unity Profiler, Deep Profiler, e instrumentação customizada.

## 1. Hotspots de CPU e Alocação Managed

### Mede primeiro, age segundo

A otimização da camada de scripts tem três eixos de medição ortogonais, todos compartilhando a metodologia "dividir por função + localização por stack reverso":

1. **Tempo de CPU**: stacks de chamadas de função (módulo CPU do Profiler ou dados por frame do Deep Profiler).
2. **Alocações de heap**: stacks de chamadas de alocação (coluna GC Alloc / view de alocação do Deep Profiler).
3. **Residência de referência de objetos**: contagens de objetos, tamanhos, e raízes de referência em snapshots (vê §3).

Custo de código managed aparecendo no Top 20 de tempo de CPU ou num relatório de alocação exige atenção. Duas técnicas gerais de localização:

- **Análise de stack reverso**: um stack direto precisa de dezenas de níveis abertos antes da sub-função realmente pesada aparecer; trocar para reverso (fazendo a sub-função profunda mais cara emergir no topo) acerta o bottleneck direto. Aplica-se tanto à análise de CPU quanto à de alocação de heap.
- **As três olhadas na alocação de heap**: ① olha os peaks de alocação; ② olha alocações sustentadas — alocações por frame acumulam rumo ao GC mais facilmente e rankeiam primeiro em prioridade; ③ em ordem reversa, olha nós pais com fatias altas de alocação.

**Benchmarks da indústria (referências empíricas; re-valida por device alvo)**: Top 10 funções do stack de chamadas de alocação, alocações managed combinadas < 50MB por 10k frames; uma única alocação de uma única função >2MB merece cautela, >8MB deve ser evitada (fatal). Conversão de taxa de alocação: 1KB/frame de alocação temporária @60fps ≈ 3.6MB garbage/minuto — inaceitável em devices de baixa memória.

### Candidatos e métodos de confirmação

| Candidato | Confirmação | Tratamento mínimo |
|---|---|---|
| Update/event/coroutine único com self time alto | markers customizados para dividir etapas; confirma contagem de instances e frequência de chamada | down-clock, reduz trabalho, ou troca o algoritmo; não só move o método |
| Muitos callbacks de MonoBehaviour | separa custo de callback do engine do trabalho real de script | gestão consolidada ou habilitação on-demand; verifica ordem de execução e lifecycle |
| GetComponent/Find em caminhos quentes | confirma chamadas por frame ou de alta frequência, não Awake/Start one-off | cacheia referências estáveis ou registra explicitamente; trata destruição e substituição |
| LINQ, iterators, delegates, strings alocando | liga stacks de chamadas de alocação; confirma o statement exato e bytes por frame | rewrite single-pass, resultados cacheados, ou reuso de buffer; preserva semântica primeiro |
| Peaks de Instantiate/Destroy | contagens same-frame, sub-chamadas de inicialização, GC subsequente | pool só quando o reuse paga; define caps e reset completo |
| async/await ou events escondendo hotspots | checa continuations, closures, subscriptions, thread de retorno | corta async sem propósito e subscriptions duplicadas; verifica timing |

### Mecânica das quatro grandes fontes de alocação

- **Delegates/closures**: funções anônimas capturando nada são compiladas pelo compiler num método estático + campo de delegate estático (classe `<>f__mg$cache0`) — newado uma vez, cacheado para sempre, zero alocação; o teste é `((Delegate)action).Target == null`. Uma vez que uma variável externa ou `this` é capturada o compiler não consegue staticizar, e cada chamada news um objeto de delegate (magnitude medida em nível IL ~104B/chamada); uma closure `Find(t => t.Num < i)` capturando a variável do loop mede ~2.5KB/chamada. Duas armadilhas de AnonStorey: capturas de loop todas apontam para o valor final; um branch condicional pode não ser tomado e a alocação já aconteceu (a primeira instrução IL constrói o AnonStorey). Sete funções de List — Find/FindAll/ForEach/RemoveAll etc. — todas tomam parâmetros de delegate e são ofensoras fáceis.
- **Armadilha de identidade do delegate anônimo**: `AddListener(_ => Test())` seguido de `RemoveListener(_ => Test())` são duas instances diferentes — a remoção é um no-op, e o callback multiplica através de ciclos repetidos de Enable. Qualquer Add/Remove pareados em delegates deve cachear a mesma instance.
- **Strings**: interning só reconhece literais de compile-time; strings produzidas por concatenação/parsing em runtime não são reusadas automaticamente (`==` true mas `ReferenceEquals` false). Strings são imutáveis → concatenação em caminho quente é pesadamente penalizada: cacheia e reusa resultados de concatenação; mantém concatenação fora dos loops core; grandes literais embutidos no código (texto de script/config) são desperdício permanente não-releasável.
- **YieldInstructions de coroutine**: chamadas classe `new WaitForSeconds` alocam um objeto subclasse de YieldInstruction por uso (escala 16B; 10 coroutines @60fps ≈ 9.6KB/s) — todas deveriam ser cacheadas estaticamente e reusadas.

### Clarificações de mal-entendidos

- **GetComponent não é "reflection"**: é um lookup nativo interno do engine (com uma hierarquia de cache), mais caro que acesso direto a campo mas ainda implementação do engine; `FindObjectOfType` é o anti-padrão de varredura total da cena toda vez.
- **`new WaitForSeconds` é alocação de objeto, não "boxing"**: o fix é reusar instances estáticas, não "evitar boxing".
- **Se LINQ aloca depende da operação específica, tipo, e implementação**: "LINQ = alocação" não é uma claim generalizada; confirma com stacks de chamadas de alocação no statement exato.
- **A medição mesma deveria ser zero-overhead**: instrumentação customizada embrulhada em `[Conditional("...")]` ou `#if` para builds de release não compilarem — o paradigma geral para "instrumentação que não machuca performance"; um switch só-runtime não conta.

## 2. Mecânicas de GC e Peaks de Pausa

### Mecânica: por que o GC do Unity parece assim

A camada managed do Unity usa o collector **Boehm-BDW (mark-sweep, non-compacting, non-generational)** embutido no Mono/IL2CPP. Quatro detalhes mecânicos explicam toda decisão de otimização subsequente:

1. **Triggers e custo**: dispara automaticamente quando a alocação do heap fica curta, mais invocação forçada do código. Dois problemas = peaks de pausa stop-the-world + **fragmentação** por ser non-generational e non-compacting. A fragmentação tem efeitos gêmeos: a residência cresce fatia por fatia, e o GC roda mais frequente conforme vai.
2. **Tiers de allocator**: a menor unidade de alocação GRANULE=16B; objetos pequenos cap em 128×16=2048B; ≥2048B são objetos grandes alocados em múltiplos inteiros de 4KB. Free lists organizadas em blocos de 4KB, spliteando blocos maiores em falha de lookup (metade usada, metade de volta ao pool).
3. **A cadeia de falha de alocação**: bloco contíguo não encontrado → roda GC primeiro → ainda curto → cresce o heap. O Unity **raramente libera páginas após crescer** e o intervalo é imprevisível — não esperes memória de sistema caindo logo após o GC.
4. **Non-generational → cada varredura cobre todos os objetos managed**: quanto mais referências no heap, mais caro cada GC; a escala do objeto residente é ele mesmo um fator de custo de GC — **controlar residência controla custo de GC**.

### Classifica sintomas primeiro

- **Taxa de alocação alta**: só aumenta frequência de GC; **não é um leak de residência**.
- **Peaks de pausa de GC**: confirma pontos de trigger, contexto de alocação, e settings de Incremental GC.
- **Residência managed subindo**: comparação multi-snapshot de contagens de objetos, tamanhos, e raízes de referência (§3).

**Posicionamento preciso do Incremental GC**: espalha trabalho através de frames para suavizar peaks de pausa única — ele **não torna o GC mais rápido no todo nem repara fragmentação** (on por default desde ~Unity 2019.1). É um suavizador de pausa, não uma cura de fragmentação, e certamente não "otimização de GC" em si.

### Frequência e magnitude — referências empíricas

- Intervalo de trigger de GC ≥1000 frames/chamada (regra de bolso medida em device): abaixo disso significa alocando demais. Duas "intuições oficiais" falham ambas na medição — `GC.Collect` manual frequente não reduz stutter, o cria; crescer o heap para evitar GC é dodgy — o movimento correto é baixar alocação de heap.
- Mais valioso priorizar que "algum GC grande" são **pequenas alocações acontecendo todo frame** (acumulando em triggers de GC).
- Baseline de taxa de fragmentação: casos medidos mostram a razão residente/Reserved da fragmentação chegando a ~metade (112MB/219MB ≈ 51%); quanto mais frequente objetos alocam e liberam, mais perto a ocupação real tendeia ao volume de fragmentação. Três contramedidas de fragmentação: ① remove alocações temporárias de caminhos quentes (concatenação de string / crescimento de container) ② poola objetos criados/destruídos frequentemente ③ pré-aloca capacidades previsíveis de containers.

### Regras de tratamento

1. **Tira múltiplos snapshots no mesmo ponto estável**, distinguindo três formatos: **peak transitório** (uma sobressalto one-off durante loading que volta), **high-water mark de cache** (sobe a um plateau e fica — residência legítima), **leak monótono** (segue subindo sem cair). Só o terceiro é conclusão de leak, e precisa do drill-down "por que não foi destruído" anexado.
2. Baixar alocação prioriza caminhos quentes comprovados; pooling deve capar capacidade e tratar referências cross-scene.
3. Não faz do `GC.Collect` / `UnloadUnusedAssets` forçado em runtime o fix default: podem criar frames longos e não salvam objetos ainda referenciados. O formato legítimo é um **fluxo de job em janela segura** — durante janelas de loading/retorno à cidade/pausa de combate, desabilita GC ativamente ou troca para incremental, restaurando depois; parar GC durante combate então exige uma coleta completa na saída de cena (o ritmo "para–retoma–coleta completa").
4. **Backend e Reserved**: se o Reserved volta depende da combinação de backend — Mono 2.x/.NET 3.5 só cresce; .NET 4.x pode encolher (não frequente); IL2CPP pode encolher. E o Unity baixar Reserved não significa memória de sistema (PSS) liberar imediatamente. Para "heap memory alta", confirma o backend primeiro, depois julga se Unused é reclamável.
5. **Verificação lê junto**: pausas de GC, taxa de alocação, memória steady-state, peaks de loading, e memória de sistema — cortar um enquanto sobe significativamente outro precisa re-pesar.

### Uma causa raiz facilmente esquecida

Alocações oversized de startup/loading (byte[] grande de tabela de config, NavMeshes, etc.) inflam o heap de uma vez; mesmo após o GC não é devolvida ao sistema, e Reserved unused pode chegar à escala de GB (medido em device). A direção do fix = comprimir peaks de alocação de startup/loading. Alocações do período de startup frequentemente não têm stack para inspecionar em capturas normais — captura desde o início do processo para rastrear a fonte.

## 3. Padrões de Leak do Heap Mono

### Cinco classes de raiz de referência

Residência subindo = algum caminho de raiz mantém um objeto incolecionável. Anda pelas cinco classes de alta frequência ao longo das raízes de referência:

1. **Events**: subscribed mas nunca unsubscribed — o event segura o delegate, o delegate captura o subscriber.
2. **Coleções estáticas**: Lists/Dictionaries estáticas que só crescem.
3. **Closures**: delegates/lambdas capturando objetos grandes, segurados por donos longevos.
4. **Caches**: dicionários de cache write-only sem eviction (checa "high-water mark de cache" para residência legítima).
5. **Handles não liberados / assets não unloadados**: referências Lua, handles nativos, recursos Material/RenderTexture pareados criados mas nunca liberados.

Localização: comparação multi-snapshot + backtrace de raiz de referência. Para cada objeto suspeito responde "**por que não foi destruído**" — se não consegue responder, a localização não terminou.

### Fake-null: objetos destruídos mascarando null

UnityEngine.Object é um "objeto wrapper C# + entidade nativa C++" de duas partes com `==`/`Equals` overridden — **um objeto destruído compara true contra null**. Então quando a entidade C++ é destruída mas o wrapper C# ainda é segurado por um container estático, os checks de vivacidade `obj == null` todos misjulgam.

**O teste**:

```csharp
// obj == null enquanto o objeto wrapper ainda existe → C++ destruído, resíduo C# (fake-null)
if (obj == null && (obj as System.Object) != null) { /* leak */ }
```

Anda pelos indexes de objetos da camada de bridging (objectsBackMap / ObjectTranslator / ObjectCache etc.) coletando objetos que matchem essa condição — essa é a lista de resíduo.

### Método de backtrace de cadeia de referência

Começando do **Lua Registry ou _G**, traversa recursivamente tables/functions/userdata para achar todos os "userdatas fake-null" (objetos C# destruídos sequestrados), depois anda pelas relações de posse **em reversa, listando cadeias de referência** até _G/Registry, aterrissando em objetos/arquivos de código Lua concretos. Igualmente no lado C#, backtraceia de containers estáticos e cadeias de multicast delegate de events até os subscribers.

### Diff de numeração de alocação

Resolve a dor "referências bidirecionais, GC não coleta, sobrando só chute":

1. Quando um objeto entra num pool, emite um **número de alocação auto-incremental**, registrando ambos os stacks — lado C# `StackTraceUtility.ExtractStackTrace()` + lado Lua `debug.traceback()`.
2. Marca dois momentos (ex.: A no 100, B no 150).
3. Força GC, depois anda pelo pool sobrevivente — objetos em [100,150] são novos naquela janela; analisa suas cadeias de referência — o site de introdução é diretamente visível.

### Pontos cegos na lógica de limpeza

- **Components desativados não disparam OnDestroy**; mais insidiosamente, um **GameObject destruído sem nunca ativar não chama OnDestroy** (Awake deve ter disparado). Todo unbinding/limpeza baseado em OnDestroy falha aqui. Remédios: um script de gestão do nó raiz limpando filhos ativamente no Destroy, um pai Setativando uma vez ativamente, uma varredura de editor dos estados de ativação de Prefabs.
- **Caçadas de leak devem ser long tests** — leaks são areia por areia por areia; janelas curtas não mostram nada.

## 4. Overhead de Bridging Lua–C#

### A verdade sobre uma linha de código

`go.transform.position = pos` sob bindings Lua anda: múltiplos property gets → stack push → conversão de tipo C#↔Lua → lookup de objeto em dicionário → lookup de membro → retorno de userdata temporário. No caso extremo comprime para `lua_isnumber + lua_tonumber` ×4 — o que explica por que **contagens de crossing valem otimizar mais que volume de lógica do lado Lua**.

### Indexação de objetos e a armadilha do objeto temporário

O lado C não opera em objetos C# diretamente, então soluções mainstream (xLua/ToLua/SLua) representam objetos com IDs inteiros, com dicionários no lado C# (ObjectTranslator / ObjectCache / objectsBackMap) mantendo mapeamento ID↔objeto:

- Toda chamada de parâmetro/membro carregando um objeto precisa de um lookup em dicionário.
- **Objetos retornados temporariamente** (ex.: `.transform`) não referenciados continuamente no lado Lua são GCed imediatamente, seu index de dicionário deletado; buscar de novo roda o conjunto inteiro de preparação — a armadilha gigante de alocação + GC repetidos. Caminhos de alta frequência devem cachear referências de objetos para que objetos temporários cross-boundary não fiquem vivendo e morrendo sem parar.

### Tiers de marshal de parâmetros (referências empíricas)

| Tier | Tipos de parâmetro | Razão |
|---|---|---|
| Severamente evitar | Vector3/Quaternion classe value types Unity, arrays | conversão/marshalling estrutural por crossing |
| Moderadamente ruim | bool/string/objetos variados | não-Blittable, marshal precisa de conversão; strings também cópias de heap managed + tradução utf8/16 |
| Recomendado | int / float / double | passados direto na stack |

- **Contagem de parâmetros ≤4**: uma função com uma dúzia de parâmetros chamada centenas de vezes por frame mostra perda da escala de 10ms (baseline PC medido; re-valida no device).
- **Parâmetros out substituindo retornos complexos**: `Vector3 GetPos(obj)` vira `void GetPos(obj, out x, out y, out z)` — código de export cai de "pega campo + converte cada um para float" para "checa número + toma número".
- **Armadilha de cache de retorno de value type**: em algumas implementações de binding, indexes de objetos retornados são cacheados, mas **value types cunham um novo index a cada retorno**; value types customizados (não builtin-special-cased como Vector/Color) cacheiam um Table extra no lado Lua por crossing — `obj.transform.position = LuaVector3.New(...)` criando e coletando um Table todo frame é uma causa comum de pequenas alocações por frame.
- **Modo reflection matcha só por Field**: frameworks classe xLua no modo reflection não reconhecem Properties em structs customizados passados como parâmetros (Vector3 funciona porque XYZ são Fields); frameworks com ambos modos reflection e code-generation devem desenhar estruturas cross-boundary por Field.

### Referências bidirecionais de delegate/closure

Uma função Lua atribuída a um event/delegate C# forma uma referência bidirecional (detalhes em §5); um delegate C# nulled com um LuaFunction não-disposed ainda deixa resíduo. Governança: registro/unregister pareados devem segurar a mesma instance; o lado C# registra "quais objetos referenciam o delegate" e limpa periodicamente.

### Export estático + IDs auto-gerenciados

Funções estáticas pulam lookups de objeto/metatable; indo além, passa um ID int em vez de um Object, com arrays no lado C# (melhores que dicionários) registrando ID↔Object e auto-gerenciando lifetime — **resolvendo performance e leakage num movimento só**.

### Princípios de medição e seleção

- Mede separado: tempo próprio do Lua, contagens de crossing C#↔Lua, marshalling de parâmetros, delegates/closures, GC — cinco fontes, não amontoadas numa atribuição só.
- Estatísticas de chamada do lado Lua: `debug.sethook` ou modifica o code generator para inserir contadores em cada função Wrap (compilação condicional, zero overhead de release); a direção C#→Lua hooka no LuaFunction.Call.
- **Variância de runtime é enorme — confia em dados Release-like no device alvo**: disponibilidade de JIT, implementação de binding (reflection/code-gen), e limites de plataforma todos diferem; dados de Editor e rankings de artigos históricos não transferem direto.
- **Trocar runtime (xLua/ToLua/SLua/outro) é uma decisão de arquitetura**, não decidida por qualquer artigo único de performance histórica — reduz contagens de crossing na ordem acima primeiro, depois fala trocas.

## 5. As Cinco Fontes de Leak do Lado Lua e o Critério Destroyed

### Mecânica

Lua segura uma referência C# → o dicionário de index da camada de bridging a pinna → o objeto C# é Destroyed mas resíduo de heap Mono permanece. O lado Lua reciclar um userdata não significa que o index e objeto do lado C# foram liberados, e vice-versa — **cada ponta roda seu próprio incremental GC no seu próprio ritmo**.

### Cinco fontes

1. **Globais Lua (_G) segurando objetos diretamente**: incluindo variáveis que entraram acidentalmente no _G via um `local` perdido — tanto fonte de leak quanto perda de performance (lookups globais são lentos). Backstop com tooling de static-check (classe Luacheck).
2. **Tables de gestão globais segurando objetos**: camadas Ctrl/Model de MVC cacheando Views/objetos — põe referências em objetos que são nulled (o lado View), não em managers globais.
3. **Funções Lua atribuídas a events/delegates C#**: referências bidirecionais — sem unsubscrição, nenhuma ponta coleta.
4. **Funções anônimas Lua registradas com proxies C#**: a função registrada é segurada pelo proxy C#; o LuaGC não consegue coletá-la sozinho — não registra funções anônimas longevas; deixa o C# Disposar proxies num timer.
5. **Delegate C# nulled mas LuaFunction não-disposed**: nullar o campo do delegate só quebra o lado C#→Lua; o LuaFunction não-disposed em si permanece pinned pelo index da camada de bridging. Fix: um manager de delegates registrando quais objetos C# referenciam cada delegate + limpeza periódica.

### O padrão de limpeza IClear e seus pontos cegos

Dá classes C# que registraram events uma interface de limpeza unificada (padrão IClear), chamada do OnDestroy para desbinde. Duas armadilhas:

- **Components desativados não disparam OnDestroy** — `GetComponentsInChildren<IClear>(true)` mais uma varredura manual, com uma função wrapper de Destroy globalmente uniforme.
- **GameObjects destruídos sem nunca ativar não chamam OnDestroy** — toda limpeza baseada em OnDestroy tem esse ponto cego (vê §3).

### O critério Destroyed

Conta objetos no Cache da camada de bridging que estão "Destroyed mas ainda indexados" (C++ destruído, resíduo C# — identificado com o teste fake-null de §3):

- **Alvo teórico: tendendo a 0**.
- **Subida sustentada = leak**; combinado com comparação de referência de objetos em dois pontos de amostragem, a localização afia para a cadeia de referência exata.
- Caçadas de leak devem ser **long tests** (entrada/saída de cena, stress repetido de abrir/fechar UI).

### Gap de ritmo de GC dual-end: descarta fake leaks primeiro

Ordem de diagnóstico: **roda um Lua GC primeiro, depois lê a curva Mono**.

- Mono sobe e volta após o Lua GC → não é leak C# — as contagens de referência das duas pontas estão fora de sync. Remédios: ① sobe frequência do Lua GC (o lado Lua não percebe quanto userdatas pequenos pesam no lado C#; subir a frequência burlamente é o método mais simples e efetivo); ② varreduras Tick periódicas detectando objetos destruídos, nullando-os.
- Ainda não caindo após o Lua GC → só então entra na caçada de leak real (§3 raízes de referência + backtrace de cadeia de referência).

## 6. ffi e Caminhos de Alta Performance

### A escada de otimização e magnitudes (PC i7-4770 / convenção medida com JIT off, milhões de chamadas Lua→C#; re-valida no device)

Uma escada do mesmo task benchmarked contra `go.transform.position = pos` (cada passo independente, empilhável):

| Passo | Tempo | Notas |
|---|---|---|
| Início: cadeia completa de propriedade + passando Vector3 | 903ms | baseline |
| Função de membro tomando Vector3 | 539ms | um property access cross-boundary a menos |
| Parâmetros spliteados em três floats | 343ms | evita marshalling de value type |
| Export estático + ID + três floats | 304ms | indexação de objeto auto-gerenciada, pulando lookups de objeto/metatable |
| **Chamadas ffi diretas** | **200ms** | mais ~1/3 economizado sobre o passo anterior (medido em contexto JIT-on; ganhos do ffi dependem do estado do JIT, abaixo) |

Conclusões de magnitude: a jornada de rework do export (903→304ms) economiza ~2/3 no total; o ffi economiza mais ~1/3. O custo do rework é mínimo e não precisa de troca de runtime — **conserta o formato da interface primeiro, depois considera o ffi**.

### Por que o ffi é rápido — e quando não é

- **Princípio**: o ffi provê declarações de protótipo C para o LuaJIT gerar machine code interagindo com C diretamente, pulando o conjunto stack-push/dicionário/marshal da camada de binding. O caminho ffi Lua↔C# = Lua chamando uma tabela de IDs de function-pointer auto-registrada (lado C# registra via `Marshal.GetFunctionPointerForDelegate`, lado Lua chama por ID).
- **Espada de dois gumes**: o ffi é rápido só com JIT on. Em plataformas com JIT banido (iOS/PS4/Xbox — o OS proíbe memória executável) o modo Interpreter na verdade atrasa — **switches de plataforma são mandatórios** (classe `if jit then jit.off(); jit.flush() end`).
- **Modo Interpreter do LuaJIT** é ele mesmo uma escolha sólida: estável cross-platform, comportamento próximo do Lua nativo, medido 3–8× mais rápido que Lua nativo em média. O modo JIT pode falhar para ser mais lento (falhas consecutivas de alocação de memória executável, escassez de registradores, bytecodes não suportados) — ir para o JIT deve verificar hit rates com output verbose do `jit.v`.
- Fallback C e JIT não empilham: quanto mais chamadas no caminho C, menos o JIT consegue otimizar.

### Convenções de parâmetros

Funções de export chamadas frequentemente tomam **≤4 parâmetros**; value types de alta frequência (Vector3 etc.) preferem o formato "floats spliteados / ID + função estática", resolvendo marshalling uma vez no lado C.

## 7. Checklist de Mal-entendidos Comuns

1. **GetComponent = reflection** ✗ — lookup nativo do engine com caching; `FindObjectOfType` é o anti-padrão de varredura total da cena por frame.
2. **`new WaitForSeconds` = boxing** ✗ — é alocação de objeto YieldInstruction; o fix é reuso estático.
3. **LINQ sempre aloca** ✗ — depende da operação, tipo, e implementação; confirma com stacks de chamadas de alocação.
4. **Taxa de alocação alta = leak** ✗ — taxa de alocação alta só sobe frequência de GC; leaks precisam de evidência de raiz de referência.
5. **Incremental GC torna o GC mais rápido / cura fragmentação** ✗ — só espalha pausas através de frames; fragmentação é tratada removendo alocações temporárias, pooling, pré-alocação.
6. **GC.Collect é o fix default** ✗ — cria frames longos e não salva objetos referenciados; usa só em fluxos de job em janela segura.
7. **`obj == null` testa vivacidade de objeto Unity** ✗ — objetos destruídos comparam true contra null; usa o teste fake-null.
8. **Memória de sistema deveria cair após GC** ✗ — crescimento de heap do lado Mono raramente devolve páginas; se o Reserved cai também depende do backend (Mono 2.x só cresce, IL2CPP pode encolher), e o PSS de sistema atrasa ainda mais.
9. **Lua GC feito significa C# limpo** ✗ — cada ponta coleta incrementalmente no seu ritmo; roda um Lua GC primeiro, depois lê a curva Mono, para descartar fake leaks.
10. **Limpeza OnDestroy sempre roda** ✗ — components desativados e GameObjects nunca-ativados não o disparam; limpeza ativa do lado pai é o backstop.
11. **Funções anônimas pareiam para Add/Remove** ✗ — duas instances diferentes; a remoção é um no-op; cacheia a mesma instance de delegate.
12. **Delegate nulled = LuaFunction liberado** ✗ — também Disposa ele e remove o index da camada de bridging.
13. **Concatenação de string Lua é barata** ✗ — imutável; `..` produz strings intermediárias nível por nível; usa table.concat com um buffer único.
14. **Trocar runtimes de binding resolve performance** ✗ — uma decisão de arquitetura; reduz contagens de crossing, reshapes interfaces (params spliteados / export estático / IDs auto-gerenciados), depois ffi, e só então trocas.
15. **ffi é sempre mais rápido** ✗ — rápido só com JIT on; plataformas sem JIT o atrasam; switches são mandatórios.
16. **Passagem de struct no modo reflection iguala o modo code-gen** ✗ — reflection matcha só por Field; Properties não são reconhecidas.
17. **"Instrumentação não machuca performance" vem de graça** ✗ — requer compilação condicional `[Conditional]`/`#if`; zero overhead de release é o padrão.
18. **Stress tests curtos revelam leaks** ✗ — leaks acumulam areia por areia; long loop stress tests + tendências de contagem Destroyed são requeridos.

## 8. Prefetch e Batching para Traversal de GC (suplemento)

> Fonte: lista de merge do corpus B1, adicionada 2026-12.
> ⚠️ Nota de armadilha de naming: o documento fonte é **GC de UObject do UE5.7** (module-10 nota que não é GC do Unity); a mecânica transfe para traversal de objetos em grande escala / coleta de referência do lado Unity.

<!-- source: …/articles/GCoptimization.md L85–112；summaries/module-10.md L122, L128–130 转述 -->

### 8.1 FPrefetchingObjectIterator: read-ahead assíncrono com prefetch do OS

- **Abordagem**: enquanto a fase de mark do GC traversa o grafo de objetos, usa interfaces de Prefetch do OS no `++` da iteração para emitir read-ahead assíncrono — prefetchando o Outer/ClassPrivate do 6º objeto e o Class do 16º objeto antes do uso.
- **Magnitudes de latência**: latência de acesso a memória ~60ns vs L1 ~1ns; traversal do grafo de objetos é pointer chasing, e o prefetch puxa a cache line do próximo hop para a cache cedo, mascarando latência de pointer-chasing.
- **Notas de transferência**: qualquer fase de "traversal ampla/profundo de um grande grafo de objetos" (coleta de referência, marking de alcançabilidade, varreduras completas) pode adotar o mesmo software prefetching; cenários do lado Unity = traversal de NativeContainer/entidades em grande escala, ferramentas de varredura completa de editor.

### 8.2 Batching de coleta de referência + instruction cache

- **Abordagem**: processa coleta de referência em blocos de **~500 objetos/batch**, equalizando workload por batch e footprint de cache.
- **Splitting de funções**: o UE4 spliteou uma função única de GC de 600+ linhas em funções pequenas de ≤90 linhas — para o instruction cache (I-Cache): funções pequenas ficam na região quente, reduzindo page faults/eviction de instrução.
- **Notas de transferência**: spliteia código de traversal quente com funções longas + loops grandes ao longo de "batching + funções pequenas", validado com a métrica de I-Cache miss do Profiler.