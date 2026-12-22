# macroeconomic-context-cache Specification

## Purpose
Permitir que o backend mantenha análises macroeconômicas verificadas por instrumento, produzidas manualmente pelo agente de análise macroeconômica sem pesquisa do LLM, prontas para uso no agente de decisão sem coleta web durante a requisição HTTP.

## Requirements

### Requirement: Contexto macroeconômico é atualizado por comando separado
O backend SHALL oferecer o comando manual `refresh-macro` (`make macro-analysis INSTRUMENT=...`) para `WIN` ou `WDO`, sem agendamento próprio e exigindo `AGENT_MACRO_CONTEXT_ENABLED=TRUE`. O comando coleta dados no backend, executa o agente macro e grava no máximo um relatório por execução com validade configurável, informando o resultado sem expor credenciais.

#### Scenario: Atualização bem-sucedida
- **WHEN** o operador executa o comando para `WIN` ou `WDO` com `AGENT_MACRO_CONTEXT_ENABLED=TRUE` e a síntese produz relatório válido
- **THEN** grava um único registro com `report` estruturado e informa instrumento, estado, `cache_id`, `valid_until`, `age_minutes`, `prompt_version`, `format=report`, `searches`, `fetches` e `llm_calls`

#### Scenario: Atualização falha
- **WHEN** a coleta no SearXNG, o provedor/modelo ou a validação do relatório falha
- **THEN** o comando sai com código 1, não grava relatório parcial nem prolonga a validade de relatório anterior, e grava registro de falha com `error_code`, `error_detail` seguro e a evidência `research` da coleta

#### Scenario: Recurso não habilitado
- **WHEN** o comando é executado sem `AGENT_MACRO_CONTEXT_ENABLED=TRUE` (inclusive se apenas a variável antiga `AGENT_NEWS_ANALYSIS_ENABLED` estiver definida)
- **THEN** o comando não coleta, não chama LLM, não grava nada e orienta habilitar `AGENT_MACRO_CONTEXT_ENABLED`

### Requirement: Coleta web executada pelo backend e síntese LLM sem ferramentas
O backend SHALL montar consultas de um catálogo próprio de `WDO` ou `WIN` mais até 3 de eventos `high` do calendário, buscar em SearXNG local e abrir páginas da lista permitida, entregando resultados brutos e textos ao LLM. O agente macro SHALL ser chamado uma vez sem `tools` em `OPENAI_MODEL_MACRO_ANALYSIS` (fallback `OPENAI_MODEL`), com no máximo 1 retry de formato por `invalid_model_output`.

#### Scenario: O LLM não recebe ferramentas nem dirige a coleta
- **WHEN** o agente macro é chamado para sintetizar o relatório
- **THEN** o corpo enviado ao provedor não contém `tools` nem `tool_choice`, contém `response_format` `json_schema` `macroeconomic_report` e traz no contexto JSON `search_results`, `pages`, `economic_calendar` e `market_correlations`

#### Scenario: Ordem das consultas e orçamento de busca
- **WHEN** o backend planeja as consultas da coleta
- **THEN** coloca primeiro até 3 consultas de eventos `high` do calendário (`en`, `day`) e completa até `MACRO_RESEARCH_MAX_SEARCHES` com o catálogo do instrumento sem repetir consultas, usando `language` `pt-BR` ou `en` e `time_range` `day` ou `week`

#### Scenario: Consulta com idioma ou janela fora do conjunto aceito
- **WHEN** uma consulta a `SearXNGSearchSource.search` informa `language` diferente de `pt-BR`/`en` ou `time_range` diferente de `day`/`week`
- **THEN** a chamada é recusada com `SearchError` antes de qualquer requisição HTTP

#### Scenario: Síntese com retry apenas de formato
- **WHEN** a primeira resposta do modelo macro falha em `validate_macro_report`
- **THEN** o backend faz exatamente uma nova chamada sem tools com o diagnóstico do erro (`llm_calls` e `research.turns` ficam em 2); se também falhar, registra falha `invalid_model_output` sem relatório. Se a primeira passar, `llm_calls` e `turns` são 1

#### Scenario: Modelo macro configurável sem exigência de tool calls
- **WHEN** `OPENAI_MODEL_MACRO_ANALYSIS` está configurada, mesmo em provedor OpenAI-compatível que não seja OpenRouter nem OpenCode Go
- **THEN** a síntese usa esse modelo sem exigir emissão de tool calls; variáveis antigas `OPENAI_MODEL_NEWS_ANALYSIS` e `OPENAI_MODEL_MACRO_ANALYST` são ignoradas, e ausência de modelo macro e de `OPENAI_MODEL` falha com `model_not_configured` citando `OPENAI_MODEL_MACRO_ANALYSIS`

#### Scenario: Verificação prévia real do modelo macro
- **WHEN** o operador executa `make macro-check`
- **THEN** verifica que o SearXNG responde JSON e faz uma mini-chamada real sem tools para validar uma saída `MACRO_REPORT_SCHEMA` com `validate_macro_report`, sem gravar relatório, falhando se o SearXNG ou o modelo não atendem

### Requirement: Tetos de coleta e evidência persistida
O backend SHALL limitar buscas solicitadas por `MACRO_RESEARCH_MAX_SEARCHES` (padrão 12) e downloads de página tentados por `MACRO_RESEARCH_MAX_FETCHES` (padrão 10), contando tentativas bloqueadas ou ilegíveis como consumo de cota de download. A evidência `research` do registro SHALL registrar contadores e cada chamada em `calls`.

#### Scenario: Teto de tentativas de download
- **WHEN** as primeiras páginas abertas respondem bloqueadas, com erro HTTP ou ilegíveis e há mais URLs candidatas
- **THEN** o backend para de abrir novas páginas ao atingir `MACRO_RESEARCH_MAX_FETCHES` tentativas (`fetches`), sem loop indefinido

#### Scenario: Evidência de auditoria sem ferramentas LLM
- **WHEN** o backend executa buscas e downloads na coleta
- **THEN** `research` guarda `searches`, `searched`, `fetches`, `readable_fetches`, `turns`, `max_searches`, `max_fetches`, `executed` e `calls` (com `operation` `search` ou `fetch`, consulta ou URL, `status`, quantidades e tamanhos), sem segredos

### Requirement: A pesquisa confirma fato somente por página lida
Uma página que responde sem texto legível (`unreadable`) ou falha (`error`/`blocked`) SHALL NOT confirmar fato e chega ao LLM com `text` vazio. Só `status == "ok"` confirma fato, e o relatório só pode citar URLs exatas dessas páginas lidas na execução.

#### Scenario: Página sem texto legível
- **WHEN** uma página permitida responde com menos de `MACRO_RESEARCH_MIN_PAGE_CHARS` caracteres legíveis
- **THEN** o backend a marca `unreadable`, a envia ao modelo com `text` vazio e ela não entra em `readable_urls`

#### Scenario: Ordenação das fontes e seleção para abertura
- **WHEN** o SearXNG devolve artigos citáveis, páginas de cotação, páginas educacionais e domínios fora da allowlist
- **THEN** o resultado é ordenado com citáveis primeiro, páginas de cotação depois e educacionais/glossário por último, e o backend só tenta abrir URLs `citable` e aceitas por `PageFetcher`, sem repetição

#### Scenario: Limites de tamanho no contexto do LLM
- **WHEN** as buscas devolvem muitos resultados ou uma página é muito longa
- **THEN** cada consulta leva ao modelo até 10 resultados com snippets de até 500 caracteres (mantendo `results_count` total) e cada página lida tem `text` truncado em 12.000 caracteres

#### Scenario: Fonte citada precisa ter sido lida na execução
- **WHEN** o relatório cita em `sources` uma URL fora do conjunto de URLs abertas com `status == "ok"` naquela coleta, ainda que de domínio permitido
- **THEN** `validate_macro_report` com `allowed_source_urls` rejeita o relatório inteiro (`invalid_model_output`); na releitura do banco, a URL já verificada na gravação não precisa ser reconferida contra a coleta atual

### Requirement: Redes sociais não são fonte do relatório
O backend SHALL NOT ler publicações de redes sociais nem abrir páginas fora da lista permitida, e o validador SHALL rejeitar qualquer fonte fora da lista (incluindo `x.com`/`twitter.com`), descartando o relatório inteiro. Um fato social só entra quando uma página permitida lida o confirmar.

#### Scenario: Fonte de domínio social
- **WHEN** o relatório cita uma fonte de domínio `x.com` ou `twitter.com`
- **THEN** o relatório inteiro é rejeitado e nada é persistido como relatório

#### Scenario: Coleta sem leitura de redes sociais
- **WHEN** o backend executa a coleta macro
- **THEN** consulta apenas o SearXNG e páginas HTTPS da lista `MACRO_CITABLE_DOMAINS`, sem buscar ou abrir perfis de rede social

### Requirement: O relatório macro é estruturado e validado de forma fechada
WDO e WIN SHALL usar o relatório estruturado `macroeconomic-report-v9` (`status`, `summary`, `assessment`, `drivers`, `events`, `sources`), cada um com seu prompt `macroeconomic-analysis-wdo-v1` ou `macroeconomic-analysis-win-v1`. O formato legado `items` não é gravado nem reutilizado; validações de schema, enums, limites e consistência são fail-closed.

#### Scenario: Ambos os instrumentos no formato estruturado
- **WHEN** `refresh-macro` roda para `WDO` ou para `WIN`
- **THEN** grava `report` validado e `items` nulo, e `latest_report` pode reutilizá-lo para o respectivo instrumento com `prompt_version` correspondente

#### Scenario: Registro legado sem `report` é ignorado
- **WHEN** no banco existe um registro antigo apenas com `items` e `report` nulo
- **THEN** o repositório o ignora e não o entrega ao DECISION, sem exigir migração destrutiva de banco

#### Scenario: Avaliação coerente e confiança alta
- **WHEN** o relatório declara `confidence: high`
- **THEN** exige `bias` direcional (`supports_upside` ou `supports_downside`), pelo menos dois drivers `relevance: "high"` e nenhum driver com `direction` oposta ao `bias`

#### Scenario: Viés incerto exige confiança baixa
- **WHEN** o relatório declara `bias: unclear`
- **THEN** `confidence` é obrigatoriamente `low`

#### Scenario: Fatores de relevância alta em direções opostas
- **WHEN** há driver `supports_upside` e driver `supports_downside`, ambos `relevance: "high"`
- **THEN** `bias` direcional é rejeitado: o relatório deve usar `neutral` ou `unclear` (com `confidence: low`)

#### Scenario: Leitura individual por fonte e limites de listas
- **WHEN** o relatório é válido
- **THEN** `drivers` tem no máximo 3 itens com `factor` permitido, `direction`, `detail` (1–300), `channel` (1–300) e `relevance` `high`/`medium`; `events` tem no máximo 3 com `state` `upcoming`/`released` e `impact` em `MACRO_EFFECT_VALUES`; `sources` tem no máximo 6 com `direction` em `MACRO_EFFECT_VALUES`, `impact` `low`/`medium`/`high` e `channel` (1–300), podendo divergir do `bias` agregado

#### Scenario: Desfecho `available` versus `no_relevant_news`
- **WHEN** o relatório é `available` ou `no_relevant_news`
- **THEN** `available` exige ao menos 1 driver e 1 fonte; `no_relevant_news` exige `bias: unclear`, `confidence: low` e `drivers`, `events` e `sources` vazios, e é gravado uma única vez sem disparar nova pesquisa automática

### Requirement: O calendário e o contexto de mercado apoiam o relatório sem virar fonte
O backend SHALL entregar ao agente macro, na pesquisa, o calendário econômico (horário de Brasília, impacto, projeção e anterior) e as cotações de corroboração em `market_correlations`, lidas pela cadeia `MACRO_CORRELATION_PROVIDERS` com cache curto por configuração. Um evento só é divulgado quando o valor atual é confirmado em página aberta. As cotações nunca entram em `sources` nem viram fator isolado, e sua falha nunca aborta a pesquisa.

#### Scenario: Evento com valor confirmado
- **WHEN** o agente macro confirmou o valor atual de um evento em uma página aberta
- **THEN** o evento pode receber o estado de divulgado e a comparação entre anterior, projeção e atual

#### Scenario: Formato e destino das cotações de contexto
- **WHEN** as leituras de mercado estão disponíveis
- **THEN** cada item de `market_correlations` traz `symbol` lógico, `name`, `price`, `currency` e `observed_at` em UTC no contexto da pesquisa, e o agente de decisão recebe apenas o relatório persistido resultante, não `market_correlations` separadamente

#### Scenario: Ordem padrão CNBC e Yahoo
- **WHEN** `MACRO_CORRELATION_PROVIDERS` não foi configurada ou usa o padrão `cnbc,yahoo`
- **THEN** a CNBC é consultada em uma única chamada em lote e o Yahoo Finance só é consultado para os instrumentos que a CNBC não entregou

#### Scenario: Cotação no relatório
- **WHEN** o agente macro usa uma leitura de mercado em `rationale` ou `channel`
- **THEN** o relatório entregue ao agente de decisão traz essa menção como contexto textual, e a cotação nunca é listada em `sources` nem vira um driver isolado

#### Scenario: Fallback entre provedores de cotação
- **WHEN** o provedor principal não devolve cotação válida para um ou mais instrumentos e há outro provedor configurado depois dele em `MACRO_CORRELATION_PROVIDERS`
- **THEN** o backend consulta o próximo provedor apenas para os instrumentos que faltam e mantém os que já foram lidos, sem interromper a pesquisa

#### Scenario: Cotações indisponíveis nos provedores
- **WHEN** nenhum provedor configurado devolve cotação válida para um instrumento ou para todos eles
- **THEN** os instrumentos sem leitura são omitidos de `market_correlations` com aviso no log e a pesquisa macro continua normalmente

### Requirement: Falha honesta quando a coleta não produz base
A execução SHALL falhar com `research_unavailable` e não gravar relatório quando nenhuma busca devolve resultados (`searched == 0`) ou quando nenhuma página permitida é lida (`readable_fetches == 0`), persistindo um registro de falha com a evidência `research` disponível.

#### Scenario: Nenhuma busca com resultado
- **WHEN** todas as consultas ao SearXNG falham ou devolvem listas vazias (`searched == 0`, `executed` falso)
- **THEN** o comando falha com `research_unavailable`, não chama o LLM de síntese e grava registro de falha com `research`

#### Scenario: Nenhuma página permitida legível
- **WHEN** houve resultados de busca mas nenhuma página aberta atingiu `status: "ok"`
- **THEN** o comando falha com `research_unavailable` antes de chamar o LLM e grava registro de falha com `research`

#### Scenario: Registro anterior continua preservado após falha
- **WHEN** uma atualização falha após já existir relatório anterior reutilizável
- **THEN** o relatório anterior continua em `macro_executions` para auditoria e reutilização com sua validade e idade originais, sem ser estendido

### Requirement: Contexto persistido é separado por instrumento e rastreável
Cada resultado macroeconômico válido SHALL conservar instrumento lógico, estado, resumo, `report` estruturado com fontes, horário de coleta, validade, modelo e versão do prompt, sem segredos. A gravação de um instrumento SHALL ser atômica, append-only e não modificar registros de outro instrumento.

#### Scenario: Leitura do instrumento correspondente
- **WHEN** existe contexto válido para `WDO` e a análise solicitada é para `WIN` (ou vice-versa)
- **THEN** o contexto de um instrumento nunca é usado como evidência do outro

#### Scenario: Registro sem coleta executada não é reutilizado
- **WHEN** um registro gravado tem `report` estruturado, mas `research` ausente ou `research.executed` falso
- **THEN** `_payload` o descarta e a rota não o reutiliza como contexto macro

### Requirement: Somente contexto utilizável alimenta decisões
O contexto macroeconômico SHALL ter validade configurável (`MACRO_VALIDITY_MINUTES`, padrão 90 minutos contados de `completed_at`). Resultados `unavailable` são registros de falha e SHALL NOT virar relatório de decisão. Um relatório vencido PODE ser reutilizado pela decisão, desde que marcado `stale` e acompanhado de `age_minutes` em minutos.

#### Scenario: Contexto vence
- **WHEN** o horário atual ultrapassa `valid_until` do último relatório reutilizável
- **THEN** o backend ainda pode reutilizá-lo marcado `stale: true` com a idade em minutos, informando ao DECISION que deve pesá-lo como histórico

### Requirement: A decisão recebe o contexto macro sem definir a operação
Quando `AGENT_MACRO_CONTEXT_ENABLED` está habilitada e `decision` ativo, o backend SHALL entregar ao agente de decisão o último relatório armazenado do mesmo instrumento (WDO ou WIN), com `macro_context` e o bloco `macroeconomic_news` em `sources`, registrando `macro_execution_id` e versão `macro_context` na auditoria. O macro informa viés e confiança e nunca estabelece entrada, stop ou alvo.

#### Scenario: Decisão com contexto disponível
- **WHEN** existe relatório reutilizável do instrumento e o contexto macro está habilitado
- **THEN** a resposta inclui o bloco `type: "macroeconomic_news"` (status `available` ou `no_relevant_news`, timestamps UTC com `Z`) e `macro_context` chega ao DECISION junto com a análise gráfica, e a análise gráfica recebe somente evidência `technical`

#### Scenario: Contexto indisponível
- **WHEN** não existe relatório reutilizável do instrumento ou `AGENT_MACRO_CONTEXT_ENABLED` está desabilitada/ausente
- **THEN** a rota não lê o relatório como contexto ativo, nenhum bloco macro é emitido e o DECISION decide apenas com as evidências técnicas

#### Scenario: DECISION desligado não emite contexto macro
- **WHEN** `AGENT_DECISION_ENABLED` é falso
- **THEN** a rota não reutiliza contexto macro, nenhum bloco `macroeconomic_news` é emitido e responde `no_signal` com `reason_code` `decision_agent_disabled` sem chamar os modelos online

#### Scenario: Chave legada do contexto macro não liga a reutilização
- **WHEN** `AGENT_NEWS_ANALYSIS_ENABLED` está `true` mas `AGENT_MACRO_CONTEXT_ENABLED` está ausente ou `false`
- **THEN** `macro_context` em `/health` é `false` e a rota não consulta o relatório armazenado
