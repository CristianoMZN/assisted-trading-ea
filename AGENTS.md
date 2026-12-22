# Instruções do projeto

## Documentação do contrato da API

- Sempre que alterar o endpoint `POST /v1/analyze`, o validador do contrato, modelos, regras de risco, envelopes ou status de resposta, atualize na mesma mudança a documentação normativa em `contracts/backend-v1.md`, a documentação principal em `backend/README.md` e os exemplos em `contracts/examples/` afetados pela mudança.
- Mantenha `contracts/backend-v1.md` fiel ao comportamento implementado: documente todos os campos de entrada e saída, tipos, obrigatoriedade, limites, regras de validação, códigos de `no_signal`, envelopes de erro e status HTTP. Não documente comportamento planejado como se já estivesse implementado.
- Ao alterar o corpo de requisição esperado pelo endpoint, atualize também o gerador `scripts/hopscotch_snapshot.py` e o comando documentado para gerar um corpo de teste, quando forem afetados.
- Antes de concluir uma mudança de contrato, compare a documentação e os exemplos com `scripts/backend_contract.py` e `backend/main.py`. Registre limitações ou diferenças reais entre validação do framework HTTP e validação de contrato.
- Preserve a regra de uma única rota de análise: `POST /v1/analyze`. Ferramentas de geração e teste devem preparar corpos para essa rota; não crie endpoints alternativos de análise.

## MQL5 e MetaTrader 5

- Trabalhe nos fontes MQL5 (`.mq5` e `.mqh`) e na documentação do EA.
- Não tente compilar o EA nem validar sua execução no MetaTrader usando Wine ou binários locais. Essas compilações não representam o ambiente MT5 Linux do usuário.
- Após alterações MQL5, entregue os fontes para o usuário copiar para a instalação dele, compilar no MetaEditor do próprio MetaTrader 5 e testar no terminal Linux.
- Só registre compilação ou teste no MetaTrader como concluído quando o usuário informar o resultado da validação feita no ambiente dele.

## Escopo funcional e referências

Este arquivo é o ponto de entrada para qualquer trabalho no projeto. Consulte os arquivos abaixo antes de alterar comportamento; o código implementado e o contrato normativo prevalecem sobre propostas antigas ou comportamento apenas planejado.

| Assunto | Referência principal |
| --- | --- |
| Visão geral, instalação e configuração do produto | [`README.md`](README.md) |
| Backend, variáveis de ambiente, persistência e execução | [`backend/README.md`](backend/README.md) |
| Contrato HTTP EA ↔ backend, campos, limites, respostas e erros | [`contracts/backend-v1.md`](contracts/backend-v1.md) |
| Exemplos de `/health`, request, resposta acionável, `no_signal` e erro | [`contracts/examples/`](contracts/examples/) |
| Validação implementada do request e da resposta | [`scripts/backend_contract.py`](scripts/backend_contract.py), [`backend/main.py`](backend/main.py), [`backend/risk.py`](backend/risk.py) |
| Agentes e integração de provedor LLM (compatível com a API OpenAI) | [`backend/openai_api.py`](backend/openai_api.py), [`backend/prompts.py`](backend/prompts.py), [`backend/prompts/`](backend/prompts/) |
| Indicadores, notícias e relatório macro | [`backend/technical.py`](backend/technical.py), [`backend/news.py`](backend/news.py), [`backend/macro_refresh.py`](backend/macro_refresh.py), [`backend/macro_repository.py`](backend/macro_repository.py), [`backend/research.py`](backend/research.py), [`backend/sources.py`](backend/sources.py), [`backend/calendar.py`](backend/calendar.py), [`backend/correlation.py`](backend/correlation.py), [`backend/preflight.py`](backend/preflight.py) |
| Instalação, entradas e uso da boleta | [`MQL5/Experts/AssistedTradingEA/INSTALL.md`](MQL5/Experts/AssistedTradingEA/INSTALL.md) |
| EA, painel, configuração, resposta HTTP e execução | [`MQL5/Experts/AssistedTradingEA/AssistedTradingEA.mq5`](MQL5/Experts/AssistedTradingEA/AssistedTradingEA.mq5), [`MQL5/Experts/AssistedTradingEA/Include/`](MQL5/Experts/AssistedTradingEA/Include/) |
| Relatório macro persistido e seu uso na decisão | [`openspec/specs/macroeconomic-context-cache/`](openspec/specs/macroeconomic-context-cache/spec.md), [`openspec/specs/multi-agent-market-analysis/`](openspec/specs/multi-agent-market-analysis/spec.md) |
| Verificação integrada documentada | [`docs/integrated-verification.md`](docs/integrated-verification.md) |

Os diretórios `openspec/changes/archive/` e especificações arquivadas servem como histórico, não como descrição automática do comportamento atual. Confirme sempre a implementação antes de tratá-los como requisito vigente.

## API HTTP: exatamente duas rotas

A aplicação FastAPI deve expor somente estas duas rotas HTTP:

| Método e rota | Função |
| --- | --- |
| `GET /health` | Estado do serviço, versões e flags dos agentes. Não recebe parâmetros. |
| `POST /v1/analyze` | Recebe um snapshot de mercado, coordena a análise e devolve uma decisão validada ou `no_signal`. |

Não crie outras rotas, aliases de análise, rotas de administração ou endpoints de teste. Comandos CLI para preparar dados de teste não são endpoints. As rotas automáticas de documentação do FastAPI (`/docs`, `/redoc`, `/openapi.json`) ficam desativadas para preservar o limite de duas rotas. Se o app passar a registrar outra rota, remova-a ou corrija a alteração antes de concluir o trabalho.

### `GET /health`

Com configuração válida, retorna HTTP 200 com JSON contendo `status` (`ok`), `service_version`, `contract_version` e `agents`, objeto com os booleanos `decision`, `news_analysis`, `technical_interpretation` e `macro_context`. O agente NEWS é sempre `false` online; `macro_context` reflete `AGENT_NEWS_ANALYSIS_ENABLED` e informa se o contexto macro persistido é reutilizado pela rota. Os demais valores refletem a configuração efetiva. Um flag de agente ativo que não seja booleano válido pode resultar em HTTP 500 não estruturado. Não enviar body nem parâmetros de query.

### `POST /v1/analyze`

Enviar `Content-Type: application/json` e um objeto `market_snapshot` no body. A versão implementada é `schema_version: "1.5"`; `message_type` deve ser `market_snapshot`. O identificador `request_id` é UUID. A rota também aceita, por compatibilidade, uma camada de string contendo JSON válido. O request completo e um exemplo copiável estão em [`contracts/backend-v1.md`](contracts/backend-v1.md) e [`contracts/examples/request-valid.json`](contracts/examples/request-valid.json).

Campos obrigatórios do objeto raiz:

| Campo | Tipo/regra |
| --- | --- |
| `schema_version` | String exatamente `1.5`. |
| `message_type` | String exatamente `market_snapshot`. |
| `request_id` | UUID. É ecoado nas respostas para correlação. |
| `sent_at` | Timestamp ISO 8601 com fuso horário. |
| `instrument` | Objeto descrito abaixo. |
| `symbol_properties` | Objeto descrito abaixo. |
| `timeframe` | String exatamente `M5`. |
| `window` | Objeto `from`/`to`; duração de 24 horas a 7 dias, e `to` entre `sent_at - 5 min` e `sent_at`. |
| `server_utc_offset_seconds` | Inteiro. |
| `history_first_available_at` | Timestamp com fuso, igual ou anterior a `window.from`. |
| `current_quote` | Última cotação, descrita abaixo. |
| `tick_flow` | Fluxo agregado de 1 a 5 minutos, terminando exatamente em `sent_at`. |
| `candles` | Array não vazio de candles M5 em ordem temporal estrita, dentro da janela e com OHLC válido. |
| `unavailable_fields` | Array de strings; use para campos que o terminal/broker não fornece, sem inventar zeros. |
| `preferences` | Configuração de análise e risco descrita abaixo. |

Campos aninhados aceitos:

| Objeto | Campos obrigatórios e regras principais |
| --- | --- |
| `instrument` | `logical_symbol` (`WIN` ou `WDO`) e `broker_symbol` (string não vazia com o nome do símbolo negociável no broker). |
| `symbol_properties` | `point`, `tick_size`, `tick_value_loss`, `tick_value_profit` (números finitos positivos); `stops_level_points` (inteiro ≥ 0); `digits` (inteiro de 0 a 12). |
| `window` | `from`, `to`: timestamps ISO 8601 com fuso. |
| `current_quote` | `timestamp`, `bid`, `ask`, `last`, `volume`, `volume_real`, `flags`. Timestamp entre `sent_at - 5 min` e `sent_at`; preços finitos, `bid ≥ 0`, `ask ≥ bid`, `last ≥ 0`; `volume` inteiro ≥ 0; `volume_real` ≥ 0 ou `null`; `flags` inteiro. |
| `tick_flow` | `from`, `to`, `classification_available`, `buy_volume`, `sell_volume`. Se `classification_available=false`, os dois volumes devem ser `null`; se true, ambos números não negativos. |
| `candles[]` | `timestamp`, `open`, `high`, `low`, `close`, `tick_volume`, `real_volume`, `buy_volume`, `sell_volume`. Preços finitos e coerentes (`low ≤ open/close ≤ high`); cada volume é inteiro não negativo ou `null`. |
| `preferences` | `risk_reward` (`1:2` ou `1:3`), `stop_distance_points` (> 0, pontos de mercado: distância da entrada até o SL que o EA aplicará), `round_trip_cost_per_contract` (≥ 0) e `contracts` (> 0). `entry_strictness` é opcional, inteiro de 0 a 100. Se omitido, usa `AGENT_DECISION_ENTRY_STRICTNESS` (padrão 50). Números monetários usam a moeda da conta. |

Limites temporais e de candles, semântica de todos os campos e detalhes de validação estão no contrato normativo. O body não deve conter segredos ou credenciais. Para Hoppscotch/Postman, gere um snapshot novo antes de cada envio; não reutilize uma cotação antiga. O comando e as instruções estão em `backend/README.md`. Use a rota real `POST /v1/analyze`; o EA e a ferramenta de teste compartilham o mesmo contrato.

#### Respostas de `POST /v1/analyze`

HTTP 200 contém sempre `schema_version`, `message_type: "analysis_response"`, `request_id`, `created_at`, `expires_at`, `instrument`, `status`, `decision`, `reason_code`, `reason` e `sources`. Timestamps são ISO 8601 UTC; respostas acionáveis expiram em até um minuto e nunca depois do snapshot/cotação.

| `status` | Campos condicionais |
| --- | --- |
| `actionable` | `decision` tem `direction` (`BUY`/`SELL`), `entry_type` (sempre `MARKET`), `reference_price` (preço da análise, informativo), `risk_reward` (`1:2`/`1:3`), `scenario`, `confidence` (`low`/`medium`/`high`), `estimated_loss` e `net_expected_reward`. Não contém `stop_loss`/`take_profit`: o EA deriva os níveis da cotação viva no envio. `reason_code` e `reason` são `null`. |
| `no_signal` | `decision` é `null`; `reason_code` é código snake_case estável e `reason` é texto não vazio. |

`sources` é array de evidências usadas/calculadas. Todo bloco tem `type`, `status`, `source`, `observed_at`, `valid_until` e `summary`, e pode incluir `data`. O fluxo online produz evidência `technical`; seus dados estão em `contracts/backend-v1.md`. O backend não executa ordens.

Os códigos `no_signal` implementados/documentados são: `insufficient_market_data`, `stale_market_snapshot`, `decision_agent_disabled`, `model_no_signal`, `invalid_direction`, `symbol_properties_unavailable`, `invalid_prices`, `off_tick`, `stop_level_violation`, `risk_limit_unconfigured` e `net_return_non_positive`. A lista completa e as condições estão no contrato; ao adicionar/remover código, atualize código, contrato, README e exemplos correspondentes.

Erros de aplicação usam `{schema_version, message_type: "error", request_id, error: {code, message, retryable}}`: HTTP 400 `unsupported_schema_version`; HTTP 422 `invalid_request`; HTTP 503 pode incluir `provider_key_missing`, `model_not_configured`, `credential_storage_unavailable`, `provider_timeout`, `provider_unavailable`, `model_parameters_unsupported`, `invalid_model_output` ou `storage_unavailable`. JSON sintaticamente malformado ou body vazio pode ser rejeitado pelo FastAPI antes da rota em HTTP 422 com formato FastAPI (`detail`), sem o envelope da aplicação. Não prometa envelope próprio nesse caso.

### Fluxo dos agentes

1. O backend valida o contrato, calcula indicadores técnicos determinísticos e monta evidências do snapshot.
2. O agente de **interpretação técnica** (`technical_interpretation`), quando habilitado, interpreta os indicadores e contexto; é um subagente, separado do cálculo determinístico.
3. O agente **DECISION** é o agente principal: recebe as evidências e a saída técnica disponível e decide `BUY`, `SELL` ou `NO_SIGNAL`. O backend deriva o plano de execução (stop pela distância configurada, alvo pelo RR) na cotação de referência e o valida com regras determinísticas de tick, distância mínima do broker, perda, custo e retorno líquido. Só depois disso responde `actionable`; entrada, stop e alvo efetivos são derivados pelo EA da cotação viva no momento do envio.

Flags online: `AGENT_DECISION_ENABLED` e `AGENT_TECHNICAL_INTERPRETATION_ENABLED`. DECISION desativado impede a interpretação e gera `decision_agent_disabled`. O agente NEWS é sempre inativo na API: não há RSS nem pesquisa web durante a requisição. `AGENT_NEWS_ANALYSIS_ENABLED` controla o **contexto macro persistido**: quando está `TRUE`, a rota reutiliza o último relatório macro armazenado do mesmo instrumento, sem nova pesquisa, e o entrega ao DECISION; ausente significa desligado. Para defaults, modelos e configurações adicionais, consulte `.env.example` e `backend/README.md`.

### Relatório macroeconômico manual

O relatório macro é produzido por comando manual (`make macro-analysis INSTRUMENT=WDO`, equivalente a `python -m backend refresh-macro --instrument WDO`), não por agendamento e não pela rota HTTP. O comando pesquisa fatos, valida o relatório de forma fechada e grava o resultado em `macro_executions` junto com modelo, versão do prompt, validade e a evidência da pesquisa. O WDO usa o relatório estruturado `macroeconomic-report-v9` (`assessment`, `drivers`, `events`, `sources` com leitura individual por fonte: direção, força de impacto e canal de transmissão); o WIN mantém a pesquisa legada até o seu prompt ser reescrito, e um relatório legado não alimenta o DECISION.

A pesquisa web é executada pelo backend, não pelo provedor: o cliente declara `web_search` e `web_fetch` como funções comuns, consulta uma instância local do SearXNG (`make searxng`, definida no `docker-compose.yml` da raiz, sem chave e sem custo), abre as páginas da lista de fontes permitidas e devolve o resultado ao modelo até a coleta terminar; a fase de consolidação, sem ferramentas e opcionalmente em um modelo dedicado (`OPENAI_MODEL_MACRO_ANALYST`), produz o relatório final. A busca aceita idioma (`pt-BR`/`en`) e janela (`day`/`week`) por consulta, validados de forma fechada. O modelo do agente macro precisa emitir tool calls (`claude-haiku-5-5`, `gpt-6-luna`, `qwen3.8-max`, `kimi-k3`); a família `deepseek-*` não emite nesse endpoint. `make macro-check` é o preflight: verifica SearXNG, emissão de tool calls e o modelo de consolidação antes de gastar a execução. O orçamento por execução vem de `MACRO_RESEARCH_MAX_SEARCHES`, `MACRO_RESEARCH_MAX_FETCHES` e `MACRO_RESEARCH_MAX_TURNS`.

A pesquisa confirma fato somente por página lida: as páginas são abertas com user-agent de navegador e uma página que responde sem texto legível (renderizada por JavaScript) é reportada como `unreadable`, não confirma nada e não consome o orçamento de download. A busca guarda uma janela mais larga que a ordem do motor entrega e a ordena: fontes citáveis primeiro, páginas de cotação depois e, por último, páginas educacionais e de glossário (ex.: "o que é PTAX", "como operar WDO"), que não carregam fato atual. Redes sociais não são fonte: o relatório não lê publicações do X, e uma fonte de domínio `x.com`/`twitter.com` é rejeitada na validação, descartando o relatório inteiro; um fato que circule em rede social só entra quando uma página da lista permitida o confirmar. O calendário econômico e as cotações de corroboração chegam ao modelo como contexto: cotação nunca entra na lista de fontes nem vira fator sozinha.

Falha honesta: uma execução em que nenhuma busca web devolveu resultado falha com `research_unavailable` e não grava relatório; a evidência da pesquisa fica persistida com o registro, incluindo o que cada chamada pediu, o que respondeu e quanto texto a página entregou. Uma execução que termina com `no_relevant_news` e cujas páginas não confirmaram nada é refeita uma vez, com o feedback do que falhou e o mesmo orçamento, e cada tentativa vira um registro próprio.

A rota lê apenas o último relatório do **mesmo** instrumento e o expõe como bloco de evidência `macroeconomic_news` em `sources` e como `macro_context` no contexto do DECISION, gravando `macro_execution_id` e a versão `macro_context` na auditoria. Um relatório vencido continua sendo reutilizado, marcado com `stale` e a idade em minutos; o DECISION o pesa pela idade e nunca tira níveis de preço dele. O subagente técnico interpreta apenas o gráfico. Sem relatório do instrumento, nenhum bloco macro é emitido. O bloco usa `valid_until` do prazo do mercado porque o EA rejeita fonte vencida; a validade real do relatório fica em `data.report_valid_until`.

## Boleta MQL5 e tipos de operação

A boleta é o EA em `MQL5/Experts/AssistedTradingEA/`. O backend apenas analisa; toda ordem, se autorizada pelo estado do EA, é enviada pelo terminal MetaTrader.

**Migração em andamento:** os fontes MQL5 e a trava diária estão sendo alterados e ainda não foram validados no MetaEditor/MT5. Não implantar nem operar esta revisão parcial; o estado e as limitações estão em `MQL5/Experts/AssistedTradingEA/INSTALL.md`.

### Direção e tipo de entrada

- As únicas direções operacionais são compra (`BUY`) e venda (`SELL`), decididas pelo agente DECISION. Sem decisão acionável, não há ordem.
- A entrada é sempre **a mercado**. A resposta traz `entry_type: "MARKET"`; o EA usa `TRADE_ACTION_DEAL` com `ORDER_TYPE_BUY` ou `ORDER_TYPE_SELL`, tomando a cotação executável atual e anexando SL/TP.
- Não implementar nem documentar `BUY_LIMIT`, `SELL_LIMIT`, `BUY_STOP`, `SELL_STOP` ou `STOP_LIMIT`: não fazem parte do escopo atual. Não converter recomendação a mercado em ordem pendente.
- O backend devolve apenas a direção e o contexto. O EA deriva entrada, stop e alvo da cotação viva no momento do envio (entrada = ask/bid, SL = entrada ∓ distância de stop, TP = entrada ± RR × distância) e verifica validade, símbolo, volume, cotação/tick, exposição, limites de risco, custo e regras do broker antes do envio; não envia a decisão de volta ao backend para executá-la.

### Controles editáveis na boleta

Os campos editáveis no painel em tempo de execução são:

| Campo da boleta | Regra/efeito |
| --- | --- |
| Relação risco-retorno | `1:2` ou `1:3`; enviada em `preferences.risk_reward`. |
| Stop Loss | Distância da entrada até o SL em pontos de mercado (1 ponto = 1,0 unidade de preço); enviada em `preferences.stop_distance_points`. O TP é derivado dela pelo RR. Deve ser positivo. |
| Custo por contrato | Custo total de entrada e saída por contrato na moeda da conta; pode ser zero. |
| Limite de perda diária | Valor positivo em pontos-contrato. Ao atingir, bloqueia novas operações e desliga automação, preservando posições e proteções. |
| Contratos/volume | Deve respeitar mínimo, máximo e passo do símbolo negociável. |
| Intervalo de polling | De 1 a 5 minutos. |

Entradas disponíveis nas propriedades do EA antes da inicialização:

| Input | Valores/regra | Padrão |
| --- | --- | --- |
| `InpLogicalInstrument` | `WIN` ou `WDO`. | `WDO` |
| `InpBrokerSymbol` | Símbolo exato do broker; vazio usa `_Symbol`. | `""` |
| `InpBackendUrl` | URL completa do backend, terminando em `/v1/analyze`. | `http://127.0.0.1:9000/v1/analyze` |
| `InpPollingIntervalMinutes` | 1–5 minutos; também editável no painel. | `2` |
| `InpSnapshotWindowHours` | 24–168 horas inteiras para candles M5. | `24` |
| `InpHttpTimeoutMs` | 250–30000 ms. | `30000` |
| `InpRiskRewardPreference` | `1:2` ou `1:3`; também editável no painel. | `1:2` |
| `InpStopDistancePoints` | Distância do stop loss em pontos de mercado; também editável no painel. | `10.0` |
| `InpRoundTripCostPerContract` | Custo total entrada + saída por contrato, moeda da conta; também editável. | `6.0` |
| `InpDailyLossLimit` | Limite diário positivo em pontos-contrato; também editável. | `15.0` |
| `InpInitialContracts` | Volume inicial dentro do mínimo/máximo/passo do símbolo; também editável. | `1.0` |
| `InpMagicNumber` | Identificador das operações gerenciadas por esta instância. | `72511025` |
| `InpDeviationPoints` | Desvio de preço não negativo, em pontos MT5. | `10` |
| `InpUseFixture` | Ativa dados de demonstração, sem backend e sem envio de ordens. | `false` |
| `InpFixtureNoSignal` | Configura fixture sem sinal. | `false` |
| `InpLogFileName` | Nome do log de auditoria JSON Lines. | `AssistedTradingEA.jsonl` |

As configurações iniciais dos campos que também aparecem na boleta vêm dessas propriedades. Valores padrão e comportamento de instalação estão em [`MQL5/Experts/AssistedTradingEA/Include/Config.mqh`](MQL5/Experts/AssistedTradingEA/Include/Config.mqh) e [`MQL5/Experts/AssistedTradingEA/INSTALL.md`](MQL5/Experts/AssistedTradingEA/INSTALL.md).

### Modos de uso e travas

- Na primeira instalação, a automação depende de confirmação manual da conferência do histórico. O código prevê inicialização automática por padrão após as travas. Com automação desligada, **ANALISAR AGORA** consulta o backend e mostra a recomendação sem enviar ordem; **APLICAR RECOMENDAÇÃO** envia a mercado apenas uma recomendação atual, válida e acionável.
- Com automação ligada, polling periódico pode enviar a mercado uma recomendação acionável sem confirmação por operação.
- Com automação ligada, **POLLING AGORA**, ao lado do campo `Polling (min)`, dispara na hora esse mesmo ciclo e reposiciona o próximo polling automático para um intervalo completo depois da consulta. O botão fica desabilitado com automação desligada, backend não configurado, consulta em andamento, execução pendente ou bloqueada, limite diário atingido ou posição/ordem ativa.
- O polling para com posição ou ordem ativa no símbolo. `no_signal`, erro, fixture, resposta vencida ou invalidação de risco não podem originar ordem.
- Ao mudar volume ou limites após a análise, a recomendação atual é invalidada e deve ser analisada novamente.
- A fixture é somente demonstração e nunca envia ordem. O EA valida o resultado da execução/transação; o aceite inicial de `OrderSend` sozinho não prova que houve execução.

## Regras para manter esta documentação atualizada

- Se mudar rota, campo, validação, limite, agente, resposta, erro ou regra de risco, compare a implementação em `backend/main.py`, `scripts/backend_contract.py` e `backend/risk.py` com `contracts/backend-v1.md`; atualize este índice, `backend/README.md` e os exemplos afetados na mesma alteração.
- Se mudar o relatório macro (schema, prompt, campos, regras de consistência, validade, fonte ou uso no DECISION), atualize `backend/openai_api.py`, `backend/prompts/`, `backend/macro_repository.py`, `backend/main.py`, `contracts/backend-v1.md`, `backend/README.md`, `.env.example` e as especificações vivas de contexto macro na mesma alteração.
- Se mudar a pesquisa web (fonte da busca, ferramentas, orçamento, allowlist de fontes, user-agent, status de página ilegível ou regra de citação), atualize `backend/research.py`, `backend/sources.py`, `backend/openai_api.py`, `docker-compose.yml`, `deploy/searxng/settings.yml`, `backend/README.md` e as especificações vivas na mesma alteração.
- Redes sociais não são fonte do relatório: não crie leitura de publicações do X (ou de outra rede) nem regra de citação por tier; fontes de domínio social são rejeitadas na validação.
- Se mudar o calendário econômico ou as cotações de contexto (fonte, moedas, instrumentos ou forma de uso pelo DECISION), atualize `backend/calendar.py`, `backend/correlation.py`, `backend/prompts.py`, `backend/README.md`, `.env.example` e as especificações vivas na mesma alteração.
- Se mudar o request, confira também `scripts/hopscotch_snapshot.py`, o gerador CLI (`backend generate-test-request`) e os passos de teste em `backend/README.md`. Não adicione uma rota para facilitar testes.
- Se mudar entradas, estados ou execução da boleta, atualize `MQL5/Experts/AssistedTradingEA/INSTALL.md` e as especificações vivas correspondentes em `openspec/specs/`.
- Se mudar um system prompt, o arquivo versionado em `backend/prompts/` e `PROMPT_VERSIONS` mudam juntos; se mudar a montagem do user prompt em `backend/prompts.py`, atualize `backend/README.md` e as especificações vivas correspondentes na mesma alteração.
- Não descreva análise de mercado ou emissão de ordem como concluída se não está no código. Não tente compilar MQL5 via Wine/local; validação final é feita pelo usuário no MetaEditor e terminal MT5.

## Versionamento das alterações

- Ao concluir cada tarefa que criar, alterar ou remover arquivos do projeto, revise o diff e faça um commit seguido de push para o repositório padrão configurado como `origin`, na branch atual e seu upstream. A instrução vale para agentes em todas as tarefas, salvo pedido explícito do usuário para não commitar ou não enviar.
- O commit deve ter um assunto claro e um corpo com um resumo do trabalho e a relação exata dos arquivos por categoria: `Alterados`, `Criados` e `Removidos`. Use os caminhos dos arquivos no repositório e descreva resumidamente o que mudou em cada um.
- Antes de preparar o commit, confira `git status` e adicione somente arquivos que pertencem à tarefa atual. Preserve alterações preexistentes ou não relacionadas; não as inclua no commit. Nunca inclua segredos, credenciais ou arquivos locais como `.env`.
- Revise o conteúdo staged antes de commitar. Não use `push --force`. Se não for possível separar com segurança as mudanças da tarefa, se o push for rejeitado ou se faltar acesso ao remoto, não descarte nem reescreva alterações: informe claramente o impedimento e o estado do commit/push.
