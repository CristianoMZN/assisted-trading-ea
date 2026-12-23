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
| Indicadores e agente de análise macroeconômica | [`backend/technical.py`](backend/technical.py), [`backend/macro_research.py`](backend/macro_research.py), [`backend/macro_refresh.py`](backend/macro_refresh.py), [`backend/macro_repository.py`](backend/macro_repository.py), [`backend/research.py`](backend/research.py), [`backend/sources.py`](backend/sources.py), [`backend/calendar.py`](backend/calendar.py), [`backend/correlation.py`](backend/correlation.py), [`backend/preflight.py`](backend/preflight.py) |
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

Com configuração válida, retorna HTTP 200 com JSON contendo `status` (`ok`), `service_version`, `contract_version` e `agents`, objeto com exatamente os três booleanos `decision`, `technical_interpretation` e `macro_context`. `macro_context` reflete `AGENT_MACRO_CONTEXT_ENABLED` e informa se o contexto macro persistido é reutilizado pela rota; `decision` e `technical_interpretation` refletem suas flags `AGENT_*_ENABLED`. Um valor não booleano em `AGENT_DECISION_ENABLED`, `AGENT_TECHNICAL_INTERPRETATION_ENABLED` ou `AGENT_MACRO_CONTEXT_ENABLED` resulta em HTTP 500 não estruturado. Não enviar body nem parâmetros de query.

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
| `tick_flow` | Fluxo agregado de 1 a 5 minutos, terminando exatamente em `sent_at` (o EA usa janela de 60 s quando o polling configurado for menor que 60 s). |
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

`sources` é array de evidências usadas/calculadas. Todo bloco tem `type`, `status`, `source`, `observed_at`, `valid_until` e `summary`, e pode incluir `data`. O fluxo online sempre produz evidência `technical` e, quando o contexto macro está habilitado e há relatório persistido do instrumento, também o bloco `macroeconomic_news` (identificador de `type` mantido para compatibilidade com o EA). Seus dados estão em `contracts/backend-v1.md`. O backend não executa ordens.

Os códigos `no_signal` implementados/documentados são: `insufficient_market_data`, `stale_market_snapshot`, `decision_agent_disabled`, `model_no_signal`, `invalid_direction`, `symbol_properties_unavailable`, `invalid_prices`, `off_tick`, `stop_level_violation`, `risk_limit_unconfigured` e `net_return_non_positive`. A lista completa e as condições estão no contrato; ao adicionar/remover código, atualize código, contrato, README e exemplos correspondentes.

Erros de aplicação usam `{schema_version, message_type: "error", request_id, error: {code, message, retryable}}`: HTTP 400 `unsupported_schema_version`; HTTP 422 `invalid_request`; HTTP 503 pode incluir `provider_key_missing`, `model_not_configured`, `credential_storage_unavailable`, `provider_timeout`, `provider_unavailable`, `model_parameters_unsupported`, `invalid_model_output` ou `storage_unavailable`. JSON sintaticamente malformado ou body vazio pode ser rejeitado pelo FastAPI antes da rota em HTTP 422 com formato FastAPI (`detail`), sem o envelope da aplicação. Não prometa envelope próprio nesse caso.

### Fluxo dos agentes

A arquitetura tem **três agentes LLM**, todos respondendo JSON validado localmente de forma fail-closed e **nenhum** usando ferramentas de LLM (não há mais agente `news` nem coleta RSS):

1. **Agente de Análise Macroeconômica** (`macro_analysis`): produz o **relatório macro do mercado** rodando **manualmente e fora da rota HTTP** (`make macro-analysis`). O LLM não pesquisa: recebe do backend os dados brutos coletados no SearXNG, os textos das páginas abertas, o calendário econômico e as cotações de contexto, e devolve o relatório estruturado que fica persistido.
2. **Agente de Análise Gráfica** (`technical_interpretation`): roda **online** em `POST /v1/analyze` quando habilitado. Recebe o histórico de candles M5 do MetaTrader (`snapshot.candles`), cotação, fluxo de ticks, indicadores calculados no backend (`SMA5/20`, `RSI14`, `ATR14`) e indicadores do terminal (`terminal_indicators`), e avalia tendência (`trend`), momentum, picos/topos/fundos e rompimentos (`structure`, `support`, `resistance`), saturação/exaustão (`saturation`) e qualidade do ponto de entrada (`entry_timing`, com `summary` e `rationale`), para antecipar altas ou baixas nos próximos candles M5. Analisa apenas o gráfico e evidências técnicas recebidas; não define entrada, stop ou alvo.
3. **Agente de Decisão / Construção de Posição** (`decision`): roda **online** após a análise gráfica. Recebe a saída da análise gráfica (`subagent_outputs.technical_interpretation`), o snapshot e indicadores, o relatório macro persistido quando disponível (`macro_context` + bloco `macroeconomic_news`, opcional e ponderado por idade/`stale`) e os parâmetros da requisição em `preferences` (`stop_distance_points`, `risk_reward`, custo, contratos — também espelhados em `stop_distance_points` e `risk_reward` no topo do contexto do DECISION) e `entry_strictness`. Decide `BUY`, `SELL` ou `NO_SIGNAL`. O backend (`risk.py`) deriva o plano (stop por `stop_distance_points`, alvo por `risk_reward`) na cotação de referência e valida tick, distância mínima do broker, custo e retorno líquido; entrada, stop e alvo efetivos são derivados pelo EA da cotação viva no envio.

Antes dos agentes online, o backend valida o contrato e calcula os indicadores determinísticos. Flags online: `AGENT_DECISION_ENABLED` e `AGENT_TECHNICAL_INTERPRETATION_ENABLED`. DECISION desativado impede a análise gráfica e gera `decision_agent_disabled`. A rota nunca faz RSS, pesquisa no SearXNG ou síntese macro. `AGENT_MACRO_CONTEXT_ENABLED` controla o recurso macro persistido: permite rodar o comando manual e, quando `TRUE`, faz a rota reutilizar o último relatório macro armazenado do mesmo instrumento e entregá-lo ao DECISION; ausente significa desligado. Modelos: `OPENAI_MODEL_MACRO_ANALYSIS` (macro), `OPENAI_MODEL_TECHNICAL_INTERPRETATION` (gráfica) e `OPENAI_MODEL_DECISION` (decisão), com `OPENAI_MODEL` como fallback genérico. Para defaults e configurações adicionais, consulte `.env.example` e `backend/README.md`.

### Relatório macroeconômico manual

O relatório é produzido por comando manual (`make macro-analysis INSTRUMENT=WDO` ou `INSTRUMENT=WIN`, equivalente a `python -m backend refresh-macro --instrument ...`), não por agendamento e não pela rota HTTP. WDO e WIN usam o relatório estruturado `macroeconomic-report-v9` (`status`, `summary`, `assessment`, `drivers`, `events`, `sources` com leitura individual: `direction`, `impact`, `channel`), com prompts próprios por instrumento (`macroeconomic-analysis-wdo-v1` e `macroeconomic-analysis-win-v1`). O formato legado de `items` foi removido: novos registros gravam apenas `report`, e registros antigos sem `report` nunca são reutilizados.

**O agente macro não pesquisa nem emite tool calls.** A coleta é determinística no backend (`backend/macro_research.py`): monta as consultas a partir de um catálogo próprio de WDO ou de WIN mais até 3 consultas de eventos `impact_level == "high"` do calendário, executa no SearXNG local (`make searxng`, `docker-compose.yml` da raiz, sem chave) com `language` (`pt-BR`/`en`) e `time_range` (`day`/`week`) validados, deduplica URLs e abre apenas URLs citáveis da lista permitida (`MACRO_CITABLE_DOMAINS`). Orçamentos por execução: `MACRO_RESEARCH_MAX_SEARCHES` (padrão 12 buscas solicitadas) e `MACRO_RESEARCH_MAX_FETCHES` (padrão 10 **tentativas** de download — páginas bloqueadas/ilegíveis também gastam essa cota de tentativas, e `readable_fetches` conta apenas as legíveis). Não existe `MACRO_RESEARCH_MAX_TURNS`.

No prompt do agente macro (montado por `build_user_prompt` em contexto JSON), vão `search_results` (resultados brutos do SearXNG com `title`, `url`, `snippet` truncado em 500 caracteres, `published_at`, `engines` e `citable` — até 10 por consulta, mais `results_count`), `pages` (`url`, `status`, `detail` e `text` de até 12.000 caracteres somente quando `status == "ok"`; caso contrário `text` vazio), `economic_calendar` e `market_correlations`. A síntese é **uma chamada LLM sem `tools`** no modelo `OPENAI_MODEL_MACRO_ANALYSIS`, funcionando em qualquer provedor compatível com OpenAI que responda JSON estrito (não exige emissão de tool calls nem dialeto OpenRouter/Go). Não há `OPENAI_MODEL_MACRO_ANALYST` nem fase de consolidação separada: se a saída falhar em `validate_macro_report`, o backend faz **no máximo 1 retry** de formato com o diagnóstico (máximo de 2 chamadas LLM; `research.turns` registra 1 ou 2). `make macro-check` é o preflight: verifica o SearXNG e faz uma mini-chamada real sem tools para confirmar que o modelo macro responde JSON válido no schema do relatório antes de gastar uma execução completa.

A pesquisa confirma fato somente por página lida pelo backend: páginas são abertas com user-agent de navegador e redirecionamento para fora da lista é recusado; página com menos de `MACRO_RESEARCH_MIN_PAGE_CHARS` (padrão 400) caracteres legíveis é `unreadable` e não confirma nada. O ranking da busca guarda uma janela maior e ordena citáveis primeiro, páginas de cotação depois e educacionais/glossário por último. **Só URLs exatas de itens em `pages` com `status == "ok"` podem ser citadas em `sources`**: na criação, `validate_macro_report` recebe `allowed_source_urls` e rejeita qualquer URL fora desse conjunto, mesmo de domínio permitido. Redes sociais nunca são fonte: o backend não lê publicações do X e domínio `x.com`/`twitter.com` (fora da allowlist) é rejeitado, descartando o relatório inteiro. Calendário e `market_correlations` são contexto: cotação nunca entra em `sources` nem vira fator sozinha.

Falha honesta: se nenhuma busca devolveu resultados no SearXNG (`searched == 0`) ou nenhuma página permitida foi lida (`readable_fetches == 0`), a execução falha com `research_unavailable` e grava um **registro de falha** com `research` (evidência das buscas e downloads tentados) sem gravar relatório. Erros de provedor/modelo também gravam falha com a evidência de coleta disponível, sem contexto parcial e sem prolongar validade anterior. Uma execução bem-sucedida grava **exatamente um** registro; `no_relevant_news` (`bias: unclear`, `confidence: low` e listas vazias) é desfecho válido e **não** dispara nova tentativa de pesquisa. A saída do comando informa `instrument`, `state`, `cache_id`, `valid_until`, `age_minutes`, `prompt_version`, `format=report`, `searches`, `fetches` (páginas legíveis lidas) e `llm_calls`.

A rota lê apenas o último relatório reutilizável do **mesmo** instrumento (WDO ou WIN, quando `AGENT_MACRO_CONTEXT_ENABLED=TRUE`) e o expõe como bloco `macroeconomic_news` em `sources` e `macro_context` no contexto do DECISION, gravando `macro_execution_id` e `macro_context` na auditoria. Um relatório vencido continua sendo reutilizado, marcado `stale` com `age_minutes`; o DECISION o pesa pela idade e nunca tira dele entrada, stop ou alvo. A análise gráfica interpreta apenas o gráfico. Sem relatório reutilizável do instrumento, nenhum bloco macro é emitido. O bloco usa `valid_until` do prazo do mercado porque o EA rejeita fonte vencida; a validade real do relatório fica em `data.report_valid_until`.

## Boleta MQL5 e tipos de operação

A boleta é o EA em `MQL5/Experts/AssistedTradingEA/`. O backend apenas analisa; toda ordem, se autorizada pelo estado do EA, é enviada pelo terminal MetaTrader.

**Migração em andamento:** os fontes MQL5 e a trava diária estão sendo alterados e ainda não foram validados no MetaEditor/MT5. Não implantar nem operar esta revisão parcial; o estado e as limitações estão em `MQL5/Experts/AssistedTradingEA/INSTALL.md`.

### Direção e tipo de entrada

- As únicas direções operacionais são compra (`BUY`) e venda (`SELL`), decididas pelo agente DECISION. Sem decisão acionável, não há ordem.
- A entrada é sempre **a mercado**. A resposta traz `entry_type: "MARKET"`; o EA usa `TRADE_ACTION_DEAL` com `ORDER_TYPE_BUY` ou `ORDER_TYPE_SELL`, tomando a cotação executável atual e anexando SL/TP.
- Não implementar nem documentar `BUY_LIMIT`, `SELL_LIMIT`, `BUY_STOP`, `SELL_STOP` ou `STOP_LIMIT`: não fazem parte do escopo atual. Não converter recomendação a mercado em ordem pendente.
- O backend devolve apenas a direção e o contexto. O EA deriva entrada, stop e alvo da cotação viva no momento do envio (entrada = ask/bid, SL = entrada ∓ distância de stop, TP = entrada ± RR × distância) e verifica validade, símbolo, volume, cotação/tick, exposição, limites de risco, custo e regras do broker antes do envio; não envia a decisão de volta ao backend para executá-la.

### Interface por abas e controles editáveis na boleta

A interface do EA (`Include/Panel.mqh`) tem três abas fixas no topo: **Início**, **Configurações** e **Ajuda**, e **não possui rolagem**. O conteúdo é organizado em **7 cartões fixos** (`PanelGroup`: 4 em Início, 2 em Configurações, 1 em Ajuda) cuja altura (`natural_h`) e deslocamentos internos (`offset_y` de cada item em relação ao seu cartão) são constantes — itens dentro de um cartão nunca se sobrepõem ao redimensionar. O que muda com a altura da janela interna (`CHART_HEIGHT_IN_PIXELS` menos `PANEL_CONTENT_TOP = 84` e `PANEL_BOTTOM_MARGIN = 14`) é a posição vertical dos cartões (`PanelComputeGroupPositions`, chamada por `PanelApplyChrome`): vãos entre cartões com piso de 2 px e bônus de até 28 px por vão quando sobra altura, centralizando o excedente. Com altura de janela interna **≥ 570 px**, todos os controles ficam visíveis; abaixo disso, apenas itens cuja base ultrapassa `chart_height - 14` ficam com `OBJPROP_TIMEFRAMES = OBJ_NO_PERIODS`, reaparecendo ao ampliar. Itens de abas inativas também ficam com `OBJPROP_TIMEFRAMES = OBJ_NO_PERIODS` (não `OBJPROP_HIDDEN`) e não recebem cliques. Posições (`OBJPROP_YDISTANCE` com cache `applied_y`), visibilidade (`visible`) e altura de `BG` (`chart_height - PANEL_Y - 10`) **só são aplicadas em `PanelApplyChrome`** (criação, troca de aba ou `CHARTEVENT_CHART_CHANGE`) e só são escritas nos objetos cujo valor mudou. O EA não habilita, desabilita ou restaura `CHART_EVENT_MOUSE_WHEEL` nem trata `CHARTEVENT_MOUSE_WHEEL` — a roda do mouse sobre a boleta não move conteúdo nem dispara ação. `PanelUpdate` não executa layout, não chama `PanelApplyChrome`/`PanelComputeGroupPositions`, não escreve `OBJPROP_YDISTANCE`/`OBJPROP_XDISTANCE` nem toca em `OBJPROP_TIMEFRAMES`: apenas atualiza textos, cores e estados quando mudam (setters com comparação prévia) e faz um único `ChartRedraw(0)`. Eventos de navegação (`PanelHandleNavigationEvent`) retornam `true` e fazem `OnChartEvent` retornar imediatamente após apenas tratar `g_panel_action_message` (se não vazio: copia para `g_status`, zera `g_panel_action_message` e chama um único `UpdatePanel()` para feedback do botão `DOCK`), sem nenhuma lógica operacional no bloco. Os objetos não são destruídos ao trocar de aba nem ao redimensionar, preservando valores digitados em Configurações. Trocar de aba ou redimensionar nunca confirma histórico, não altera automação, não invalida análise, não chama o backend e não envia ordens. **Limpeza de órfãos na inicialização:** `PanelCreate` chama `PanelDeleteAllObjects()` **antes** de `PanelBuildContent` (e `PanelRemove` também chama `PanelDeleteAllObjects()` após `PanelRestoreHostChart`); o helper apaga todo objeto com prefixo `ATEA_` do gráfico, eliminando `ATEA_SCROLL_*` ou outros objetos de versões antigas restaurados do perfil `.chr`/template `.tpl` ou deixados por encerramento sem `OnDeinit`. `PanelCreate` apaga todos os `ATEA_*` porque MT5 só permite um EA por gráfico (não há outra instância da boleta no mesmo gráfico a preservar). Em `OnInit` fora do Strategy Tester, o EA grava `Print` com `interface por abas sem rolagem` e `TimeToString(__DATETIME__, TIME_DATE|TIME_MINUTES|TIME_SECONDS)` (`__DATETIME__` é a macro oficial MQL5 de data/hora da compilação; MQL5 **não** define `__TIME__`) para o usuário conferir no Diário de Experts qual `.ex5` o terminal realmente carregou (ver seção de solução de problemas em `INSTALL.md`). Em literais de string MQL5 não se usa `\b` nem `\f` (não reconhecidos — geram aviso e viram letras): em `Json.mqh`, escapes JSON `\b` e `\f` são montados com `ShortToString(8)` e `ShortToString(12)`.

**Janela interna própria da boleta dentro do MT5 (`PanelSaveAndIsolateHostChart` e `InpDedicatedBoletaWindow`, padrão `false`):** `PanelSaveAndIsolateHostChart` salva `CHART_SHOW`, `CHART_COLOR_BACKGROUND` e `CHART_FOREGROUND` originais do gráfico hospedeiro apenas se `!g_host_props_saved` e aplica `CHART_SHOW = false` (oculta candles, escalas, eixos e indicadores; objetos da boleta continuam desenhados — ver documentação oficial de `CHART_SHOW`), fundo `C'24,30,38'` e `CHART_FOREGROUND = false`, fazendo a janela interna exibir **somente a interface da boleta**. É usada tanto pelo botão `DESACOPLAR` quanto por `PanelApplyDedicatedHostChart` quando `InpDedicatedBoletaWindow = true`. `PanelRestoreHostChart` (chamada por `ACOPLAR` e por `PanelRemove`/`OnDeinit`) restaura esses três parâmetros originais quando `g_host_props_saved` está ativo e zera a flag. Com `InpDedicatedBoletaWindow = false`, `PanelCreate` não isola o hospedeiro no início (quem isola é o clique em `DESACOPLAR`). O MQL5 não move nem redimensiona por código janelas MDI internas acopladas (`CHART_IS_MAXIMIZED`/`CHART_IS_MINIMIZED` são read-only): o usuário ajusta tamanho/posição das duas janelas internas com o menu **Janela** do MT5, o botão de restaurar da janela interna e o arraste das bordas/divisores internos. **Nunca instalar segunda instância do EA no mesmo símbolo/Magic.**

O cabeçalho fixo (visível nas três abas) tem o botão (`ATEA_DOCK`, `"DOCK"`), tratado em `PanelHandleNavigationEvent` e implementado em `PanelHandleDockButton`, com rótulo (`DESACOPLAR` ou `ACOPLAR`) via `PanelSyncDockButton`/`PanelApplyDockButtonVisual` conforme `g_separation_active || ChartGetInteger(0, CHART_IS_DOCKED) == 0`:
- **DESACOPLAR** (boleta sobre candles dentro do MT5): chama `ChartOpen(ConfiguredSymbol(), PERIOD_M5)` para abrir **um novo gráfico de candles M5 dentro do MT5, sem EA nele**, e isola a janela hospedeira do EA como **boleta pura** (`PanelSaveAndIsolateHostChart()` → `CHART_SHOW=false`, fundo `C'24,30,38'`, `CHART_FOREGROUND=false`, guardando originais só se `!g_host_props_saved`), define `g_separation_active=true` e `g_separated_candles_chart_id` (somente em memória) e mostra status imediato via `g_panel_action_message`. **O EA não muda de gráfico nem se duplica.** Se `ChartOpen` retornar `0`, não isola o host e mostra erro `GetLastError()` no status.
- **ACOPLAR** (quando `g_separation_active` ou janela fora do MT5 por ação manual do operador): se `CHART_IS_DOCKED==0` envia `CHART_IS_DOCKED=true` para voltar ao MT5, chama `PanelRestoreHostChart()` para devolver candles/cores originais ao host e fecha **somente o gráfico extra criado pelo botão nesta sessão** (`ChartClose(g_separated_candles_chart_id)` **somente** se `> 0`, `!= ChartID()` e `ChartSymbol(...) != ""`), zerando o ID e `g_separation_active=false`.

**Regras rígidas:** o EA **nunca** desacopla janelas para fora do MT5 (`CHART_IS_DOCKED` nunca recebe `false` no código), **não** escreve `CHART_FLOAT_*` nem salva geometria em variáveis globais. O ID extra é zerado em `PanelCreate` e `PanelRemove`: **remover o EA/recompilar nunca chama `ChartClose`** (gráficos extras abertos na sessão ficam abertos sem EA para o usuário fechar manualmente se quiser). MQL5 não posiciona janelas MDI acopladas por código: usuário usa menu **Janela → Lado a lado vertical** (ou Mosaico) e divisor interno do MT5 uma vez para dispor lado a lado, ajustando depois cada janela independentemente. Desacoplar, acoplar, redimensionar e remover jamais confirmam histórico, alteram automação, invalidam análise, chamam backend ou enviam ordens. Validar em MT5 Linux/Wine pelo usuário.

A aba **Início** mostra status/posição/resultado diário, o bloco de segurança com **CONFIRMAR** (confirmação inicial do histórico), a recomendação e os três botões principais: **LIGAR AUTOMAÇÃO** (texto alterna para **DESLIGAR AUTOMAÇÃO** quando ligada), **ANÁLISE MANUAL** e **APLICAR ANÁLISE**. A aba **Ajuda** contém um resumo compacto em uma única tela (6 seções, 24 linhas curtas, sem rolagem) de uso, configuração, `InpDedicatedBoletaWindow` e botão `DESACOPLAR`/`ACOPLAR`; as instruções completas e detalhadas ficam em `MQL5/Experts/AssistedTradingEA/INSTALL.md` (a Ajuda substitui o antigo popover de ajuda, que não existe mais). O botão **POLLING AGORA** também foi removido: não há ciclo de polling manual forçado.

Os campos editáveis em tempo de execução ficam na aba **Configurações**:

| Campo da boleta | Regra/efeito |
| --- | --- |
| Relação risco-retorno (`RR`) | `1:2` ou `1:3`; enviada em `preferences.risk_reward`. |
| Stop máximo (pontos) (`STOP_LOSS`) | Distância da entrada até o SL em pontos de mercado (1 ponto = 1,0 unidade de preço); enviada em `preferences.stop_distance_points` (não é o antigo `max_stop_points`). O TP é derivado dela pelo RR. Deve ser positivo. |
| Custo por contrato (ida e volta) (`ROUND_TRIP_COST`) | Custo total de entrada e saída por contrato na moeda da conta (`preferences.round_trip_cost_per_contract`); pode ser zero. |
| Contratos/volume (`VOLUME`) | Deve respeitar mínimo, máximo e passo do símbolo negociável; enviado em `preferences.contracts`. |
| Intervalo de polling (`INTERVAL`) | Número inteiro de 30 a 300 segundos (padrão 60 s). Controle local do EA (não vai em `preferences`); altera o timer do EA sem invalidar a recomendação atual. Valor inválido desliga a automação e informa o motivo. Para polling menor que 60 s, `tick_flow` usa janela de 60 s (`flow_seconds = max(60, polling)`). |
| Limite de perda diária (`DAILY_LOSS`) | Valor positivo em pontos-contrato. Ao atingir, bloqueia novas operações e desliga automação, preservando posições e proteções. |

Entradas disponíveis nas propriedades do EA antes da inicialização:

| Input | Valores/regra | Padrão |
| --- | --- | --- |
| `InpLogicalInstrument` | `WIN` ou `WDO`. | `WDO` |
| `InpBrokerSymbol` | Símbolo exato do broker; vazio usa `_Symbol`. | `""` |
| `InpBackendUrl` | URL completa do backend, terminando em `/v1/analyze`. | `http://127.0.0.1:9000/v1/analyze` |
| `InpPollingIntervalSeconds` | 30–300 segundos inteiros; também editável na aba Configurações. Substitui o antigo `InpPollingIntervalMinutes`. | `60` |
| `InpSnapshotWindowHours` | 24–168 horas inteiras para candles M5. | `24` |
| `InpHttpTimeoutMs` | 250–30000 ms. | `30000` |
| `InpRiskRewardPreference` | `1:2` ou `1:3`; também editável na aba Configurações. | `1:2` |
| `InpStopDistancePoints` | Distância do stop loss em pontos de mercado (rótulo "Stop máximo (pontos)" na boleta); também editável na aba Configurações. | `10.0` |
| `InpRoundTripCostPerContract` | Custo total entrada + saída por contrato, moeda da conta; também editável na aba Configurações. | `6.0` |
| `InpDailyLossLimit` | Limite diário positivo em pontos-contrato; também editável na aba Configurações. | `15.0` |
| `InpInitialContracts` | Volume inicial dentro do mínimo/máximo/passo do símbolo; também editável na aba Configurações. | `1.0` |
| `InpMagicNumber` | Identificador das operações gerenciadas por esta instância. | `72511025` |
| `InpDeviationPoints` | Desvio de preço não negativo, em pontos MT5. | `10` |
| `InpUseFixture` | Ativa dados de demonstração, sem backend e sem envio de ordens. | `false` |
| `InpFixtureNoSignal` | Configura fixture sem sinal. | `false` |
| `InpLogFileName` | Nome do log de auditoria JSON Lines. | `AssistedTradingEA.jsonl` |
| `InpDedicatedBoletaWindow` | `true` oculta candles/escalas do gráfico hospedeiro (`CHART_SHOW=false`, fundo liso escuro) para a janela interna mostrar só a boleta dentro do MT5, restaurando ao remover o EA; `false` mantém candles visíveis. | `false` |

As configurações iniciais dos campos que também aparecem na boleta vêm dessas propriedades. Valores padrão e comportamento de instalação estão em [`MQL5/Experts/AssistedTradingEA/Include/Config.mqh`](MQL5/Experts/AssistedTradingEA/Include/Config.mqh) e [`MQL5/Experts/AssistedTradingEA/INSTALL.md`](MQL5/Experts/AssistedTradingEA/INSTALL.md).

### Modos de uso e travas

- Na primeira instalação, a automação depende de confirmação manual da conferência do histórico pelo botão **CONFIRMAR** na aba **Início**. O código prevê inicialização automática por padrão após as travas (`AUTO_START_ENABLED = true`). Com automação desligada, **ANÁLISE MANUAL** consulta o backend e mostra a recomendação sem enviar ordem; **APLICAR ANÁLISE** envia a mercado apenas uma recomendação atual, válida e acionável.
- Com automação ligada, polling periódico pelo timer (30 a 300 segundos) pode enviar a mercado uma recomendação acionável sem confirmação por operação. Como o HTTP é síncrono, o intervalo efetivo entre consultas nunca é menor que a duração da chamada ao backend.
- O polling para com posição ou ordem ativa no símbolo. `no_signal`, erro, fixture, resposta vencida ou invalidação de risco não podem originar ordem.
- Ao mudar volume ou parâmetros de risco (RR, stop, custo ou perda diária) após a análise, a recomendação atual é invalidada e deve ser analisada novamente. Mudar apenas o polling em segundos reposiciona o timer e não invalida a análise.
- A fixture é somente demonstração e nunca envia ordem. O EA valida o resultado da execução/transação; o aceite inicial de `OrderSend` sozinho não prova que houve execução.

## Regras para manter esta documentação atualizada

- Se mudar rota, campo, validação, limite, agente, resposta, erro ou regra de risco, compare a implementação em `backend/main.py`, `scripts/backend_contract.py` e `backend/risk.py` com `contracts/backend-v1.md`; atualize este índice, `backend/README.md` e os exemplos afetados na mesma alteração.
- Se mudar o relatório macro (schema, prompt, campos, regras de consistência, validade, modelo, fonte ou uso no DECISION), atualize `backend/openai_api.py`, `backend/prompts/`, `backend/prompts.py`, `backend/macro_repository.py`, `backend/main.py`, `backend/config.py`, `contracts/backend-v1.md`, `backend/README.md`, `.env.example` e as especificações vivas de contexto macro na mesma alteração.
- Se mudar a coleta web da macro (catálogo de consultas, SearXNG, orçamento, allowlist de fontes, user-agent, limites de texto no prompt, status de página ilegível ou regra de citação), atualize `backend/macro_research.py`, `backend/macro_refresh.py`, `backend/preflight.py`, `backend/research.py`, `backend/sources.py`, `backend/openai_api.py`, `backend/config.py`, `docker-compose.yml`, `deploy/searxng/settings.yml`, `.env.example`, `backend/README.md` e as especificações vivas na mesma alteração.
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
