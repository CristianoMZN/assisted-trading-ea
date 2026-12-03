# Local FastAPI backend

## Start

From the repository root, create an isolated Python environment and install the service dependencies. Copy `.env.example` to `.env` and fill in the model and OpenRouter key once; the service and Alembic load this file automatically:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edit .env, set agent switches/models and OPENROUTER_API_KEY
.venv/bin/alembic upgrade head
make backend
```

The normal POST route runs the enabled NEWS and technical subagents in that request, then sends their outputs to DECISION. `refresh-macro` remains an optional manual research/cache command; the POST route no longer depends on its cache. If NEWS is disabled, the route skips RSS and web research and does not require macro context. Apply `.venv/bin/alembic upgrade head` before starting the server.

Keep `.env` local; it is excluded from Git. Environment variables exported by the shell take precedence over values in `.env`. For the OpenRouter key, `OPENROUTER_API_KEY` from the environment or `.env` takes precedence over a credential previously saved in the OS vault/database. The key is sent only by the backend to OpenRouter; never put it in EA inputs or request payloads.

The service version is `0.1.0` and the contract version is `1.1`. It binds to `127.0.0.1:9000` by default. Override the bind address with `BACKEND_HOST`, the port with `BACKEND_PORT`, and the Uvicorn log level with `BACKEND_LOG_LEVEL` (`critical`, `error`, `warning`, `info`, `debug`, or `trace`). `BACKEND_PORT` must be an integer from 1 through 65535.

Set environment variables in the shell that launches the service, for example:

```bash
BACKEND_HOST=127.0.0.1 BACKEND_PORT=8123 BACKEND_LOG_LEVEL=debug .venv/bin/python -m backend
```

The HTTP API has exactly two routes: `GET /health` and `POST /v1/analyze`. FastAPI's generated `/docs`, `/redoc`, and `/openapi.json` routes are disabled. `GET /health` returns service/contract versions and the effective agent flags; `POST /v1/analyze` accepts contract version 1.1 snapshots as JSON. It rejects unsupported versions with HTTP 400 (`unsupported_schema_version`) and malformed or invalid snapshots with HTTP 422 (`invalid_request`). Full request/response fields, the health response, and error envelopes are in [`contracts/backend-v1.md`](../contracts/backend-v1.md).

## Testar a análise pelo Hoppscotch

O teste usa o endpoint real `POST http://127.0.0.1:9000/v1/analyze`. Gere um snapshot sintético novo pelo comando do backend e cole sua saída no Hoppscotch como Body `application/json` raw. Exemplo WDO:

```bash
.venv/bin/python -m backend generate-test-request --instrument WDO --broker-symbol WDOZ26 --bid 5422.0 --ask 5422.5 --window-minutes 1440
```

`--window-minutes` aceita de `1440` (24 horas, padrão quando a opção é omitida) a `10080` (7 dias), em múltiplos de 5. O comando valida o corpo antes de imprimir o JSON com um novo `request_id`, timestamps atuais e candles M5 sintéticos. Gere um corpo novo antes de cada envio. Veja o [guia do Hoppscotch](HOPSCOTCH.md#enviar-um-snapshot-novo-pelo-endpoint-real) para copiar direto para a área de transferência.

Comece com 24 horas nos testes. O backend envia o snapshot completo no contexto dos agentes de interpretação técnica e decisão quando eles estão habilitados. O gerador produz 288 candles em 24 horas e 2.016 em 7 dias. Uma janela maior aumenta o consumo de tokens e pode atingir o limite de contexto do modelo.

Para escolher o rigor de entrada por requisição, acrescente `--entry-strictness 25` ao comando. O gerador envia `preferences.entry_strictness`. Sem a opção, o DECISION usa o valor base do backend.

No Hoppscotch, confira `GET http://127.0.0.1:9000/health` para ver os agentes ativos. Envie o snapshot para `POST /v1/analyze`: o request seguirá o fluxo normal de NEWS, interpretação técnica e DECISION conforme os flags configurados e as validações de risco. NEWS habilitado pode pesquisar notícias e consumir chamadas do provedor; para um teste sem pesquisa, desative `AGENT_NEWS_ANALYSIS_ENABLED` e reinicie o backend. A resposta `no_signal` pode ser uma conclusão válida dos agentes/regras; `actionable` é apenas uma resposta validada, não uma ordem enviada pelo backend.

O corpo JSON deve ser enviado como objeto. Se alguma variável do Hoppscotch o converter em string JSON, o backend também decodifica essa camada antes de validar; JSON inválido ou que não represente um objeto recebe `invalid_request`.

`stale_market_snapshot` indica que o corpo enviado ou a cotação envelheceu; não reutilize JSON copiado de um envio anterior. Um HTTP 200 `no_signal` pode ser uma conclusão válida dos agentes ou das regras de risco e não significa falha no envio. Se NEWS estiver ativo e a pesquisa falhar, a API devolve o erro estruturado do provedor; desative `AGENT_NEWS_ANALYSIS_ENABLED` e reinicie o backend para operar sem esse agente.

Em uma sessão de testes sintéticos mais longa, execute a atualização com validade de duas horas, sem alterar o `.env` do servidor:

```bash
MACRO_VALIDITY_MINUTES=120 .venv/bin/python -m backend refresh-macro --instrument WDO
```

O prazo começa quando a pesquisa termina e aparece como `valid_until` na saída do comando. A variável aplicada ao comando afeta apenas o **novo registro**; não revalida resultados já vencidos. Para uma análise operacional, escolha a validade do contexto macro conforme a atualidade exigida e mantenha a configuração normal do serviço.

O comando gera preços e candles sintéticos para testar o fluxo, sem representar cotação real ou recomendação de negociação. O passo a passo detalhado e o diagnóstico de respostas estão em [`HOPSCOTCH.md`](HOPSCOTCH.md).

## Current analysis status

`GET /health` reports service/contract versions and the active agent flags. `POST /v1/analyze` accepts schema 1.1 and an M5 window from 24 hours to 7 days, inclusive; the snapshot generator and EA default to 24 hours. The window end may lag `sent_at` by up to five minutes. With fewer than five valid candles the endpoint returns `no_signal` (`insufficient_market_data`). With five to 19 candles the backend calculates available indicators and marks the rest unavailable; from 20 candles it can calculate SMA5/SMA20/RSI14/ATR14. The route runs NEWS and technical interpretation only when enabled, then passes their outputs and the enabled-agent list to DECISION. If NEWS is disabled, the route does not collect RSS, query the web, or read macro cache. DECISION can return an actionable trade only after deterministic price, tick, stop, RR, loss, cost, and positive net return checks. Partial analysis cannot return an actionable trade. A stale snapshot or quote returns `no_signal` with `stale_market_snapshot`; the clock is checked again after model calls. Other errors use the contract envelope with `schema_version`, `message_type: error`, `request_id`, and an `error` object containing `code`, `message`, and `retryable`.

Each analysis stores the evidence and versions for the agents that ran; live NEWS evidence has no macro cache ID. Server terminal logs use `request_id` to correlate the request, processing stages, model calls, persistence, and final HTTP response. `ANALYSIS RECEIVED` prints the validated request's instrument, timeframe, timestamps/window, quote, tick flow, symbol properties, preferences, missing fields, active agents, candle count and first/last candle details. It deliberately summarizes candle history instead of printing every candle. `ANALYSIS INDICATORS` prints the calculated indicators. `ANALYSIS MODELS` shows the effective model IDs, and `MODEL START`/`MODEL RESULT` show each enabled agent's model, prompt version, processing context and normalized output accepted by validation. Stage lines include elapsed milliseconds. `ANALYSIS FINAL` records every `no_signal` at warning level with its reason and every actionable result with BUY/SELL, entry type, reference price, stop, target, risk/reward and estimated monetary values. `ANALYSIS RESPONSE` prints the response body and HTTP status. Structured HTTP errors log their envelope; unexpected backend exceptions include a traceback. FastAPI validation failures log method, route, and error count while keeping FastAPI's standard 422 body. Credentials and invalid raw provider responses are not logged. Match `request_id` with the saved database record to inspect the full received snapshot.

The technical prompt is versioned as `technical-interpretation-v2`. It asks for a single Portuguese sentence of at most 180 characters in `summary`; the backend validates a non-empty string with a hard 240-character limit. Invalid technical output returns `invalid_model_output`. Only the NEWS agent retries this error once with format feedback. Provider calls can take time, so the snapshot may expire during analysis.

The decision prompt is versioned as `market-decision-v5`. It reviews the enabled subagent outputs against the snapshot, indicators, and attributed evidence using the effective entry strictness. At 0, one concrete M5 trigger can suffice. At 50, the agent looks for supporting context. At 100, it requires strong, converging evidence. All levels allow `NO_SIGNAL` and use the same deterministic risk checks. The backend logs the effective value with the request ID when calling DECISION. Human-readable `scenario` text is generated in Brazilian Portuguese; schema keys and fixed enum values remain unchanged.

The `scenario` explanation must be a non-empty string of at most 240 characters and written in Brazilian Portuguese for display in the MetaTrader panel. If OpenRouter returns a malformed decision, the backend responds with `invalid_model_output` and a safe validation reason. Raw model responses are not persisted.

An OpenRouter key can alternatively be saved encrypted in the local database, with its encryption key held in the operating system credential vault. The environment or `.env` value takes precedence. Do not put provider credentials in EA inputs or request payloads.

To save a key in the OS vault, run this from the repository root after migrations. `getpass` prompts without echoing the key:

```bash
.venv/bin/python - <<'PY'
from getpass import getpass
from backend.database import get_session_factory
from backend.secrets import OpenRouterCredentialStore

with get_session_factory()() as session:
    OpenRouterCredentialStore(session).store(getpass("OpenRouter API key: "))
print("Credential saved encrypted in the local database; encryption key stored in the OS vault.")
PY
```

Run this under the same OS account and with the same `DATABASE_URL` as the service. If the OS vault is unavailable, configure the key in `.env` instead.

News feeds are configured with a comma-separated `NEWS_RSS_URLS` list of up to five HTTPS RSS or Atom URLs. When NEWS is enabled, each normal POST collects these feeds with a four-second timeout and a two-megabyte response limit before web research. The optional refresh command uses the same adapter and stores `available`, `empty`, `unavailable`, or `not_configured` per source with collection timestamps. A failed feed remains distinct from a completed macro search with `no_relevant_news`.

Set `OPENROUTER_MODEL_NEWS_ANALYSIS`, `OPENROUTER_MODEL_TECHNICAL_INTERPRETATION`, and `OPENROUTER_MODEL_DECISION` to Chat Completions models that support strict JSON-schema output; the news model must also support server-side web search and fetch tools. They may use the same model or different models. The Decider family uses OpenRouter's separate Decisions API and cannot serve as `OPENROUTER_MODEL_DECISION` in this backend. If the news model is unset, it falls back to the technical-interpretation model, then the legacy `OPENROUTER_MODEL`. The NEWS agent uses versioned prompts `news_analysis_wdo_v7.txt` and `news_analysis_win_v7.txt`. Its hosted web tools allow up to three searches (eight total results) and four page fetches (3,500 content tokens each), restricted to the official and financial domains in `backend/openrouter.py`. It returns at most four selected items so each can be opened. The prompts exclude static contract pages and historical facts without a currently relevant macroeconomic channel. Each item must contain the exact consulted HTTPS URL, fact, and effect relative to the requested instrument. The v7 prompts require short, non-empty `transmission_channel` text backed by the consulted source; unsupported items must be discarded. `invalid_model_output` reports field names/counts or safe validation errors without raw content. The API retries this error once with safe format feedback; it never fabricates missing facts or URLs. A completed search with no relevant items is usable as `no_relevant_news`; web failure is `unavailable` and cannot feed a decision. The web search engine and model token usage may incur OpenRouter charges. `OPENROUTER_TIMEOUT_SECONDS` sets the shared request timeout (0.5–120 seconds; default 60). The old `OPENROUTER_MODEL` value remains a fallback for existing installations when an agent-specific model is blank.

## Contrato de entrada e saída

O único endpoint de análise é POST /v1/analyze. O contrato completo, incluindo tipos, limites, regras temporais, todos os reason_code, envelopes de erro e exemplos, está em [contracts/backend-v1.md](../contracts/backend-v1.md). Essa especificação deve ser atualizada junto com qualquer mudança do validador ou da resposta.

### Corpo de entrada market_snapshot (versão 1.1)

Todos os campos abaixo são obrigatórios, salvo quando o valor pode ser explicitamente null. Envie um objeto JSON. Timestamps devem ser ISO 8601 com fuso horário; o backend compara os instantes em UTC.

| Campo | Forma e regra |
| --- | --- |
| schema_version | "1.1"; outras versões retornam HTTP 400. |
| message_type | "market_snapshot". |
| request_id | UUID válido; retornado para correlação. |
| sent_at | Timestamp de captura. O snapshot/cotação precisa estar dentro de MARKET_SNAPSHOT_MAX_AGE_SECONDS (30 s padrão, máximo 300 s). |
| instrument | Objeto com logical_symbol (WIN ou WDO) e broker_symbol não vazio. |
| symbol_properties | point, tick_size, tick_value_loss, tick_value_profit: números finitos positivos; stops_level_points: inteiro >= 0; digits: inteiro de 0 a 12. Valores de tick são monetários por contrato. |
| timeframe | "M5". |
| window | from e to como timestamps; duração de 24 horas a 7 dias, inclusive; to fica entre sent_at - 5 min e sent_at. |
| server_utc_offset_seconds | Inteiro com o offset do horário do servidor em segundos. |
| history_first_available_at | Timestamp do histórico mais antigo disponível; deve ser <= window.from. |
| current_quote | timestamp, bid, ask, last, volume, volume_real, flags. Timestamp entre sent_at - 5 min e sent_at; bid >= 0, ask >= bid, last >= 0; volume inteiro >= 0; volume_real >= 0 ou null; flags inteiro. |
| tick_flow | from, to, classification_available, buy_volume, sell_volume. Termina exatamente em sent_at e cobre 1–5 minutos. Se classification_available for false, ambos os volumes são null; se true, ambos são números >= 0. |
| candles | Array não vazio de objetos com timestamp, open, high, low, close, tick_volume, real_volume, buy_volume, sell_volume. Timestamp crescente e dentro da janela; OHLC finito e coerente. Volumes são inteiros >= 0 ou null. São necessários >= 5 candles para análise; 5–19 produzem análise parcial sem decisão acionável; >= 20 habilitam SMA5/SMA20/RSI14/ATR14. |
| unavailable_fields | Array de strings com os campos indisponíveis; nunca substitua dado ausente por zero. |
| preferences | risk_reward = "1:2" ou "1:3"; max_stop_points, max_loss_per_trade, daily_loss_limit, contracts finitos > 0; round_trip_cost_per_contract finito >= 0. entry_strictness é opcional, inteiro de 0 a 100, e sobrescreve o valor base do backend. Valores monetários usam a moeda da conta. |

Regras adicionais e a estrutura JSON completa estão no contrato normativo. Campos extras são ignorados pelo validador atual; não dependa disso para compatibilidade futura. O serviço aceita uma camada de string JSON válida para compatibilidade com clientes que serializam o body. Sintaxe JSON malformada pode ser rejeitada pelo FastAPI antes da rota e retornar HTTP 422 no formato FastAPI (detail), não no envelope de erro da aplicação.

### Respostas HTTP 200

Conclusões de análise usam schema_version "1.1", message_type "analysis_response", o request_id recebido, timestamps created_at/expires_at, o objeto instrument, status, decision, reason_code, reason e sources.

| status | decision | reason_code / reason |
| --- | --- | --- |
| actionable | Objeto com direction (BUY/SELL), entry_type (MARKET), reference_price, stop_loss, take_profit, risk_reward, scenario, confidence, estimated_loss e net_expected_reward. | Ambos null. |
| no_signal | null. | Código snake_case e explicação não vazia. Pode indicar dados insuficientes, snapshot vencido, DECISION desativado, decisão do modelo ou reprovação nas validações de risco. Lista completa em contracts/backend-v1.md. |

estimated_loss inclui perda estimada e custo da operação para a quantidade informada. net_expected_reward é o retorno estimado depois do custo e precisa ser positivo. sources inclui evidência technical; com agentes ativos pode incluir blocos news por feed RSS e macroeconomic_news da pesquisa do agente NEWS. Os blocos têm type, status, source, observed_at, valid_until, summary e dados específicos em data. A resposta acionável expira em até um minuto e nunca depois da validade do snapshot/cotação.

### Respostas de erro

Falhas da aplicação retornam schema_version, message_type "error", request_id (ou null) e error: { code, message, retryable }. HTTP 400 identifica versão incompatível; HTTP 422 identifica objeto inválido; HTTP 503 cobre indisponibilidade de credencial/modelo/provedor/armazenamento. Códigos e condições completas constam no contrato normativo. Erros 422 de sintaxe JSON malformada gerados antes da rota seguem o formato padrão do FastAPI.

Falhas internas não tratadas podem resultar em HTTP 500 no formato padrão do FastAPI.

| HTTP | error.code | Significado |
| --- | --- | --- |
| 400 | unsupported_schema_version | Campo schema_version ausente ou diferente de 1.1. |
| 422 | invalid_request | Objeto JSON com campos/tipos/valores que não cumprem o contrato. JSON sintaticamente inválido pode receber o 422 padrão do FastAPI. |
| 503 | provider_key_missing | Credencial OpenRouter não configurada. |
| 503 | model_not_configured | Modelo necessário para agente ativo não configurado. |
| 503 | credential_storage_unavailable | Armazenamento local da credencial indisponível. |
| 503 | provider_timeout | Timeout do provedor; retryable=true. |
| 503 | provider_unavailable | Provedor inacessível ou falha HTTP; 429/5xx são repetíveis. |
| 503 | model_parameters_unsupported | Modelo não atende à combinação exigida de ferramentas/saída estruturada. |
| 503 | invalid_model_output | Saída do modelo não corresponde ao schema esperado. |
| 503 | research_unavailable | Pesquisa NEWS obrigatória falhou; retryable=true. |
| 503 | storage_unavailable | Persistência local indisponível; retryable=true. |

Para HTTP 200 no_signal, os reason_code implementados são:

| reason_code | Significado |
| --- | --- |
| insufficient_market_data | Menos de 5 candles válidos, ou dados parciais (5–19 candles) impedem decisão acionável. |
| stale_market_snapshot | Snapshot/cotação venceu antes ou durante a análise. |
| decision_agent_disabled | Agente DECISION desligado; subagentes não são executados. |
| model_no_signal | DECISION não propôs operação. |
| invalid_direction | Direção candidata não é BUY ou SELL. |
| symbol_properties_unavailable | Especificações de tick/stops não permitem validar o risco. |
| invalid_prices | Entrada, stop ou alvo sem preço positivo válido. |
| entry_price_mismatch | Preço de entrada diverge da cotação por mais de um tick. |
| invalid_price_order | Ordem dos preços não é coerente com a direção. |
| off_tick | Algum preço não respeita tick_size. |
| stop_level_violation | Stop/alvo viola distância mínima do broker. |
| risk_limit_unconfigured | Limite, custo ou quantidade necessários são inválidos/ausentes. |
| max_stop_exceeded | Stop excede max_stop_points. |
| risk_reward_mismatch | Relação risco-retorno difere da preferência ou da geometria dos preços. |
| max_loss_exceeded | Perda estimada incluindo custo excede max_loss_per_trade. |
| net_return_non_positive | Custos zeram ou negativam o retorno esperado. |

## Environment settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `BACKEND_HOST` | `127.0.0.1` | Bind address. |
| `BACKEND_PORT` | `9000` | Bind port (1–65535). |
| `BACKEND_LOG_LEVEL` | `info` | Uvicorn log level. |
| `DATABASE_URL` | `sqlite:///./data/assisted_trading.db` | Local SQLAlchemy database. |
| `ANALYSIS_RETENTION_DAYS` | `30` | Retention period (1–3650 days). |
| `MACRO_VALIDITY_MINUTES` | `15` | Validity recorded for cached or live macro research evidence (1–1440 minutes). |
| `MARKET_SNAPSHOT_MAX_AGE_SECONDS` | `30` | Maximum age of `sent_at` and quote at arrival and completion (1–300 seconds). |
| `AGENT_DECISION_ENABLED` | `true` | Run the principal DECISION agent. |
| `AGENT_DECISION_ENTRY_STRICTNESS` | `50` | Default DECISION entry strictness from 0 to 100 when the request omits the setting. Invalid values prevent startup. |
| `AGENT_NEWS_ANALYSIS_ENABLED` | `true` | Run NEWS on each normal POST; when false, the request skips RSS and web research. |
| `AGENT_TECHNICAL_INTERPRETATION_ENABLED` | `true` | Run the technical interpretation subagent. |
| `NEWS_RSS_URLS` | unset | Comma-separated list of up to five HTTPS RSS/Atom feeds; each has a 4-second timeout and 2 MB response cap. |
| `OPENROUTER_MODEL_NEWS_ANALYSIS` | unset | Model for macroeconomic news research using OpenRouter web search/fetch. |
| `OPENROUTER_MODEL_TECHNICAL_INTERPRETATION` | unset | Model for the technical interpretation agent. |
| `OPENROUTER_MODEL_DECISION` | unset | Model for the decision agent. |
| `OPENROUTER_MODEL` | unset | Deprecated compatibility fallback for all three agents. |
| `OPENROUTER_TIMEOUT_SECONDS` | `60` | Provider timeout (0.5–120 seconds). |
| `OPENROUTER_API_KEY` | unset | OpenRouter credential; environment/`.env` value takes precedence over a saved vault credential. |

Use the `AGENT_*_ENABLED` flags as the canonical switches. Boolean values in legacy `TECHNICAL_INTERPRETATION` or `OPENROUTER_MODEL_*` variables are accepted as switches for compatibility, but those `OPENROUTER_MODEL_*` settings should otherwise contain only model IDs.

The default database URL is `sqlite:///./data/assisted_trading.db`. Relative SQLite paths resolve from the repository root, independent of the service's working directory. Override it with `DATABASE_URL`, then apply schema updates with `.venv/bin/alembic upgrade head`. For SQLite the parent directory is created automatically. Database migrations are versioned under `backend/migrations/`. `ANALYSIS_RETENTION_DAYS` sets record retention (1–3650 days; default 30).
