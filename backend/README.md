# Local FastAPI backend

## Start

From the repository root, create an isolated Python environment and install the service dependencies. Copy `.env.example` to `.env` and fill in the model and provider API key once; the service and Alembic load this file automatically:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edit .env, set agent switches/models and OPENAI_API_KEY
make migrate
make backend
```

`make backend` starts the server in the foreground (press `Ctrl+C` to stop it). Other useful targets from the repository root are `make test` for the complete Python test suite and `make macro-analysis INSTRUMENT=WDO` (or `WIN`) to produce the stored macroeconomic report manually. Apply `make migrate` before starting the server and whenever a new database migration is introduced.

Three LLM agents make up the product, none of which uses LLM tool calls: the **macroeconomic analysis agent** (`macro_analysis`, manual and persisted), the **chart analysis agent** (`technical_interpretation`, online) and the **position-building / decision agent** (`decision`, online). The POST route runs the chart analysis agent when enabled and then DECISION, passing it the chart output, `preferences` stop/RR and the optional stored macro report. When the optional root object `position_feedback` is present in the request (position feedback mode), the route still runs chart analysis (`technical-interpretation-v9`) when enabled and then calls a dedicated skeptical position review prompt (`position-feedback-v1`) on the decision model (or `OPENAI_MODEL_POSITION_FEEDBACK`) returning `HOLD` or `CLOSE` instead of BUY/SELL. With `AGENT_MACRO_CONTEXT_ENABLED=TRUE` the route loads the last stored report of the same instrument (WDO or WIN) from SQLite without running any web search or macro synthesis; `refresh-macro` is the separate manual command that runs the macro agent.

Keep `.env` local; it is excluded from Git. Environment variables exported by the shell take precedence over values in `.env`. For the provider key, `OPENAI_API_KEY` from the environment or `.env` takes precedence over a credential previously saved in the OS vault/database. The key is sent only by the backend to the configured LLM provider; never put it in EA inputs or request payloads.

The service version is `0.1.0` and the contract version is `1.5`. It binds to `127.0.0.1:9000` by default. Override the bind address with `BACKEND_HOST`, the port with `BACKEND_PORT`, and the Uvicorn log level with `BACKEND_LOG_LEVEL` (`critical`, `error`, `warning`, `info`, `debug`, or `trace`). `BACKEND_PORT` must be an integer from 1 through 65535.

Set environment variables in the shell that launches the service, for example:

```bash
BACKEND_HOST=127.0.0.1 BACKEND_PORT=8123 BACKEND_LOG_LEVEL=debug .venv/bin/python -m backend
```

The HTTP API has exactly two routes: `GET /health` and `POST /v1/analyze`. FastAPI's generated `/docs`, `/redoc`, and `/openapi.json` routes are disabled. `GET /health` returns service/contract versions and the effective agent flags; `POST /v1/analyze` accepts contract version 1.5 snapshots as a JSON object (a string containing serialized JSON is rejected with HTTP 422 `invalid_request`). Version 1.4 and other unsupported versions are rejected with HTTP 400 (`unsupported_schema_version`). The market-point stop unit introduced in 1.3 is unchanged; in 1.5 the backend never returns `stop_loss`/`take_profit`: by default (or with `preferences.allowed_entry_types: ["MARKET"]`) `decision.entry_type` is `MARKET` and the EA derives entry, SL and TP from the live quote at send time, while requests allowing `LIMIT` and/or `STOP` can receive `entry_type` `LIMIT`/`STOP` with the deterministic trigger price in `decision.entry_price` and the EA derives SL/TP from that trigger and places a pending order. Malformed JSON may receive the framework's HTTP 422 `detail` response; decoded but invalid snapshots receive `invalid_request`. Full request/response fields, the health response, and error envelopes are in [`contracts/backend-v1.md`](../contracts/backend-v1.md).

For migration from 1.3, update the backend and EA together. Do not send old clients against this backend: schema 1.3 is rejected because it does not include the terminal indicator series.

`POST /v1/analyze` requires the body to be a JSON object; a string containing serialized JSON is not unwrapped and receives HTTP 422 `invalid_request`. A larger window increases token usage in the technical and decision model contexts and can reach the model context limit. `stale_market_snapshot` means the request body or quote aged out; do not resend copied bodies from an earlier attempt. An HTTP 200 `no_signal` is a valid outcome from the agents or risk rules, not a transport failure.

## Relatório macroeconômico por comando manual

O agente de análise macroeconômica (`macro_analysis`) roda por comando manual, executado manualmente (tipicamente de hora em hora, no horário da B3), para `WDO` ou `WIN`:

```bash
make macro-analysis INSTRUMENT=WDO
make macro-analysis INSTRUMENT=WIN
# equivalente a:
.venv/bin/python -m backend refresh-macro --instrument WDO
```

### O LLM não pesquisa: o backend coleta tudo e faz uma única chamada de síntese

O agente macro **não pesquisa e não emite tool calls**. O backend (`backend/macro_research.py`) executa toda a coleta de forma determinística e entrega os dados brutos prontos ao modelo num único prompt:

1. **Escolha das consultas (sem LLM):** o backend junta até 3 consultas geradas a partir de eventos `impact_level == "high"` do calendário econômico (`"{name} {currency} actual forecast previous"`, idioma `en`, janela `day`) a um **catálogo próprio por instrumento** definido em código (WDO foca BCB/swap, fluxo cambial, fiscal/Focus, Fed/Treasuries, CPI/PCE/Payroll, CFTC e commodities; WIN foca Ibovespa, fluxo estrangeiro na B3, Copom/Selic, fiscal/DI, Fed/risco global, minério/petróleo e setores do índice). Sem repetição de consultas, corta no teto `MACRO_RESEARCH_MAX_SEARCHES`.
2. **Buscas no SearXNG:** as consultas são executadas em paralelo com concorrência limitada (3 simultâneas). Cada consulta usa `language` (`pt-BR` ou `en`) e `time_range` (`day` ou `week`) explicitamente, validados de forma fechada. A busca devolve resultados com `title`, `url`, `snippet`, `published_at`, `engines` e a marca `citable`.
3. **Abertura de páginas pelo backend:** o backend deduplica as URLs entre consultas e só abre as marcadas `citable` e permitidas por `PageFetcher` (lista `MACRO_CITABLE_DOMAINS`, HTTPS sem credenciais, redirecionamento para fora da lista recusado), com concorrência máxima de 4. Só tenta abrir até `MACRO_RESEARCH_MAX_FETCHES` URLs. O orçamento de download conta **tentativas**: página bloqueada, ilegível ou com erro também consome uma vaga de tentativa, evitando que o backend fique abrindo páginas indefinidamente.
4. **Pacote entregue ao modelo:** além de `economic_calendar` e `market_correlations`, o JSON anexado traz `search_results` (cada consulta com `query`, `language`, `time_range`, `status`, `results_count` e até **10** resultados — snippets truncados em **500** caracteres) e `pages` (cada página com `url`, `status`, `detail` e `text` — texto só preenchido quando `status == "ok"`, truncado em **12.000** caracteres; nas demais, `text` vai vazio).
5. **Uma única síntese LLM (sem ferramentas):** o backend chama `OPENAI_MODEL_MACRO_ANALYSIS` (fallback `OPENAI_MODEL`) **sem `tools` e sem `tool_choice`**, com `response_format` `json_schema` (`macroeconomic_report`) e o prompt específico do instrumento (`macroeconomic-analysis-wdo-v1` ou `macroeconomic-analysis-win-v1`), produzindo o relatório estruturado final de uma só vez. Não existe segundo modelo de consolidação (`OPENAI_MODEL_MACRO_ANALYST` foi removido). Se a resposta falhar na validação fechada local, o backend faz **no máximo 1 retry** de formato com o diagnóstico do erro — no máximo **2 chamadas LLM** por execução (`research.turns`).

A busca usa uma instância local do **SearXNG**, gratuita e sem chave de provedor:

```bash
make searxng        # sobe a instância com docker compose e espera ficar saudável
make searxng-down   # derruba e remove a instância
make macro-check    # confere SearXNG e a saída JSON estruturada real do modelo macro
```

A instância é definida no `docker-compose.yml` da raiz do repositório: serviço `searxng`, porta `8080`, volume do `deploy/searxng/settings.yml` e healthcheck em `/healthz`. O `make searxng` usa `docker compose up -d --wait`, então o alvo só termina quando a instância está saudável.

`make macro-check` é o preflight: ele verifica que o SearXNG responde JSON e faz **uma chamada LLM pequena real** (sem `tools` e sem pesquisa cheia) pedindo um objeto `no_relevant_news` mínimo no schema `MACRO_REPORT_SCHEMA`, validado por `validate_macro_report`. Assim ele já detecta antes da execução cheia se o modelo/provedor recusa `json_schema` (`model_parameters_unsupported`) ou devolve JSON fora do formato (`invalid_model_output`). Não grava relatório em `macro_executions`.

O modelo do agente macro **não precisa emitir tool calls**: basta responder JSON conforme o schema estrito do relatório. Como não há ferramentas hospedadas nem chamadas de função do modelo, o agente macro funciona em qualquer provedor compatível com OpenAI (`OPENAI_API_BASE_URL`) que atenda chat completions — não exige dialeto OpenRouter nem OpenCode Go.

O orçamento de uma execução é configurável e está no `.env`:

| Variável | Padrão | Efeito |
| --- | --- | --- |
| `SEARXNG_URL` | `http://localhost:8080` | Instância local usada como fonte da busca. |
| `MACRO_RESEARCH_MAX_SEARCHES` | `12` | Teto de consultas web solicitadas por execução. |
| `MACRO_RESEARCH_MAX_FETCHES` | `10` | Teto de downloads de página **tentados** por execução (inclui bloqueadas/ilegíveis). |
| `MACRO_RESEARCH_SEARCH_TIMEOUT_SECONDS` | `20` | Tempo limite de uma consulta. |
| `MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS` | `20` | Tempo limite de um download. |
| `MACRO_RESEARCH_FETCH_MAX_BYTES` | `2000000` | Tamanho máximo de download de uma página (em bytes). |
| `MACRO_RESEARCH_SEARCH_LIMIT` | `25` | Resultados guardados e ordenados por consulta após a chamada (no prompt vão até 10 por consulta). |
| `MACRO_RESEARCH_TIME_RANGE` | `week` | Janela padrão só quando uma chamada a `SearXNGSearchSource.search` omite `time_range`; o catálogo do coletor informa `day` ou `week` explicitamente em todas as consultas. |
| `MACRO_RESEARCH_MIN_PAGE_CHARS` | `400` | Texto mínimo legível para a página contar como `ok` (legível). |
| `MACRO_RESEARCH_USER_AGENT` | navegador | User agent usado pelo backend para abrir as páginas. |
| `MACRO_CALENDAR_URL` | feed público | Feed do calendário econômico. |
| `MACRO_CALENDAR_CURRENCIES` | `USD,EUR,GBP,JPY,CNY` | Moedas mantidas no calendário. |
| `MACRO_CORRELATION_SYMBOLS` | `DX-Y.NYB,^TNX,BZ=F` | Instrumentos lidos como contexto de mercado (símbolos lógicos). |
| `MACRO_CORRELATION_PROVIDERS` | `cnbc,yahoo` | Cadeia ordenada de provedores de cotações (`cnbc` e/ou `yahoo`); vazio ou nome inválido gera `ValueError`. |
| `MACRO_CORRELATION_CNBC_URL` | endpoint público da CNBC | URL do endpoint de cotações em lote da CNBC. |
| `MACRO_CORRELATION_URL` | endpoint público do Yahoo | Template com `{symbol}` usado apenas pelo provedor `yahoo`. |

O relatório aceita no máximo seis fontes, três fatores e três eventos. Como o catálogo é fixo e executado pelo backend, o teto padrão de buscas já percorre os temas prioritários; `MACRO_RESEARCH_MAX_FETCHES` limita quantas páginas serão tentadas independentemente de quantas voltarem ilegíveis.

### O que a coleta garante

- **User-Agent de navegador.** As páginas são abertas com um agente de navegador: vários veículos brasileiros só devolvem texto legível quando a requisição não se anuncia como backend.
- **Página ilegível não confirma nada.** Uma página que responde com menos de `MACRO_RESEARCH_MIN_PAGE_CHARS` caracteres de texto legível é marcada `unreadable` (normalmente renderizada por JavaScript) e chega ao modelo com `text` vazio; nunca pode ser citada em `sources`.
- **Busca ordenada para aproveitar a allowlist.** A ordem crua do motor mistura artigo citável, página de cotação e domínio fora da lista. A busca guarda `MACRO_RESEARCH_SEARCH_LIMIT` resultados e os ordena: citáveis primeiro, depois páginas de cotação e, por último, educacionais e de glossário ("o que é", glossário, curso, simulador). O backend só abre URLs `citable` e da allowlist.
- **Cotação por tentativas e concorrência limitada.** Downloads tentados param em `MACRO_RESEARCH_MAX_FETCHES` e buscas solicitadas em `MACRO_RESEARCH_MAX_SEARCHES`, com até 4 downloads e 3 buscas simultâneos.
- **Busca sem resultado não conta como pesquisa executada.** `searched` (e `executed` na evidência) só avança em buscas que realmente devolveram resultados; consultas vazias ou com erro ficam em `searches`/`calls`, mas não marcam `executed`.

### Fontes de rede social

O relatório não usa redes sociais como fonte. O backend não lê publicações do X nem de qualquer rede social, e só abre páginas da lista permitida (`MACRO_CITABLE_DOMAINS`). O validador rejeita qualquer fonte fora dessa lista, o que inclui `x.com`/`twitter.com`: uma URL social faz o relatório inteiro ser descartado. Além disso, na gravação cada URL de `sources` precisa ser exatamente a URL de uma página aberta com `status: "ok"` naquela execução — uma URL inventada em domínio permitido também é rejeitada. Se uma alegação circular em rede social, o fato só entra quando uma página permitida e lida o confirmar.

### Calendário econômico e contexto de mercado

O relatório inclui dois blocos de apoio no contexto da execução:

- `economic_calendar`: os eventos do calendário com horário de Brasília, nível de impacto, projeção e leitura anterior. O feed público não traz eventos do Brasil nem o valor atual: um dado do Copom ou do IPCA vem de uma página de fonte permitida aberta pelo backend com `status: "ok"`, e um evento só recebe `state: released` quando o valor atual foi confirmado.
- `market_correlations`: as cotações do índice do dólar, do treasury americano de dez anos e do petróleo. Cada item traz `symbol` (o símbolo lógico configurado: `DX-Y.NYB`, `^TNX`, `BZ=F`), `name` (`dxy`, `us10y`, `brent`), `price`, `currency` e `observed_at` (horário real da cotação em UTC — no Brent, que pode ser negociado com atraso, `observed_at` reflete esse atraso). O juro do `^TNX` vem em pontos percentuais (`5.02` significa 5,02%). São **leituras de mercado, não fatos datados**: nunca entram na lista de fontes do relatório e nunca viram fator sozinhas.

As cotações de `market_correlations` são lidas pela cadeia `MACRO_CORRELATION_PROVIDERS` (padrão `cnbc,yahoo`), buscando em cada provedor apenas os instrumentos ainda não obtidos:

- **CNBC (padrão)**: uma única chamada em lote ao endpoint público de cotações (`MACRO_CORRELATION_CNBC_URL`). O backend traduz internamente `DX-Y.NYB` → `.DXY`, `^TNX` → `US10Y` e `BZ=F` → `@BZ.1`, remove `%` do juro (`"5.02%"` vira `5.02`), usa `USD` quando `currencyCode` vem nulo e converte `last_time` (com fuso, como `-0500`) para UTC. Itens com `code` diferente de `0` ou preço inválido/não positivo não contam como leitura.
- **Yahoo Finance (fallback ou escolha explícita)**: uma chamada por símbolo usando o template `MACRO_CORRELATION_URL` (marcador `{symbol}`), espaçadas em 1,5 s. O Yahoo pode responder HTTP 429 por faixa de IP independentemente do espaçamento; nesse caso o fallback não resolve e as leituras ausentes são omitidas.

O calendário fica em cache por dez minutos e as cotações por dois minutos **por configuração efetiva** (provedores, símbolos e URLs): rodar o comando duas vezes seguidas com a mesma configuração não gasta a cota dos endpoints. Se um provedor falha, o backend tenta o próximo da cadeia; os instrumentos que nenhum provedor conseguir entregar são omitidos com aviso no log e a execução continua — se nenhum vier, `market_correlations` chega como lista vazia, sem derrubar o relatório.

Esses dois blocos entram no contexto do **agente macro**, junto com `search_results` e `pages` já coletados pelo backend. O DECISION não recebe `market_correlations` separadamente: recebe o relatório persistido resultante. Se o agente macro mencionar uma cotação em `rationale` ou `channel`, ela chega ao DECISION como contexto textual do relatório, nunca como fonte verificada nem como fator de direção isolado.

### Rotina pré-mercado

A rotina humana das 08h00 às 08h50 — ler as manchetes do dia, conferir o calendário e o fechamento dos mercados asiáticos e europeus — continua válida e complementa a execução automática. A rotina humana serve para o contexto que o backend ainda não tem (a pauta do dia em português).

O comando exige `AGENT_MACRO_CONTEXT_ENABLED=TRUE` no `.env`; sem a variável ele sai com código 1 e orienta a habilitá-la (variáveis antigas como `AGENT_NEWS_ANALYSIS_ENABLED` não têm mais efeito). Com a variável ativa, o comando executa a coleta no backend, chama o agente macro para sintetizar o relatório sem ferramentas, valida de forma fechada e grava **exatamente um** registro em `macro_executions` (append-only) com instrumento, estado, resumo, `report` estruturado, evidência da coleta (`research`), horário de coleta, validade, modelo e versão do prompt (`items` e `rss_evidence` ficam nulos — as colunas existem só para compatibilidade com bancos antigos e não exigem migração). A saída tem o formato:

```text
instrument=WDO state=available cache_id=... valid_until=... age_minutes=0 prompt_version=macroeconomic-analysis-wdo-v1 format=report searches=12 fetches=8 llm_calls=1
```

Nela, `searches` são as buscas solicitadas, `fetches` são as páginas **legíveis** efetivamente lidas e `llm_calls` é o número de chamadas ao modelo de síntese (1, ou 2 quando houve retry de formato). Nada de credencial aparece na saída.

**Falha honesta:** a execução falha com `research_unavailable` e não grava relatório quando nenhuma consulta devolveu resultados no SearXNG (`searched == 0`) ou quando nenhuma página da lista permitida retornou texto legível. Nesses casos — e em erros de provedor/modelo, como `model_not_configured`, `model_parameters_unsupported` ou `invalid_model_output` após o retry único — o comando sai com código 1 e grava um **registro de falha** (`state=unavailable`, `error_code`, `error_detail` seguro e `research` com a evidência de buscas/downloads já feitos). Um relatório parcial nunca é salvo e a validade de um relatório anterior não é prolongada (a rota continua vendo o último relatório válido anterior, com sua idade original). A evidência em `calls` registra `operation` (`search` ou `fetch`), consulta/URL, `status`, contagens e tamanhos de texto.

**Sem reexecução por `no_relevant_news`:** quando as páginas lidas não confirmam fato material, o modelo pode devolver `no_relevant_news` (`bias: unclear`, `confidence: low` e `drivers`, `events` e `sources` vazios). Esse é um desfecho válido, grava um único registro `no_relevant_news` com `report` estruturado e **não** dispara nova pesquisa automática. Retry só existe para correção de formato da resposta do LLM (no máximo 1).

WDO e WIN usam ambos a versão estruturada `macroeconomic-report-v9` (o schema é o mesmo; muda o prompt: `macroeconomic-analysis-wdo-v1` para WDO e `macroeconomic-analysis-win-v1` para WIN): `status`, `summary`, `assessment` (viés, confiança, horizonte, atenção, racional e invalidadores), `drivers` (fatores macro com canal de transmissão), `events` (calendário econômico) e `sources` (até seis fontes verificadas, com URL, nível de confirmação e a leitura individual de cada página: `direction` — efeito no preço do instrumento —, `impact` — `low`/`medium`/`high` — e `channel` — o canal de transmissão; em `events`, `impact` usa `supports_upside`/`supports_downside`/`mixed`/`unclear`). As regras são fechadas: viés `unclear` exige confiança `low`; confiança `high` exige viés direcional, pelo menos dois fatores de relevância `high` e nenhum fator na direção oposta; fatores de relevância `high` em direções opostas proíbem viés direcional (o conjunto vira `unclear` ou `neutral`); `available` exige ao menos um fator e uma fonte; `no_relevant_news` exige as três listas vazias; URL fora da lista permitida **ou fora das URLs efetivamente lidas na execução** é rejeitada. A direção de uma fonte pode divergir do viés agregado. O formato legado de `items` não é mais gravado nem lido: registros antigos sem `report` são ignorados pelo repositório.

O prazo padrão de validade do relatório é de 90 minutos (`MACRO_VALIDITY_MINUTES`, de 1 a 1440) e começa quando a execução termina (`completed_at`). Um relatório sem coleta executada (`research.executed` falso) nunca é reutilizado pela rota, mesmo que esteja gravado. Um relatório vencido continua sendo reutilizado pela rota, marcado com `stale` e com a idade em minutos (`age_minutes`).

Com `AGENT_MACRO_CONTEXT_ENABLED=TRUE`, a rota `POST /v1/analyze` reutiliza o último relatório estruturado do **mesmo** instrumento — WDO ou WIN: ele aparece como bloco de evidência `macroeconomic_news` em `sources` (nome de `type` mantido porque o EA valida esses identificadores) e como `macro_context` no contexto do DECISION, junto com a análise gráfica. O agente de análise gráfica interpreta apenas o gráfico e recebe só evidência `technical`. O registro da análise guarda o `macro_execution_id` do relatório usado e a versão `macro_context` na auditoria. Sem relatório reutilizável do instrumento, nenhum bloco macro é emitido e o DECISION decide apenas com as evidências técnicas. A rota nunca pesquisa no SearXNG, nunca sintetiza macro e nunca grava um novo relatório macro.

## Current analysis status

`GET /health` reports service/contract versions and `agents` with exactly three booleans: `decision`, `technical_interpretation` and `macro_context` (the last reflecting `AGENT_MACRO_CONTEXT_ENABLED`). `POST /v1/analyze` accepts schema 1.5 and an M5 window from 24 hours to 7 days, inclusive; the EA defaults to 24 hours and lets the operator edit it at runtime between 24 and 168 whole hours in the boleta **Configurações** field **Janela de candles (horas)** (`WINDOW_HOURS`, stored in memory for the session only). The window end may lag `sent_at` by up to five minutes. The EA sends in `candles` only closed M5 bars within the window (their opening timestamps within `[window.from, window.to]`), up to 288 recent closed-bar terminal values in `terminal_indicators` (EMA9/20/50, RSI14, ATR14, and Daily VWAP) aligned by candle timestamp to the last 288 bars of `candles`, plus the optional root object `forming_candle` carrying the current **still-forming** M5 bar's live OHLC/volumes and instantaneous shift-0 indicator readings in `forming_candle.indicators`. `current_quote` is **optional** in contract 1.5: when the EA has a fresh usable quote (`SymbolInfoTick` with `bid > 0` and `ask >= bid` and age `<= flow_seconds`, which is 60–300 s and within the contract's 5-minute bound), it is captured before fixing `to_time`/`sent_at` with `sent_at >= current_quote.timestamp` so fresher ticks never trigger `422 invalid_request`. When BID/ASK is missing/unusable or the last quote is older than `flow_seconds` (typically market closed, reference WDO 9h–19h), **the EA does not abort capture**: it still POSTs the snapshot, omitting `current_quote` from the root and adding `"current_quote"`, `"current_quote.bid"` and `"current_quote.ask"` to `unavailable_fields` (`forming_candle` is also omitted when the current bar has already closed). Daily VWAP is computed deterministically by the EA itself (typical price `(high + low + close) / 3` weighted by `tick_volume` minimum 1, reset each broker server day, historical rows using that day's own cumulative VWAP and `forming_candle` adding the live bar to today's closed bars) — no external `Daily_VWAP.ex5` plugin is needed. The backend continues calculating SMA5/SMA20/RSI14/ATR14 independently **on `candles` (closed bars from the EA)** using simple averages for RSI/ATR (unlike MT5 Wilder smoothing), so `forming_candle` never counts toward the 5/20 closed-candle minimums. With fewer than five valid candles the endpoint returns `no_signal` (`insufficient_market_data`). With five to 19 candles the backend calculates available indicators and marks the rest unavailable; from 20 candles it can calculate SMA5/SMA20/RSI14/ATR14. The route runs the chart analysis agent when enabled, then passes its output to DECISION, without RSS, SearXNG searches or macro synthesis. With `AGENT_MACRO_CONTEXT_ENABLED=true` it also reuses the last stored macro report of the same instrument (WDO or WIN), as the `macroeconomic_news` evidence block and as `macro_context` in the decision context. DECISION receives `entry_strictness`, `allowed_entry_types` (from `preferences.allowed_entry_types`, default `["MARKET"]` when omitted) plus `stop_distance_points` and `risk_reward` from `preferences` (also mirrored at the top level of its context) and returns `action` (`BUY`/`SELL`/`NO_SIGNAL`), `entry_type` (`MARKET`/`LIMIT`/`STOP`, strictly from `allowed_entry_types`), `confidence` and `scenario` — never prices. It can return an actionable trade only after the backend computes `entry_price` (quote reference for `MARKET`, deterministic trigger for `LIMIT`/`STOP`), derives the configured plan (stop distance + RR) from it and validates it against tick, broker stop levels (trigger and SL/TP), cost, and positive net return. On DECISION format/schema failure (including disallowed `entry_type` or extra keys), the client makes at most one format retry with the diagnostic (at most 2 DECISION LLM calls), returning HTTP 503 `invalid_model_output` if still invalid; transport/provider HTTP errors do not use this format retry. Partial analysis cannot return an actionable trade. A stale snapshot or quote returns `no_signal` with `stale_market_snapshot`; the clock is checked again after model calls. **When `current_quote` is omitted** (market closed / no BID/ASK), the preflight still requires `sent_at` within `MARKET_SNAPSHOT_MAX_AGE_SECONDS` and ≥ 5 closed candles, runs the technical interpretation LLM when enabled (analyzing closed candles and indicators, with its summary in `sources[0].summary` and full output in `sources[0].data.model_interpretation` — visible in the EA `Fontes` lines), **never calls** `decide` or `review_position` (and skips `validate_feedback_market`/`build_position_metrics`), and returns HTTP 200 `no_signal` with `reason_code: "quote_unavailable"`, `decision: null`, no root `position_feedback` key and `reason` explaining missing BID/ASK and possible closed market (`Sem BID/ASK (possivelmente mercado fechado; referência WDO: 9h às 19h). Leitura gráfica em Fontes; sem ordens.` for WDO — sized to fit fully on the panel's `SCENARIO`+`REASON_DETAIL` lines — and a generic closed-market wording for WIN). On this `no_signal` branch only, `expires_at` is `completed + 1 min` and all `sources[].valid_until` are set to that exact `expires_at` so the EA's source-freshness parser accepts them (safe because `no_signal` never authorizes an order or closes a position; position and SL/TP are preserved even in feedback mode). A structural request/response example without `current_quote` is in `contracts/examples/request-no-quote.json`. Other errors use the contract envelope with `schema_version`, `message_type: error`, `request_id`, and an `error` object containing `code`, `message`, and `retryable`.

Each analysis stores the evidence and versions for the agents that ran in `analyses`, while the HTTP debug middleware also records every HTTP exchange (including 400/422/404/503 and `/health` that never reach `analyses`) in the `http_request_logs` table (see the dedicated section below). Server terminal logs use `request_id` to correlate the request, processing stages, model calls, persistence, and final HTTP response. `ANALYSIS RECEIVED` prints a compact summary of the validated request and latest terminal indicator values, not every candle or indicator row. The EA separately records the complete serialized payload in its existing `request_snapshot` JSONL event before HTTP; this is the local audit source for every sent indicator row. `ANALYSIS INDICATORS` prints the backend-calculated indicators. `ANALYSIS MODELS` shows the effective model IDs, and `MODEL START`/`MODEL RESULT` show each enabled agent's model, prompt version, processing context and normalized output accepted by validation. Stage lines include elapsed milliseconds. `ANALYSIS FINAL` records every `no_signal` at warning level with its reason, every `position_feedback` result with action (`HOLD`/`CLOSE`), `position_id`, direction, reference price, confidence and scenario, and every actionable entry result with BUY/SELL, entry type, reference price, risk/reward, confidence and estimated monetary values. `ANALYSIS RESPONSE` prints the response body and HTTP status. Structured HTTP errors log their envelope; unexpected backend exceptions include a traceback. FastAPI validation failures log method, route, and error count while keeping FastAPI's standard 422 body. Credentials and invalid raw provider responses are not logged.

The chart analysis agent prompt is versioned as `technical-interpretation-v9` (`backend/prompts/technical_interpretation_v9.txt`; `v8`, `v7` and `v6` remain on disk as history). It receives `snapshot` (closed M5 history in `snapshot.candles`, optional live `current_quote` — absent when market closed / no BID-ASK, optional live forming bar `snapshot.forming_candle` with `forming_candle.indicators`, and `snapshot.terminal_indicators`), `terminal_indicators` also mirrored at the top level of the context, backend `indicators` (computed on closed `candles`), and `evidence` (`[technical_evidence]`, backend indicators). The prompt instructs matching `terminal_indicators` to `candles` by `timestamp` (up to the last 288 closed bars, never assuming 1:1 length with larger windows), treating `forming_candle` as mutable live context rather than a confirmed closed bar, treating missing `current_quote` as having no confirmed live price (analyzing closed candles and indicators only, never inventing bid/ask), and keeping terminal (Wilder) and backend (simple average) RSI/ATR sources separate. It focuses on peaks/tops/bottoms, breakouts/pullbacks, saturation/exhaustion and entry timing over the next M5 candles. Version `v9` adds explicit anti-false-relation rules: RSI falling straight toward 30 signals seller strength (not a buy signal — buy requires RSI turn/divergence plus price reaction; mirror for rising RSI toward 70), high volume on directional candles without rejection wicks confirms the move (exhaustion requires wicks/reversal candles/momentum loss), distance from EMAs/VWAP in a trend implies continuation rather than immediate snap-back, prior swing lows/highs are not guaranteed floors/ceilings without price reaction, structure/momentum take precedence over isolated indicators, and three or more consecutive full-body directional candles without rejection wicks indicate continuation (making counter-trend `entry_timing` `avoid` or `wait_pullback` for trend direction, never `favorable` against the move). Its strict JSON output carries `trend` (`bullish`/`bearish`/`sideways`/`unclear`), `momentum` (`positive`/`negative`/`mixed`/`unclear`), `saturation` (`none`/`overbought`/`oversold`/`exhaustion_up`/`exhaustion_down`), `structure` (`top_formation`/`bottom_formation`/`breakout`/`breakdown`/`pullback`/`range`/`unclear`), `support` and `resistance` (positive finite observed prices or `null`, with `support <= resistance`), `entry_timing` (`favorable`/`wait_pullback`/`extended`/`avoid`), `summary` (one Portuguese sentence, 1–240 characters, also shown in the EA `sources` summary) and `rationale` (1–300 characters). Invalid output is retried once with the validation diagnostic and then returns `invalid_model_output` if still invalid. Provider calls can take time, so the snapshot may expire during analysis.

The decision (position-building) prompt is versioned as `market-decision-v13` (`backend/prompts/decision_v13.txt`). It reviews enabled subagent outputs — using `technical_interpretation`'s `saturation`, `structure`, `support`/`resistance` and `entry_timing` to weigh entry timing and tactic — against the snapshot, terminal/backend indicators, attributed evidence and the optional stored macroeconomic report, applying the effective `entry_strictness`, `allowed_entry_types` and the request's `stop_distance_points`, `risk_reward` and top-level `take_profit_distance_points` fit. `take_profit_distance_points` is computed in code (`main.py`) as the effective stop distance floored to whole ticks (minimum 1 tick, identical to `risk.py`) times the RR multiplier (2 for `1:2`, 3 for `1:3`). Version `v13` instructs DECISION to: (1) forbid passive `LIMIT` entries against directional acceleration without confirmed exhaustion (a limit order in a falling-knife move gets filled by continuing flow without confirmation); in strong trend with `extended`/`wait_pullback` timing, choose `NO_SIGNAL` or trend-following `STOP` instead of counter-trend `LIMIT`; (2) prioritize structure/momentum over low RSI, mean distance or left-side support memory; and (3) run a stop/target fit check — compare `stop_distance_points` with ATR/candle size/natural invalidation (prefer `NO_SIGNAL` when the stop is tighter than volatility/invalidation) and estimate the TP zone (`reference_price ± take_profit_distance_points`) against observed `support`/`resistance` and swing highs/lows (prefer `NO_SIGNAL` when TP sits beyond/inside a nearby resistance for BUY or support for SELL, or briefly mention target proximity to a barrier in `scenario` — keeping the key warning within roughly the first 140 characters shown on the panel's `SCENARIO` + `REASON_DETAIL` lines). Playbook per allowed type: `MARKET` for fresh triggers with good immediate timing; `LIMIT` (`BUY` = Buy Limit near support, `SELL` = Sell Limit near resistance) for confirmed pullbacks/range/level rejections (not directional acceleration); `STOP` (`BUY` = Buy Stop above recent swing high, `SELL` = Sell Stop below recent swing low) for trend continuation/breakouts (`breakout`/`breakdown`). Direction always means the position direction after fill. The macro report is optional: when present it informs bias and confidence and is weighed by its age (`age_minutes`/`stale`), never defining entry, stop or target; when absent it is never a reason to abstain by itself. At strictness 0, one concrete M5 trigger can suffice; at 50, supporting context; at 100, strong converging evidence. All levels allow `NO_SIGNAL` and use the same deterministic risk checks. Human-readable `scenario` text is generated in Brazilian Portuguese; schema keys (`action`, `entry_type`, `confidence`, `scenario`) and fixed enum values remain unchanged. `technical-interpretation-v9` itself does not choose order types: its `support`/`resistance` are also used deterministically by `risk.py` as Limit anchors (falling back to recent M5 swing low/high when null or on the wrong side), while Stop anchors use the highest high / lowest low of up to the last 12 M5 candles of `candles` (closed bars) plus one tick and `stops_level_points` margin — `forming_candle` never changes `risk.py` triggers directly. Only the position review (`position-feedback-v1`) prompt is unchanged; both it and DECISION (`market-decision-v13`) receive `forming_candle` inside `snapshot`. In feedback mode, `position_metrics` `mfe_points`/`mae_points` also include `forming_candle` `high`/`low` when `forming_candle` is present with `timestamp <= sent_at` and `timestamp + 5 min > opened_at` (`candles_since_open` still counts only overlapping candles from `candles`).

The `scenario` explanation must be a non-empty string of at most 240 characters and written in Brazilian Portuguese for display in the MetaTrader panel. If the provider returns a malformed decision (or `entry_type` outside `allowed_entry_types`), the backend retries once with the validation diagnostic and responds with `invalid_model_output` (HTTP 503) if still invalid. Raw model responses are not persisted.

A provider API key can alternatively be saved encrypted in the local database, with its encryption key held in the operating system credential vault. The environment or `.env` value takes precedence. Do not put provider credentials in EA inputs or request payloads.

To save a key in the OS vault, run this from the repository root after migrations. `getpass` prompts without echoing the key:

```bash
.venv/bin/python - <<'PY'
from getpass import getpass
from backend.database import get_session_factory
from backend.secrets import ProviderCredentialStore

with get_session_factory()() as session:
    ProviderCredentialStore(session).store(getpass("Provider API key: "))
print("Credential saved encrypted in the local database; encryption key stored in the OS vault.")
PY
```

Run this under the same OS account and with the same `DATABASE_URL` as the service. If the OS vault is unavailable, configure the key in `.env` instead. Credentials saved before the provider-agnostic rename keep their old database label and remain readable; the next save rewrites them under the current label.

The macro refresh command runs deterministic backend collection on SearXNG (searches plus allowlisted page downloads, with no LLM tool calls) and then makes one tool-free synthesis call to the macro model, storing the immutable report with its validity window and its `research` collection audit. A run where no search returned results or no allowlisted page was read fails with `research_unavailable` (persisting a failure record with `research` and no report), so a completed collection with `no_relevant_news` remains distinct from a collection failure. The online route never runs macro collection or synthesis; it only reuses a stored report when the macro context is enabled.

As duas mensagens de cada chamada ao modelo são montadas em camadas distintas: a mensagem `system` é o arquivo versionado correspondente em `backend/prompts/`, carregado por `load_prompt`; a mensagem `user` é montada em código por `build_user_prompt`, em `backend/prompts.py`, e traz o cabeçalho de execução (data/hora UTC e de Brasília, fuso e `request_id` quando disponível), o marcador `--- CONTEXTO (JSON) ---` e o payload JSON íntegro do snapshot, dos indicadores e das evidências. Alterar o texto de instruções exige novo arquivo e nova versão em `PROMPT_VERSIONS`; alterar o user prompt é alteração de código.

## Provedor LLM compatível com a API OpenAI

O backend é agnóstico de provedor: qualquer serviço que exponha `POST {base}/chat/completions` no formato da API OpenAI pode ser usado.

| Aspecto | Comportamento |
| --- | --- |
| `OPENAI_API_BASE_URL` | Base do endpoint. Padrão `https://openrouter.ai/api/v1`; aceita `http://` ou `https://` e remove a barra final. Precisa de um caminho que exponha `/chat/completions`. |
| `OPENAI_API_KEY` | Chave enviada como `Authorization: Bearer`. Pode vir do ambiente, do `.env` ou do cofre local. |
| `OPENAI_MODEL_*` | Um modelo por agente; `OPENAI_MODEL` é o fallback quando o modelo do agente está vazio. |
| `OPENAI_API_TIMEOUT_SECONDS` | Timeout compartilhado das chamadas (0,5–120 s; padrão 60). |
| `response_format` | O corpo sempre pede `json_schema` estrito; a validação final é local e fail-closed. Se o provedor recusar o parâmetro (400/404/422), a resposta é classificada como `model_parameters_unsupported` em vez de retry silencioso — exceto no dialeto Go, que refaz uma única chamada sem `response_format` e valida o JSON pelo prompt e pelos validadores locais. |
| Dialeto OpenRouter | O hint exclusivo `provider: {"require_parameters": true}` só é enviado quando a base configurada é `openrouter.ai`. Nenhuma ferramenta `web_search`/`web_fetch` hospedada é enviada. |
| Dialeto OpenCode Go | Base em `opencode.ai`: envia o header de sessão e os parâmetros opcionais `reasoning_effort`/`max_tokens`. Se o provedor recusar `response_format` (400/404/422), remove `response_format` e repete uma vez, validando o JSON pelo prompt e pelos validadores locais fail-closed. Nenhuma ferramenta hospedada `web_search` é enviada. |
| `OPENAI_API_SESSION_HEADER` / `OPENAI_API_SESSION_ID_PREFIX` | Header de afinidade de sessão do Go (`x-opencode-session`, obrigatório lá: HTTP 400 sem ele). Ausente da configuração, só é enviado na base Go; valor explícito vale para qualquer provedor e string vazia desabilita. O valor enviado é o prefixo configurado + 14 caracteres alfanuméricos aleatórios (ex.: `ses_36a36w936asbgh`), novo a cada requisição ao provedor. |
| `OPENAI_API_REASONING_EFFORT` | `reasoning_effort` enviado no corpo. Não definido: `low` na base Go (o reasoning consome a maior parte do orçamento de tokens) e omitido nos demais provedores; valor explícito sobrepõe e string vazia omite. Recusa do provedor remove o parâmetro e repete a chamada. |
| `OPENAI_API_MAX_TOKENS` | Limite opcional de tokens de completion (inteiro > 0). Não definido, o padrão é do provedor; recusa do provedor remove o parâmetro e repete a chamada. |
| Parâmetros opcionais recusados | Um 400/404/422 que nomeie `temperature`, `reasoning_effort` ou `max_tokens` remove apenas esses parâmetros e repete a chamada enquanto houver parâmetro removido, em qualquer dialeto. Recusa de `response_format` segue o fallback do dialeto Go (sem `response_format`, com validação local) ou falha como `model_parameters_unsupported` fora dele. |

O valor do header de sessão muda a cada requisição ao provedor: o Go espera um identificador estável por conversa para reaproveitar o prompt cache, então esta configuração entrega a cada chamada uma chave de cache distinta e não há reaproveitamento entre chamadas do mesmo agente.

Set `OPENAI_MODEL_TECHNICAL_INTERPRETATION`, `OPENAI_MODEL_DECISION` (also used by position feedback unless `OPENAI_MODEL_POSITION_FEEDBACK` is set) and `OPENAI_MODEL_MACRO_ANALYSIS` to Chat Completions models supporting JSON-schema output (the OpenCode Go dialect can fall back to prompt-enforced JSON validated locally). None of them is required to emit tool calls: the macro agent receives backend-collected SearXNG results and page texts and produces the structured report in one tool-free call on `OPENAI_MODEL_MACRO_ANALYSIS`, with at most one format retry (`OPENAI_MODEL` is the generic fallback when an agent model variable is blank; legacy `OPENAI_MODEL_NEWS_ANALYSIS` and `OPENAI_MODEL_MACRO_ANALYST` are ignored). A macro run where no SearXNG query returned results or no allowlisted page was read is recorded as `research_unavailable` (failure record with `research` evidence) instead of storing a report.

## Contrato de entrada e saída

O único endpoint de análise é POST /v1/analyze. O contrato completo, incluindo tipos, limites, regras temporais, todos os reason_code, envelopes de erro e exemplos, está em [contracts/backend-v1.md](../contracts/backend-v1.md). Essa especificação deve ser atualizada junto com qualquer mudança do validador ou da resposta.

### Corpo de entrada market_snapshot (versão 1.5)

Salvo os campos marcados como opcionais (`preferences.entry_strictness`, `preferences.allowed_entry_types`, `current_quote`, `forming_candle` e `position_feedback`), todos os campos abaixo são obrigatórios, salvo quando o valor pode ser explicitamente null. Envie um objeto JSON (strings contendo JSON serializado são rejeitadas). Timestamps devem ser ISO 8601 com fuso horário; o backend compara os instantes em UTC.

| Campo | Forma e regra |
| --- | --- |
| schema_version | "1.5"; 1.4 e versões anteriores retornam HTTP 400 `unsupported_schema_version`. |
| message_type | "market_snapshot". |
| request_id | UUID válido; retornado para correlação. |
| sent_at | Timestamp de captura. O snapshot/cotação precisa estar dentro de MARKET_SNAPSHOT_MAX_AGE_SECONDS (60 s padrão, máximo 300 s). |
| instrument | Objeto com logical_symbol (WIN ou WDO) e broker_symbol não vazio. |
| symbol_properties | point (`SYMBOL_POINT`), tick_size, tick_value_loss, tick_value_profit: números finitos positivos; stops_level_points: inteiro >= 0 em pontos técnicos do broker, convertido por `point`; digits: inteiro de 0 a 12. Valores de tick são monetários por contrato. |
| timeframe | "M5". |
| window | from e to como timestamps; duração de 24 horas a 7 dias, inclusive; to fica entre sent_at - 5 min e sent_at. O EA envia duração inteira de 24 a 168 h (editável na boleta em `WINDOW_HOURS`, padrão 24 h). |
| server_utc_offset_seconds | Inteiro com o offset do horário do servidor em segundos. |
| history_first_available_at | Timestamp do histórico mais antigo disponível; deve ser <= window.from. |
| current_quote (opcional) | Quando **presente**, deve ser objeto (`null` retorna 422 `invalid_request`) com timestamp, bid, ask, last, volume, volume_real, flags e todas as regras atuais: timestamp entre sent_at - 5 min e sent_at; bid >= 0, ask >= bid, last >= 0; volume inteiro >= 0; volume_real >= 0 ou null; flags inteiro. Quando **omitido** (mercado fechado ou BID/ASK/cotação fresca indisponível — o EA envia a request mesmo assim e lista `current_quote` em `unavailable_fields`), o backend roda a análise gráfica quando habilitada, não chama DECISION nem revisor de posição e devolve HTTP 200 `no_signal` com `reason_code: "quote_unavailable"` e `reason` informando possível mercado fechado (referência WDO 9h–19h para WDO), preservando posição e nunca enviando ordem. |
| tick_flow | from, to, classification_available, buy_volume, sell_volume. Termina exatamente em sent_at e cobre 1–5 minutos (no EA, janela de 60 s quando o polling em segundos configurado for menor que 60 s; senão igual ao polling, até 300 s). Se classification_available for false, ambos os volumes são null; se true, ambos são números >= 0. |
| candles | Array não vazio de objetos com timestamp, open, high, low, close, tick_volume, real_volume, buy_volume, sell_volume. Timestamp crescente e dentro da janela (`window.from <= timestamp <= window.to`); OHLC finito e coerente. Volumes são inteiros >= 0 ou null. O EA envia somente candles **fechados**. São necessários >= 5 candles para análise; 5–19 produzem análise parcial sem decisão acionável; >= 20 habilitam SMA5/SMA20/RSI14/ATR14 (`forming_candle` não conta nesse mínimo). |
| terminal_indicators | Objeto obrigatório de origem MetaTrader5 (ou `synthetic` em testes sintéticos), timeframe M5, definições exatas e valores de 1 a 288 candles fechados recentes. Os timestamps precisam corresponder aos candles de `candles`, estar fechados até `sent_at` e terminar no último candle de `candles`; valores ausentes são null. Inclui EMA9/20/50, RSI14, ATR14 e Daily VWAP (VWAP calculada pelo próprio EA desde o início do dia do servidor de cada barra). |
| forming_candle (opcional) | Quando presente no JSON, deve ser **objeto** (`null` ou não objeto retorna HTTP 422 `invalid_request`). Contém `timestamp` (`window.from <= timestamp <= sent_at`, `> candles[-1].timestamp` e `timestamp + 5 min > sent_at`, ou seja ainda em formação — pode ser > `window.to` se `window.to` estiver até 5 min atrás de `sent_at`), `open`/`high`/`low`/`close` finitos com OHLC coerente, `tick_volume`/`real_volume`/`buy_volume`/`sell_volume` inteiros >= 0 ou `null`, e `indicators` (objeto com `ema_9`, `ema_20`, `ema_50`, `rsi_14`, `atr_14`, `daily_vwap` finitos ou `null`, RSI em 0–100 e demais >= 0) com a leitura instantânea da barra viva. O EA atual sempre o envia. |
| unavailable_fields | Array de strings com os campos indisponíveis (incluindo `terminal_indicators.*` e, quando aplicável, `forming_candle.indicators.*` ou `forming_candle`); nunca substitua dado ausente por zero. |
| preferences | risk_reward = "1:2" ou "1:3"; stop_distance_points e contracts finitos > 0; round_trip_cost_per_contract finito >= 0. `stop_distance_points` usa pontos de mercado (1 ponto = 1,0 unidade de preço) e define a distância da entrada efetiva até o stop loss que o EA aplicará; o take profit é derivado dela pelo RR. O backend deriva e valida o plano (na cotação de referência para `MARKET`, no gatilho determinístico para `LIMIT`/`STOP`), arredondando a distância de stop para baixo ao tick. entry_strictness é opcional, inteiro de 0 a 100, e sobrescreve o valor base do backend (usado só na entrada). `allowed_entry_types` é array opcional não vazio, sem duplicatas, de strings em `MARKET`, `LIMIT`, `STOP` (omitido = `["MARKET"]`; inválido retorna HTTP 422 `invalid_request`; ignorado no modo feedback após validado). Valores monetários usam a moeda da conta. |
| position_feedback (opcional) | Quando presente no JSON, deve ser objeto (`null` retorna HTTP 422): `position_id` (string de 1–20 dígitos ASCII formando inteiro > 0), `direction` (`BUY`/`SELL` da posição), `volume` e `entry_price` (finitos > 0), `stop_loss` e `take_profit` (finitos > 0 ou `null`), `opened_at` (ISO 8601 com fuso, <= `sent_at`), `unrealized_profit` e `daily_realized_points` (números finitos, aceitam negativos; o limite diário não é enviado). Ausente = análise de entrada. |

Regras adicionais e a estrutura JSON completa estão no contrato normativo. Campos extras são ignorados pelo validador atual; não dependa disso para compatibilidade futura. Uma string contendo JSON serializado (ou array/outro tipo que não objeto) é rejeitada com HTTP 422 `invalid_request`. Sintaxe JSON malformada ou corpo vazio pode ser rejeitado pelo FastAPI antes da rota e retornar HTTP 422 no formato FastAPI (`detail`), não no envelope de erro da aplicação.

### Respostas HTTP 200

Conclusões de análise usam schema_version "1.5", message_type "analysis_response", o request_id recebido, timestamps created_at/expires_at, o objeto instrument, status, decision, reason_code, reason e sources — mais a chave `position_feedback` quando `status` é `"position_feedback"`.

| status | decision | reason_code / reason |
| --- | --- | --- |
| actionable | Objeto com direction (BUY/SELL), entry_type (MARKET, LIMIT ou STOP — sempre em `allowed_entry_types` do request), `entry_price` (finito > 0 no tick: gatilho determinístico da ordem pendente para LIMIT/STOP; igual a `reference_price` para MARKET), reference_price (ask/bid da cotação do snapshot, informativo/drift), risk_reward, scenario, confidence, estimated_loss e net_expected_reward. A resposta não contém stop_loss/take_profit: o EA deriva os níveis da cotação viva para MARKET ou do gatilho `entry_price` para LIMIT/STOP, e envia `TRADE_ACTION_DEAL` (MARKET) ou `TRADE_ACTION_PENDING` com `ORDER_TYPE_BUY_LIMIT`/`SELL_LIMIT`/`BUY_STOP`/`SELL_STOP` (revalidando `entry_price` contra a cotação viva sem nunca movê-lo nem converter para mercado). | Ambos null. |
| no_signal | null. | Código snake_case e explicação não vazia. Pode indicar dados insuficientes, snapshot vencido, DECISION desativado, cotação/BID-ASK indisponível (`quote_unavailable` quando `current_quote` foi omitido — análise gráfica roda quando habilitada e `decide` não é chamado), decisão do modelo ou reprovação nas validações de risco. Lista completa em contracts/backend-v1.md. Em requisição com `position_feedback`, `no_signal` nunca fecha posição (inclui `insufficient_market_data` em análise parcial, `stale_market_snapshot`, `decision_agent_disabled`, `quote_unavailable`, `invalid_prices` e `off_tick`). |
| position_feedback (somente em request com `position_feedback`) | null (a chave `position_feedback` está na **raiz** da resposta, não em `decision`). | `reason_code` e `reason` são null. Objeto raiz `position_feedback`: `action` (`HOLD`/`CLOSE`), `position_id` e `direction` ecoados do request, `reference_price` (cotação de saída de referência: bid para BUY, ask para SELL, no tick, informativa), `confidence` (`low`/`medium`/`high`) e `scenario` (1–240 caracteres). |

Em modo feedback, a decisão do modelo (`action` HOLD/CLOSE, `confidence`, `scenario`, prompt `position-feedback-v1`, até 1 retry de formato) não passa pelas regras determinísticas de entrada nova (`risk.py`): saída a mercado não depende de RR, stop level de entrada ou retorno líquido esperado positivo. O backend anexa métricas determinísticas em `position_metrics` (`unrealized_points`, `mfe_points`, `mae_points` — incluindo `forming_candle.high`/`low` quando presentes e sobrepostos à posição com `timestamp <= sent_at` — `giveback_from_mfe_points`, `stop_buffer_points`, `take_profit_remaining_points`, `remaining_reward_risk_ratio`, `minutes_open` etc.) e preenche `position_id`, `direction` e `reference_price` da resposta. A persistência local grava `state = position_feedback` e guarda o objeto do feedback na coluna `decision` para auditoria. Em respostas `no_signal` a chave `position_feedback` nunca é emitida.

estimated_loss inclui perda estimada e custo da operação para a quantidade informada, usando a distância de stop configurada (arredondada ao tick). net_expected_reward é o retorno estimado depois do custo e precisa ser positivo. sources inclui evidência technical, com interpretação do modelo quando executada. Os blocos têm type, status, source, observed_at, valid_until, summary e dados específicos em data. A resposta acionável expira em até um minuto e nunca depois da validade do snapshot/cotação.

### Respostas de erro

Falhas da aplicação retornam schema_version, message_type "error", request_id (ou null) e error: { code, message, retryable }. HTTP 400 identifica versão incompatível; HTTP 422 identifica objeto inválido; HTTP 503 cobre indisponibilidade de credencial/modelo/provedor/armazenamento. Códigos e condições completas constam no contrato normativo. Erros 422 de sintaxe JSON malformada gerados antes da rota seguem o formato padrão do FastAPI.

Falhas internas não tratadas podem resultar em HTTP 500 no formato padrão do FastAPI.

| HTTP | error.code | Significado |
| --- | --- | --- |
| 400 | unsupported_schema_version | Campo schema_version ausente ou diferente de 1.5. |
| 422 | invalid_request | Objeto JSON com campos/tipos/valores que não cumprem o contrato (incluindo `preferences.allowed_entry_types` vazio, com duplicatas ou valores fora de MARKET/LIMIT/STOP). JSON sintaticamente inválido pode receber o 422 padrão do FastAPI. |
| 503 | provider_key_missing | Credencial da API do provedor LLM não configurada. |
| 503 | model_not_configured | Modelo necessário para agente ativo não configurado. |
| 503 | credential_storage_unavailable | Armazenamento local da credencial indisponível. |
| 503 | provider_timeout | Timeout do provedor; retryable=true. |
| 503 | provider_unavailable | Provedor inacessível ou falha HTTP; 429/5xx são repetíveis. |
| 503 | model_parameters_unsupported | Modelo não atende à combinação exigida de ferramentas/saída estruturada. |
| 503 | invalid_model_output | Saída do modelo não corresponde ao schema esperado (no DECISION inclui `entry_type` fora de `allowed_entry_types` ou chaves extras que persistirem após no máximo 1 retry de formato, máximo 2 chamadas LLM do DECISION). |
| 503 | storage_unavailable | Persistência local indisponível; retryable=true. |

Para HTTP 200 no_signal, os reason_code implementados são:

| reason_code | Significado |
| --- | --- |
| insufficient_market_data | Menos de 5 candles válidos, ou dados parciais (5–19 candles) impedem decisão acionável. Em feedback, análise parcial sempre retorna este código (mesmo se o modelo pediu CLOSE). |
| stale_market_snapshot | Snapshot/cotação venceu antes ou durante a análise (entrada ou feedback). |
| decision_agent_disabled | Agente DECISION desligado; subagentes não são executados (entrada ou feedback). |
| model_no_signal | DECISION de entrada não propôs operação (somente entrada; feedback expressa manutenção como `HOLD` em `status: position_feedback`). |
| invalid_direction | Direção candidata não é BUY ou SELL; ou `entry_type` proposto fora de `allowed_entry_types` na checagem defensiva de `risk.py` (na chamada real do LLM, `validate_candidate` barra antes e retorna HTTP 503 `invalid_model_output` após o retry único). |
| symbol_properties_unavailable | Especificações de tick/stops/dígitos não permitem validar o plano derivado (somente entrada). |
| invalid_prices | Cotação de referência, gatilho ou preços derivados sem preço positivo válido, ou gatilho pendente do lado errado em relação a ask/bid (Buy Limit `>= ask`, Sell Limit `<= bid`, Buy Stop `<= ask`, Sell Stop `>= bid`); em feedback, cotação de saída de referência inválida. |
| off_tick | Cotação de referência, gatilho `entry_price`, stop ou alvo derivados não respeitam tick_size (entrada); ou cotação de saída de referência fora do tick em feedback (antes dos modelos). |
| stop_level_violation | Gatilho pendente, stop ou alvo derivados violam distância mínima do broker (somente entrada). |
| risk_limit_unconfigured | Distância de stop, RR, custo ou quantidade necessários são inválidos/ausentes (somente entrada). |
| net_return_non_positive | Custos zeram ou negativam o retorno esperado de entrada nova (somente entrada; não impede fechamento em feedback). |

## Environment settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `BACKEND_HOST` | `127.0.0.1` | Bind address. |
| `BACKEND_PORT` | `9000` | Bind port (1–65535). |
| `BACKEND_LOG_LEVEL` | `info` | Uvicorn log level. |
| `DATABASE_URL` | `sqlite:///./data/assisted_trading.db` | Local SQLAlchemy database. |
| `ANALYSIS_RETENTION_DAYS` | `30` | Retention period for analysis records (1–3650 days). |
| `HTTP_REQUEST_LOG_ENABLED` | `true` | Enables local HTTP request/response debug logging into `http_request_logs` (accepts `true`/`false`, `1`/`0`, `yes`/`no`, `on`/`off`). |
| `HTTP_REQUEST_LOG_RETENTION_DAYS` | `31` | Retention period for HTTP request logs (1–3650 days; `31` is default, larger windows like `60` or `90` are accepted). |
| `MACRO_VALIDITY_MINUTES` | `90` | Validity recorded by the separate macro refresh command (1–1440 minutes). |
| `SEARXNG_URL` | `http://localhost:8080` | Local SearXNG instance used as the web search source of the macro report. |
| `MACRO_RESEARCH_MAX_SEARCHES` | `12` | Web searches allowed in one macro research run. |
| `MACRO_RESEARCH_MAX_FETCHES` | `10` | Page download attempts allowed in one macro collection run (includes blocked/unreadable attempts). |
| `MACRO_RESEARCH_SEARCH_LIMIT` | `25` | Results kept by one search before ranking. |
| `MACRO_RESEARCH_TIME_RANGE` | `week` | Recency filter of the search: `day`, `week`, `month`, `year` or `none`. |
| `MACRO_RESEARCH_MIN_PAGE_CHARS` | `400` | Readable text below this size marks the page as unreadable. |
| `MACRO_RESEARCH_USER_AGENT` | browser agent | User agent used to open pages. |
| `MACRO_CALENDAR_URL` | public feed | Economic calendar feed used by the report events. |
| `MACRO_CALENDAR_CURRENCIES` | `USD,EUR,GBP,JPY,CNY` | Currencies kept in the economic calendar. |
| `MACRO_CORRELATION_SYMBOLS` | `DX-Y.NYB,^TNX,BZ=F` | Logical market instruments read as macro context. |
| `MACRO_CORRELATION_PROVIDERS` | `cnbc,yahoo` | Ordered market-reading provider chain (`cnbc` and/or `yahoo`); empty or unknown names raise `ValueError`. |
| `MACRO_CORRELATION_CNBC_URL` | public CNBC endpoint | CNBC batched quote endpoint used by the `cnbc` provider. |
| `MACRO_CORRELATION_URL` | public Yahoo endpoint | `{symbol}` URL template used only by the `yahoo` provider. |
| `MARKET_SNAPSHOT_MAX_AGE_SECONDS` | `60` | Maximum age of `sent_at` and quote at arrival and completion (1–300 seconds). Raise in `.env` (e.g. `90` or `120`) if LLM chains plus format retries regularly exceed 60s. |
| `AGENT_DECISION_ENABLED` | `true` | Run the principal DECISION agent. |
| `AGENT_DECISION_ENTRY_STRICTNESS` | `50` | Default DECISION entry strictness from 0 to 100 when the request omits the setting. Invalid values prevent startup. |
| `AGENT_MACRO_CONTEXT_ENABLED` | unset | Enables the persisted macro report: allows the manual `refresh-macro` command and the reuse of the stored report by DECISION (shown as `agents.macro_context` in `/health`). Absent means disabled; `AGENT_NEWS_ANALYSIS_ENABLED` is ignored. |
| `AGENT_TECHNICAL_INTERPRETATION_ENABLED` | `true` | Run the chart analysis agent (`technical_interpretation`) online. |
| `OPENAI_API_BASE_URL` | `https://openrouter.ai/api/v1` | Base URL of any OpenAI-compatible chat-completions provider. |
| `OPENAI_MODEL_MACRO_ANALYSIS` | unset | Model for the macroeconomic analysis agent (`macro_analysis`); synthesizes the backend-collected SearXNG data into the structured report in one tool-free call (at most one format retry). Must not emit tool calls. |
| `OPENAI_MODEL_TECHNICAL_INTERPRETATION` | unset | Model for the technical interpretation agent (`technical-interpretation-v9`; reads chart only and never picks order types). |
| `OPENAI_MODEL_DECISION` | unset | Model for the decision agent (entry `market-decision-v13`: chooses `action` and `entry_type` within `allowed_entry_types`; at most one format retry, max 2 LLM calls per analysis). |
| `OPENAI_MODEL_POSITION_FEEDBACK` | unset | Optional model override for position feedback reviews (`position-feedback-v1`); when blank/unset falls back to `OPENAI_MODEL_DECISION` and then `OPENAI_MODEL`. Shares the `AGENT_DECISION_ENABLED` switch and `/health` `agents.decision` flag (no extra health flag is added). |
| `OPENAI_MODEL` | unset | Generic fallback when the resolved agent model (including the position feedback fallback chain) is blank. |
| `OPENAI_API_TIMEOUT_SECONDS` | `60` | Provider timeout (0.5–120 seconds). |
| `OPENAI_API_SESSION_HEADER` | dialect default | Session-affinity header name; unset sends `x-opencode-session` only on an `opencode.ai` base, an explicit value applies to every provider and an empty value disables it. |
| `OPENAI_API_SESSION_ID_PREFIX` | `ses_` | Prefix of the session id sent in the session header; a new random alphanumeric token is generated for every provider request. |
| `OPENAI_API_REASONING_EFFORT` | dialect default | `reasoning_effort` in the request body; unset sends `low` on the Go dialect and omits it elsewhere, an empty value omits it everywhere. |
| `OPENAI_API_MAX_TOKENS` | unset | Optional completion token cap (positive integer); unset keeps the provider default. |
| `OPENAI_API_KEY` | unset | Provider credential; environment/`.env` value takes precedence over a saved vault credential. |

Use `AGENT_DECISION_ENABLED` and `AGENT_TECHNICAL_INTERPRETATION_ENABLED` as the online agent switches, and `AGENT_MACRO_CONTEXT_ENABLED` to enable the persisted macro report (both its manual command and its reuse by DECISION). A boolean value in the legacy `TECHNICAL_INTERPRETATION` variable is still accepted as a switch for compatibility; `OPENROUTER_*` variables and legacy `AGENT_NEWS_ANALYSIS_ENABLED`/`OPENAI_MODEL_NEWS_ANALYSIS`/`OPENAI_MODEL_MACRO_ANALYST` names are ignored, so existing `.env` files must use the current `OPENAI_API_*`/`OPENAI_MODEL_*` and `AGENT_*` names. Model settings should contain only model IDs; if an agent model variable is blank, `OPENAI_MODEL` is used, and if that is also blank the call fails with `model_not_configured` naming the expected variable.

The default database URL is `sqlite:///./data/assisted_trading.db`. Relative SQLite paths resolve from the repository root, independent of the service's working directory. Override it with `DATABASE_URL`, then apply schema updates with `make migrate` (`.venv/bin/alembic upgrade head`). For SQLite the parent directory is created automatically. Database migrations are versioned under `backend/migrations/` (latest `0008_http_request_logs`). `ANALYSIS_RETENTION_DAYS` sets record retention in `analyses` (1–3650 days; default 30), and `HTTP_REQUEST_LOG_RETENTION_DAYS` sets HTTP log retention in `http_request_logs` (1–3650 days; default 31).

## Logs HTTP locais de debug (`http_request_logs`)

Por padrão (`HTTP_REQUEST_LOG_ENABLED=true`), um middleware ASGI local (`backend/http_logs.py`, `HttpRequestLogMiddleware`) grava **cada requisição HTTP recebida e sua resposta HTTP** na tabela `http_request_logs` do mesmo banco SQLite (`DATABASE_URL`), exclusivamente para debug local. Isso complementa a tabela `analyses`, que só grava análises que chegam ao estágio de persistência do domínio — o log HTTP captura também tudo o que é rejeitado antes ou sem `AnalysisRepository.save`.

**O que é gravado em cada linha de `http_request_logs`:**

| Coluna | Conteúdo |
| --- | --- |
| `id` | Chave primária autoincremental. |
| `received_at` | Timestamp UTC de chegada da request no middleware (indexado em `ix_http_request_logs_received_at`). |
| `endpoint` | Path HTTP chamado: `/v1/analyze`, `/health` ou qualquer URL chamada por engano (ex.: `/v1/analyz`, que gera 404 e também é logado). Indexado em `ix_http_request_logs_endpoint`. |
| `method` | Método HTTP (`POST`, `GET` etc.). |
| `request_type` | `message_type` do corpo JSON quando presente e string (ex.: `market_snapshot`); caso contrário o `Content-Type` base (ex.: `application/json`) ou `null`. |
| `request_headers` | JSON com headers recebidos, nomes em minúsculas (duplicatas unidas por `", "`), **omitindo** `authorization`, `proxy-authorization`, `x-api-key`, `api-key` e `cookie` (regra obrigatória de não registrar autenticação). |
| `request_body` | Corpo bruto da request como texto UTF-8 (`errors="replace"`), sem alteração e sem truncamento — inclusive JSON malformado ou `""` quando vazio (coluna `Text`, não `JSON`, para nunca falhar ao salvar corpo inválido). |
| `response_status` | Status HTTP devolvido (`200`, `400`, `404`, `422`, `503`, `500` etc.). |
| `response_headers` | JSON com headers HTTP efetivamente devolvidos na response (`content-type`, `content-length` etc.), omitindo `set-cookie` e cabeçalhos sensíveis. |
| `response_body` | Corpo bruto devolvido na response como texto (`analysis_response`, envelope `error`, `detail` do FastAPI ou corpo de 500 não tratado). Se ocorrer exceção interna não tratada antes da response, grava `[unhandled_exception] <Tipo>: <mensagem>` e relança a exceção original para o Starlette responder o mesmo HTTP 500 de antes. |
| `completed_at` / `duration_ms` | Instante UTC de conclusão e duração total em milissegundos no backend (útil para diagnosticar `stale_market_snapshot` e timeouts). |

**Garantias importantes:**
- **Superfície HTTP inalterada:** o middleware não adiciona rotas (continuam existindo somente `GET /health` e `POST /v1/analyze`, com `/docs`, `/redoc` e `/openapi.json` desativados), não muda body, headers nem status de request/response (o body lido na entrada é reentregue intacto à rota) e não altera `GET /health`. Não existe endpoint HTTP para consultar logs — a leitura é diretamente no SQLite.
- **Fail-open (debug nunca derruba operação):** a gravação roda na mesma thread da requisição (compatível com conexões SQLite locais) protegida por `try/except`. Se a tabela ainda não existir ou o disco falhar, o backend emite um `WARNING` no terminal (sugerindo `make migrate`) e **devolve a resposta HTTP normal**.
- **Aplicação da tabela:** execute `make migrate` ao atualizar para esta versão (migração `0008_http_request_logs`). Sem rodar a migração, a análise continua funcionando normalmente, mas os logs HTTP não serão salvos.
- **Retenção e disco:** `HTTP_REQUEST_LOG_RETENTION_DAYS` (padrão `31`, faixa `1`–`3650` dias — aceita janelas maiores como `45`, `60`, `90` etc.) controla a limpeza automática de linhas antigas (`DELETE` por `received_at`), executada de forma best-effort no máximo uma vez por hora por processo. Como os corpos completos são preservados (snapshots de 24–168 h podem ter dezenas a centenas de KB), o arquivo `.db` pode crescer bastante em 31 dias. Além disso, `DELETE` no SQLite libera páginas para reuso interno, mas não reduz o tamanho físico do arquivo `.db` sozinho; para compactar o arquivo manualmente quando quiser, pare o serviço (ou sem escrita concorrente) e rode `sqlite3 data/assisted_trading.db "VACUUM;"`. Com `HTTP_REQUEST_LOG_ENABLED=false` nenhum log HTTP é gravado.
- **Testes Python que chamam funções da rota diretamente** (`asyncio.run(analyze(payload))`) não passam pelo middleware HTTP e por isso não geram linha em `http_request_logs` — apenas requisições HTTP reais pelo ASGI (EA, `curl`, `httpx.ASGITransport(app=app)`). Valores de autenticação/cookies são omitidos tanto nas requisições quanto nas respostas.

**Como consultar no SQLite** (`sqlite3 data/assisted_trading.db`, ou DB Browser for SQLite):

```sql
-- Últimas 20 requests com status HTTP e latência
SELECT id, received_at, method, endpoint, request_type, response_status, duration_ms
FROM http_request_logs
ORDER BY id DESC
LIMIT 20;

-- Par request/response completo do último erro (4xx/5xx) para descobrir motivo de 422
SELECT request_headers, request_body, response_status, response_headers, response_body
FROM http_request_logs
WHERE response_status >= 400
ORDER BY id DESC
LIMIT 1;

-- Todas as tentativas de um mesmo request_id (inclusive 400/422 que não estão em analyses)
SELECT id, received_at, response_status, request_body, response_body
FROM http_request_logs
WHERE request_body LIKE '%123e4567-e89b-42d3-a456-426614174000%'
   OR response_body LIKE '%123e4567-e89b-42d3-a456-426614174000%'
ORDER BY id DESC;

-- Só requests de análise (ignorando /health)
SELECT id, received_at, response_status, duration_ms
FROM http_request_logs
WHERE endpoint = '/v1/analyze'
ORDER BY id DESC
LIMIT 50;
```

Para formatar um JSON de `request_body` ou `response_body` salvo na linha, copie o texto e use `python -m json.tool` (quando for JSON válido) ou visualize como JSON formatado no DB Browser for SQLite.
