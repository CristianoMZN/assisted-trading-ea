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

`make backend` starts the server in the foreground (press `Ctrl+C` to stop it). Other useful targets from the repository root are `make test` for the complete Python test suite and `make snapshot INSTRUMENT=WDO BROKER_SYMBOL=WDOZ26 BID=5422.0 ASK=5422.5` to print a fresh synthetic request for Hoppscotch. The snapshot target also accepts optional `WINDOW_MINUTES` (1440–10080, default 1440) and `ENTRY_STRICTNESS` (0–100). Apply `make migrate` before starting the server and whenever a new database migration is introduced.

The POST route runs technical interpretation when enabled, then sends its output to DECISION. The news agent never runs online: the route never collects RSS and never performs web research. What the route may reuse is the macroeconomic report persisted by the separate manual command: with `AGENT_NEWS_ANALYSIS_ENABLED=TRUE` the backend loads the last stored report of the same instrument from SQLite and hands it to DECISION, without researching anything. `refresh-macro` remains a separate manual research command.

Keep `.env` local; it is excluded from Git. Environment variables exported by the shell take precedence over values in `.env`. For the provider key, `OPENAI_API_KEY` from the environment or `.env` takes precedence over a credential previously saved in the OS vault/database. The key is sent only by the backend to the configured LLM provider; never put it in EA inputs or request payloads.

The service version is `0.1.0` and the contract version is `1.5`. It binds to `127.0.0.1:9000` by default. Override the bind address with `BACKEND_HOST`, the port with `BACKEND_PORT`, and the Uvicorn log level with `BACKEND_LOG_LEVEL` (`critical`, `error`, `warning`, `info`, `debug`, or `trace`). `BACKEND_PORT` must be an integer from 1 through 65535.

Set environment variables in the shell that launches the service, for example:

```bash
BACKEND_HOST=127.0.0.1 BACKEND_PORT=8123 BACKEND_LOG_LEVEL=debug .venv/bin/python -m backend
```

The HTTP API has exactly two routes: `GET /health` and `POST /v1/analyze`. FastAPI's generated `/docs`, `/redoc`, and `/openapi.json` routes are disabled. `GET /health` returns service/contract versions and the effective agent flags; `POST /v1/analyze` accepts contract version 1.5 snapshots as JSON. Version 1.4 and other unsupported versions are rejected with HTTP 400 (`unsupported_schema_version`). The market-point stop unit introduced in 1.3 is unchanged; in 1.5 the backend returns only the direction and the EA derives the execution levels. Malformed JSON may receive the framework's HTTP 422 `detail` response; decoded but invalid snapshots receive `invalid_request`. Full request/response fields, the health response, and error envelopes are in [`contracts/backend-v1.md`](../contracts/backend-v1.md).

For migration from 1.3, update the backend and EA together. Do not send old clients against this backend: schema 1.3 is rejected because it does not include the terminal indicator series.

## Testar a análise pelo Hoppscotch

O teste usa o endpoint real `POST http://127.0.0.1:9000/v1/analyze`. Gere um snapshot sintético novo pelo comando do backend e cole sua saída no Hoppscotch como Body `application/json` raw. Exemplo WDO:

```bash
.venv/bin/python -m backend generate-test-request --instrument WDO --broker-symbol WDOZ26 --bid 5422.0 --ask 5422.5 --window-minutes 1440
```

`--window-minutes` aceita de `1440` (24 horas, padrão quando a opção é omitida) a `10080` (7 dias), em múltiplos de 5. O comando valida o corpo antes de imprimir o JSON com um novo `request_id`, timestamps atuais e candles M5 sintéticos. Gere um corpo novo antes de cada envio.

Comece com 24 horas nos testes. O backend envia o snapshot completo no contexto dos agentes de interpretação técnica e decisão quando eles estão habilitados. O gerador produz 288 candles em 24 horas e 2.016 em 7 dias. Uma janela maior aumenta o consumo de tokens e pode atingir o limite de contexto do modelo.

Para escolher o rigor de entrada por requisição, acrescente `--entry-strictness 25` ao comando. O gerador envia `preferences.entry_strictness`. Sem a opção, o DECISION usa o valor base do backend.

No Hoppscotch, confira `GET http://127.0.0.1:9000/health` para ver os agentes ativos. Envie o snapshot para `POST /v1/analyze`: o request seguirá a interpretação técnica e DECISION conforme os flags configurados e as validações de risco. NEWS permanece inativo independentemente da configuração legada. A resposta `no_signal` pode ser uma conclusão válida dos agentes/regras; `actionable` é apenas uma resposta validada, não uma ordem enviada pelo backend.

O corpo JSON deve ser enviado como objeto. Se alguma variável do Hoppscotch o converter em string JSON, o backend também decodifica essa camada antes de validar; JSON inválido ou que não represente um objeto recebe `invalid_request`.

`stale_market_snapshot` indica que o corpo enviado ou a cotação envelheceu; não reutilize JSON copiado de um envio anterior. Um HTTP 200 `no_signal` pode ser uma conclusão válida dos agentes ou das regras de risco e não significa falha no envio.

## Relatório macroeconômico por comando manual

A pesquisa macroeconômica é um comando separado, executado manualmente (tipicamente de hora em hora, no horário da B3):

```bash
make macro-analysis INSTRUMENT=WDO
# equivalente a:
.venv/bin/python -m backend refresh-macro --instrument WDO
```

### A pesquisa web é executada pelo backend

O provedor LLM configurado não oferece busca web hospedada, então o backend declara as ferramentas `web_search` e `web_fetch` como funções comuns, executa as duas localmente e devolve o resultado ao modelo. A execução roda em duas fases na mesma conversa:

- **Fase de coleta:** o modelo conduz as ferramentas, guiado pelo catálogo de consultas por tema do prompt (intervenção do BCB, fluxo cambial, posicionamento na B3, juros e fiscal, Tesouries e Fed, dados americanos, CFTC, emergentes e commodities), até encerrar a coleta.
- **Fase de consolidação:** o backend anexa a instrução de consolidação e faz uma chamada sem ferramentas — opcionalmente em um modelo dedicado (`OPENAI_MODEL_MACRO_ANALYST`) — que transforma o material coletado no relatório final.

- `web_search(query, language, time_range)`: consulta a web pública e devolve até vinte e cinco resultados com URL, título, trechos e a marca `citable`. `language` é opcional (`pt-BR`, padrão, ou `en` para a imprensa americana e global) e `time_range` é opcional (`day` para temas intradiários, `week` para dados semanais; o padrão global é `MACRO_RESEARCH_TIME_RANGE`).
- `web_fetch(url)`: abre a página e devolve o texto legível. Só abre URLs da lista de fontes permitidas; as demais são recusadas, e um redirecionamento para fora da lista também é recusado.

A busca usa uma instância local do **SearXNG**, gratuita e sem chave de provedor:

```bash
make searxng        # sobe a instância com docker compose e espera ficar saudável
make searxng-down   # derruba e remove a instância
make macro-check    # confere SearXNG e a emissão de tool calls pelo modelo
```

A instância é definida no `docker-compose.yml` da raiz do repositório: serviço `searxng`, porta `8080`, volume do `deploy/searxng/settings.yml` e healthcheck em `/healthz`. O `make searxng` usa `docker compose up -d --wait`, então o alvo só termina quando a instância está saudável.

`make macro-check` é o preflight: ele verifica que o SearXNG responde JSON, que o modelo do agente macro emite chamadas de ferramenta e informa qual modelo faz a consolidação (`OPENAI_MODEL_MACRO_ANALYST` ou o próprio modelo de pesquisa). Sem isso, a execução falharia no fim, depois de gastar a chamada completa.

O modelo do agente macro precisa suportar tool calls no provedor configurado. Modelos como `claude-haiku-5-5`, `gpt-6-luna`, `qwen3.8-max` e `kimi-k3` emitem chamadas; a família `deepseek-*` não emite nesse endpoint, e o preflight avisa.

O orçamento de uma execução é configurável e está no `.env`:

| Variável | Padrão | Efeito |
| --- | --- | --- |
| `SEARXNG_URL` | `http://localhost:8080` | Instância local usada como fonte da busca. |
| `MACRO_RESEARCH_MAX_SEARCHES` | `12` | Consultas web por execução. |
| `MACRO_RESEARCH_MAX_FETCHES` | `10` | Páginas abertas por execução. |
| `MACRO_RESEARCH_MAX_TURNS` | `16` | Turnos do modelo por execução, incluindo a consolidação. |
| `MACRO_RESEARCH_SEARCH_TIMEOUT_SECONDS` | `20` | Tempo limite de uma consulta. |
| `MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS` | `20` | Tempo limite de um download. |
| `MACRO_RESEARCH_FETCH_MAX_BYTES` | `2000000` | Tamanho máximo de uma página. |
| `MACRO_RESEARCH_SEARCH_LIMIT` | `25` | Resultados guardados por consulta. |
| `MACRO_RESEARCH_TIME_RANGE` | `week` | Filtro de recência da busca (`day`, `week`, `month`, `year`, `none`). |
| `MACRO_RESEARCH_MIN_PAGE_CHARS` | `400` | Texto mínimo para a página contar como legível. |
| `MACRO_RESEARCH_USER_AGENT` | navegador | Agente usado para abrir as páginas. |
| `MACRO_CALENDAR_URL` | feed público | Feed do calendário econômico. |
| `MACRO_CALENDAR_CURRENCIES` | `USD,EUR,GBP,JPY,CNY` | Moedas mantidas no calendário. |
| `MACRO_CORRELATION_SYMBOLS` | `DX-Y.NYB,^TNX,BZ=F` | Instrumentos lidos como contexto de mercado (símbolos lógicos). |
| `MACRO_CORRELATION_PROVIDERS` | `cnbc,yahoo` | Cadeia ordenada de provedores de cotações (`cnbc` e/ou `yahoo`); vazio ou nome inválido gera `ValueError`. |
| `MACRO_CORRELATION_CNBC_URL` | endpoint público da CNBC | URL do endpoint de cotações em lote da CNBC. |
| `MACRO_CORRELATION_URL` | endpoint público do Yahoo | Template com `{symbol}` usado apenas pelo provedor `yahoo`. |

O relatório aceita no máximo seis fontes, três fatores e três eventos; buscas além disso só aumentam a latência, então o orçamento padrão é maior que o necessário e existe para permitir que o modelo percorra o catálogo de temas e faça várias consultas focadas.

### O que a pesquisa faz além de uma requisição comum

- **User-Agent de navegador.** As páginas são abertas com um agente de navegador: vários veículos brasileiros só devolvem texto legível quando a requisição não se anuncia como backend.
- **Página ilegível é uma página que não confirma nada.** Uma página que responde com menos de `MACRO_RESEARCH_MIN_PAGE_CHARS` caracteres é marcada como `unreadable` — normalmente é renderizada por JavaScript, como a página de comunicados do Banco Central. O modelo vê esse status e busca outra fonte.
- **Busca larga e ordenada.** A ordem crua do motor mistura artigo citável com página de cotação e com domínio fora da lista. A busca guarda uma janela maior e a ordena: citáveis primeiro, depois páginas de cotação e, por último, páginas educacionais e de glossário (títulos e URLs com "o que é", glossário, curso, simulador), que explicam o instrumento mas não trazem fato atual.
- **Fetch bloqueado não gasta orçamento.** Só a página efetivamente lida consome o orçamento de download; um fetch recusado ou ilegível não impede as próximas tentativas.
- **Busca sem resultado não conta como pesquisa.** Só uma consulta que devolveu resultado marca a execução como executada. Uma execução cujas buscas falharam vira `research_unavailable`, nunca um relatório vazio.

### Fontes de rede social

O relatório não usa redes sociais como fonte. Perfis públicos do X são renderizados por JavaScript e recusam a leitura anônima, então nenhuma publicação de rede social é verificável pelo leitor comum de páginas — e um fato citado sem leitura não é evidência. A pesquisa se apoia em `web_search` e `web_fetch` sobre a lista de fontes permitidas, e o validador do relatório rejeita qualquer fonte de domínio `x.com`/`twitter.com`: uma URL social faz o relatório inteiro ser descartado. Se uma alegação circular em rede social, o fato só entra quando uma página da lista permitida o confirmar.

### Calendário econômico e contexto de mercado

O relatório inclui dois blocos de apoio no contexto da execução:

- `economic_calendar`: os eventos do calendário com horário de Brasília, nível de impacto, projeção e leitura anterior. O feed público não traz eventos do Brasil nem o valor atual: um dado do Copom ou do IPCA vem da fonte oficial aberta com `web_fetch`, e um evento só recebe `state: released` quando o valor atual foi confirmado.
- `market_correlations`: as cotações do índice do dólar, do treasury americano de dez anos e do petróleo. Cada item traz `symbol` (o símbolo lógico configurado: `DX-Y.NYB`, `^TNX`, `BZ=F`), `name` (`dxy`, `us10y`, `brent`), `price`, `currency` e `observed_at` (horário real da cotação em UTC — no Brent, que pode ser negociado com atraso, `observed_at` reflete esse atraso). O juro do `^TNX` vem em pontos percentuais (`5.02` significa 5,02%). São **leituras de mercado, não fatos datados**: nunca entram na lista de fontes do relatório e nunca viram fator sozinhas.

As cotações de `market_correlations` são lidas pela cadeia `MACRO_CORRELATION_PROVIDERS` (padrão `cnbc,yahoo`), buscando em cada provedor apenas os instrumentos ainda não obtidos:

- **CNBC (padrão)**: uma única chamada em lote ao endpoint público de cotações (`MACRO_CORRELATION_CNBC_URL`). O backend traduz internamente `DX-Y.NYB` → `.DXY`, `^TNX` → `US10Y` e `BZ=F` → `@BZ.1`, remove `%` do juro (`"5.02%"` vira `5.02`), usa `USD` quando `currencyCode` vem nulo e converte `last_time` (com fuso, como `-0500`) para UTC. Itens com `code` diferente de `0` ou preço inválido/não positivo não contam como leitura.
- **Yahoo Finance (fallback ou escolha explícita)**: uma chamada por símbolo usando o template `MACRO_CORRELATION_URL` (marcador `{symbol}`), espaçadas em 1,5 s. O Yahoo pode responder HTTP 429 por faixa de IP independentemente do espaçamento; nesse caso o fallback não resolve e as leituras ausentes são omitidas.

O calendário fica em cache por dez minutos e as cotações por dois minutos **por configuração efetiva** (provedores, símbolos e URLs): rodar o comando duas vezes seguidas com a mesma configuração não gasta a cota dos endpoints. Se um provedor falha, o backend tenta o próximo da cadeia; os instrumentos que nenhum provedor conseguir entregar são omitidos com aviso no log e a execução continua — se nenhum vier, `market_correlations` chega como lista vazia, sem derrubar o relatório.

Esses dois blocos entram no contexto da **pesquisa macro**, antes das buscas. O DECISION não recebe `market_correlations` separadamente: recebe o relatório persistido resultante. Se o agente macro mencionar uma cotação em `rationale` ou `channel`, ela chega ao DECISION como contexto textual do relatório, nunca como fonte verificada nem como fator de direção isolado.

### Rotina pré-mercado

A rotina humana das 08h00 às 08h50 — ler as manchetes do dia, conferir o calendário e o fechamento dos mercados asiáticos e europeus — continua válida e complementa a execução automática. A rotina humana serve para o contexto que o backend ainda não tem (a pauta do dia em português).

O comando exige `AGENT_NEWS_ANALYSIS_ENABLED=TRUE` no `.env`; sem a variável ele sai com falha e orienta a habilitá-la. Com a variável ativa, o comando executa a pesquisa web, valida o relatório de forma fechada e grava o resultado em `macro_executions` (append-only) com instrumento, estado, resumo, relatório estruturado, evidência da pesquisa, horário de coleta, validade, modelo e versão do prompt. A saída informa instrumento, estado, identificador do registro, validade, idade, versão do prompt, formato do relatório, o número de buscas e downloads e o número de tentativas, sem expor credenciais. Em caso de falha o comando sai com código 1, não grava contexto parcial e não prolonga a validade do resultado anterior.

**Falha honesta:** se nenhuma busca web for executada, o comando falha com `research_unavailable` e não grava relatório. Um relatório vazio nunca aparece como se fosse uma pesquisa concluída, e a evidência da pesquisa fica gravada com o registro para auditoria: cada chamada de ferramenta é registrada com o que foi pedido, o que respondeu e quanto texto a página entregou.

**Uma tentativa por registro:** quando a execução termina com `no_relevant_news` e as páginas abertas não confirmaram nenhum fato, o comando refaz a pesquisa uma vez, com o feedback do que falhou, e o orçamento continua o mesmo da execução. Cada tentativa vira um registro próprio em `macro_executions`, então o histórico mostra a tentativa vazia e a que a substituiu; a rota usa o último registro.

O relatório do WDO usa a versão estruturada `macroeconomic-report-v9`: `status`, `summary`, `assessment` (viés, confiança, horizonte, atenção, racional e invalidadores), `drivers` (fatores macro com canal de transmissão), `events` (calendário econômico) e `sources` (até seis fontes verificadas, com URL, nível de confirmação e a leitura individual de cada página: `direction` — alta, baixa, misto ou sem direção —, `impact` — força do efeito no preço — e `channel` — o canal de transmissão). As regras são fechadas: viés `unclear` exige confiança `low`; confiança `high` exige viés direcional, pelo menos dois fatores de relevância `high` e nenhum fator na direção oposta; fatores de relevância `high` em direções opostas proíbem viés direcional (o conjunto vira `unclear`, conflito de sinais, ou `neutral`, estagnação); `available` exige ao menos um fator e uma fonte; URL fora da lista de fontes permitidas é rejeitada. A direção de uma fonte pode divergir do viés agregado: a divergência entre fontes é parte do que o agente de decisão precisa ver. O WIN mantém a pesquisa legada de notícias até o seu prompt ser reescrito.

O prazo padrão de validade do relatório é de 90 minutos (`MACRO_VALIDITY_MINUTES`, de 1 a 1440) e começa quando a pesquisa termina. Um relatório sem pesquisa executada nunca é reutilizado pela rota, mesmo que esteja gravado. Ele aparece como `valid_until` na saída do comando e é revalidado a cada novo registro, sem revalidar resultados já gravados. O prazo não impede o uso: um relatório vencido continua sendo reutilizado pela rota, marcado com `stale` e com a idade em minutos.

Com `AGENT_NEWS_ANALYSIS_ENABLED=TRUE`, a rota `POST /v1/analyze` reutiliza o último relatório do **mesmo** instrumento: ele aparece como bloco de evidência `macroeconomic_news` em `sources` e como `macro_context` no contexto do DECISION, junto com a interpretação técnica. O subagente técnico continua interpretando apenas o gráfico. O registro da análise guarda o `macro_execution_id` do relatório usado e a versão `macro_context` na auditoria. Sem relatório do instrumento, nenhum bloco macro é emitido e o DECISION decide apenas com as evidências técnicas. A rota nunca pesquisa, nunca coleta RSS e nunca grava um novo relatório.

O comando gera preços e candles sintéticos para testar o fluxo, sem representar cotação real ou recomendação de negociação. Cole a saída no corpo de uma requisição `POST /v1/analyze` de qualquer cliente HTTP (Hoppscotch, Postman, curl).

## Current analysis status

`GET /health` reports service/contract versions and the effective agent flags, including `news_analysis: false`. `POST /v1/analyze` accepts schema 1.5 and an M5 window from 24 hours to 7 days, inclusive; the snapshot generator and EA default to 24 hours. The window end may lag `sent_at` by up to five minutes. The EA sends up to 288 recent closed-bar terminal values for EMA9/20/50, RSI14, ATR14, and Daily VWAP, aligned by candle timestamp; synthetic generator values are null and explicitly marked synthetic. The backend continues calculating SMA5/SMA20/RSI14/ATR14 independently. With fewer than five valid candles the endpoint returns `no_signal` (`insufficient_market_data`). With five to 19 candles the backend calculates available indicators and marks the rest unavailable; from 20 candles it can calculate SMA5/SMA20/RSI14/ATR14. The route runs technical interpretation when enabled, then passes its output to DECISION, without NEWS, RSS or web research. With the macro context enabled it also reuses the last stored macroeconomic report of the same instrument, as the `macroeconomic_news` evidence block and as `macro_context` in the decision context. DECISION can return an actionable trade only after the backend derives the configured plan (stop distance + RR) on the reference quote and validates it against tick, broker stop levels, cost, and positive net return. Partial analysis cannot return an actionable trade. A stale snapshot or quote returns `no_signal` with `stale_market_snapshot`; the clock is checked again after model calls. Other errors use the contract envelope with `schema_version`, `message_type: error`, `request_id`, and an `error` object containing `code`, `message`, and `retryable`.

Each analysis stores the evidence and versions for the agents that ran. Server terminal logs use `request_id` to correlate the request, processing stages, model calls, persistence, and final HTTP response. `ANALYSIS RECEIVED` prints a compact summary of the validated request and latest terminal indicator values, not every candle or indicator row. The EA separately records the complete serialized payload in its existing `request_snapshot` JSONL event before HTTP; this is the local audit source for every sent indicator row. `ANALYSIS INDICATORS` prints the backend-calculated indicators. `ANALYSIS MODELS` shows the effective model IDs, and `MODEL START`/`MODEL RESULT` show each enabled agent's model, prompt version, processing context and normalized output accepted by validation. Stage lines include elapsed milliseconds. `ANALYSIS FINAL` records every `no_signal` at warning level with its reason and every actionable result with BUY/SELL, entry type, reference price, stop, target, risk/reward and estimated monetary values. `ANALYSIS RESPONSE` prints the response body and HTTP status. Structured HTTP errors log their envelope; unexpected backend exceptions include a traceback. FastAPI validation failures log method, route, and error count while keeping FastAPI's standard 422 body. Credentials and invalid raw provider responses are not logged.

The technical prompt is versioned as `technical-interpretation-v3`. It uses the terminal EMA/VWAP series as distinct chart evidence from backend-calculated SMA/RSI/ATR, and asks for a single Portuguese sentence of at most 180 characters in `summary`; the backend validates a non-empty string with a hard 240-character limit. Invalid technical output is retried once with format feedback and then returns `invalid_model_output` if still invalid. Provider calls can take time, so the snapshot may expire during analysis.

The decision prompt is versioned as `market-decision-v10`. It reviews enabled subagent outputs against the snapshot, separate terminal/backend indicator sources, attributed evidence and, when available, the stored macroeconomic report, using the effective entry strictness. The macro report informs bias and confidence, is weighed by its age, and never defines entry, stop or target. At 0, one concrete M5 trigger can suffice. At 50, the agent looks for supporting context. At 100, it requires strong, converging evidence. All levels allow `NO_SIGNAL` and use the same deterministic risk checks. The backend logs the effective value with the request ID when calling DECISION. Human-readable `scenario` text is generated in Brazilian Portuguese; schema keys and fixed enum values remain unchanged.

The `scenario` explanation must be a non-empty string of at most 240 characters and written in Brazilian Portuguese for display in the MetaTrader panel. If the provider returns a malformed decision, the backend responds with `invalid_model_output` and a safe validation reason. Raw model responses are not persisted.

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

The macro refresh command runs the web research with the tools executed by the backend and stores the immutable outcome with its validity window. A run that executed no web search fails instead of storing an empty report, so a completed search with `no_relevant_news` remains distinct from a failed research and from a research that never ran. The online route does not perform web research; it only reuses the stored report when the macro context is enabled.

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
| Dialeto OpenRouter | Campos exclusivos do OpenRouter (`provider.require_parameters`, as ferramentas `openrouter:web_search`/`web_fetch` e `max_tool_calls`) só são enviados quando a base configurada é `openrouter.ai`. |
| Dialeto OpenCode Go | Base em `opencode.ai`: envia o header de sessão, a ferramenta `web_search` hospedada com `tool_choice: required` e os parâmetros opcionais `reasoning_effort`/`max_tokens`. Parâmetros recusados pelo provedor (400/404/422) são removidos e a chamada é repetida uma vez; se a ferramenta de busca for recusada, a pesquisa cai para o caminho RSS. |
| `OPENAI_API_SESSION_HEADER` / `OPENAI_API_SESSION_ID_PREFIX` | Header de afinidade de sessão do Go (`x-opencode-session`, obrigatório lá: HTTP 400 sem ele). Ausente da configuração, só é enviado na base Go; valor explícito vale para qualquer provedor e string vazia desabilita. O valor enviado é o prefixo configurado + 14 caracteres alfanuméricos aleatórios (ex.: `ses_36a36w936asbgh`), novo a cada requisição ao provedor. |
| `OPENAI_API_REASONING_EFFORT` | `reasoning_effort` enviado no corpo. Não definido: `low` na base Go (o reasoning consome a maior parte do orçamento de tokens) e omitido nos demais provedores; valor explícito sobrepõe e string vazia omite. Recusa do provedor remove o parâmetro e repete a chamada. |
| `OPENAI_API_MAX_TOKENS` | Limite opcional de tokens de completion (inteiro > 0). Não definido, o padrão é do provedor; recusa do provedor remove o parâmetro e repete a chamada. |
| Parâmetros opcionais recusados | Um 400/404/422 que nomeie `temperature`, `reasoning_effort` ou `max_tokens` remove apenas esses parâmetros e repete a chamada uma vez, em qualquer dialeto. Recusas de `response_format` ou das ferramentas web seguem o fallback do dialeto Go ou falham como `model_parameters_unsupported`. |

O valor do header de sessão muda a cada requisição ao provedor: o Go espera um identificador estável por conversa para reaproveitar o prompt cache, então esta configuração entrega a cada chamada uma chave de cache distinta e não há reaproveitamento entre chamadas do mesmo agente.

Set `OPENAI_MODEL_TECHNICAL_INTERPRETATION` and `OPENAI_MODEL_DECISION` to Chat Completions models supporting strict JSON-schema output. The macro report uses `OPENAI_MODEL_NEWS_ANALYSIS`, which must be a model that emits tool calls: the backend executes the `web_search` and `web_fetch` tools itself, so the provider needs no hosted search. The run has two phases on the same conversation: a collection phase driven by the tools and a tool-free consolidation turn that writes the report (optionally on `OPENAI_MODEL_MACRO_ANALYST`). A run that executed no web search is recorded as `research_unavailable` instead of storing an empty report.

## Contrato de entrada e saída

O único endpoint de análise é POST /v1/analyze. O contrato completo, incluindo tipos, limites, regras temporais, todos os reason_code, envelopes de erro e exemplos, está em [contracts/backend-v1.md](../contracts/backend-v1.md). Essa especificação deve ser atualizada junto com qualquer mudança do validador ou da resposta.

### Corpo de entrada market_snapshot (versão 1.5)

Todos os campos abaixo são obrigatórios, salvo quando o valor pode ser explicitamente null. Envie um objeto JSON. Timestamps devem ser ISO 8601 com fuso horário; o backend compara os instantes em UTC.

| Campo | Forma e regra |
| --- | --- |
| schema_version | "1.5"; 1.4 e versões anteriores retornam HTTP 400 `unsupported_schema_version`. |
| message_type | "market_snapshot". |
| request_id | UUID válido; retornado para correlação. |
| sent_at | Timestamp de captura. O snapshot/cotação precisa estar dentro de MARKET_SNAPSHOT_MAX_AGE_SECONDS (30 s padrão, máximo 300 s). |
| instrument | Objeto com logical_symbol (WIN ou WDO) e broker_symbol não vazio. |
| symbol_properties | point (`SYMBOL_POINT`), tick_size, tick_value_loss, tick_value_profit: números finitos positivos; stops_level_points: inteiro >= 0 em pontos técnicos do broker, convertido por `point`; digits: inteiro de 0 a 12. Valores de tick são monetários por contrato. |
| timeframe | "M5". |
| window | from e to como timestamps; duração de 24 horas a 7 dias, inclusive; to fica entre sent_at - 5 min e sent_at. |
| server_utc_offset_seconds | Inteiro com o offset do horário do servidor em segundos. |
| history_first_available_at | Timestamp do histórico mais antigo disponível; deve ser <= window.from. |
| current_quote | timestamp, bid, ask, last, volume, volume_real, flags. Timestamp entre sent_at - 5 min e sent_at; bid >= 0, ask >= bid, last >= 0; volume inteiro >= 0; volume_real >= 0 ou null; flags inteiro. |
| tick_flow | from, to, classification_available, buy_volume, sell_volume. Termina exatamente em sent_at e cobre 1–5 minutos. Se classification_available for false, ambos os volumes são null; se true, ambos são números >= 0. |
| candles | Array não vazio de objetos com timestamp, open, high, low, close, tick_volume, real_volume, buy_volume, sell_volume. Timestamp crescente e dentro da janela; OHLC finito e coerente. Volumes são inteiros >= 0 ou null. São necessários >= 5 candles para análise; 5–19 produzem análise parcial sem decisão acionável; >= 20 habilitam SMA5/SMA20/RSI14/ATR14. |
| terminal_indicators | Objeto de origem MetaTrader5, timeframe M5, definições e valores de até 288 candles fechados recentes. Os timestamps precisam corresponder aos candles enviados; valores ausentes são null. Os agentes recebem EMA9/20/50, RSI14, ATR14 e Daily VWAP separadamente dos indicadores calculados pelo backend. |
| unavailable_fields | Array de strings com os campos indisponíveis; nunca substitua dado ausente por zero. |
| preferences | risk_reward = "1:2" ou "1:3"; stop_distance_points e contracts finitos > 0; round_trip_cost_per_contract finito >= 0. `stop_distance_points` usa pontos de mercado (1 ponto = 1,0 unidade de preço) e define a distância da entrada até o stop loss que o EA aplicará; o take profit é derivado dela pelo RR. O backend deriva e valida o plano na cotação de referência, arredondando a distância para baixo ao tick. entry_strictness é opcional, inteiro de 0 a 100, e sobrescreve o valor base do backend. Valores monetários usam a moeda da conta. |

Regras adicionais e a estrutura JSON completa estão no contrato normativo. Campos extras são ignorados pelo validador atual; não dependa disso para compatibilidade futura. O serviço aceita uma camada de string JSON válida para compatibilidade com clientes que serializam o body. Sintaxe JSON malformada pode ser rejeitada pelo FastAPI antes da rota e retornar HTTP 422 no formato FastAPI (detail), não no envelope de erro da aplicação.

### Respostas HTTP 200

Conclusões de análise usam schema_version "1.5", message_type "analysis_response", o request_id recebido, timestamps created_at/expires_at, o objeto instrument, status, decision, reason_code, reason e sources.

| status | decision | reason_code / reason |
| --- | --- | --- |
| actionable | Objeto com direction (BUY/SELL), entry_type (MARKET), reference_price (preço da análise, informativo), risk_reward, scenario, confidence, estimated_loss e net_expected_reward. A resposta não contém stop_loss/take_profit: o EA deriva os níveis da cotação viva no envio. | Ambos null. |
| no_signal | null. | Código snake_case e explicação não vazia. Pode indicar dados insuficientes, snapshot vencido, DECISION desativado, decisão do modelo ou reprovação nas validações de risco. Lista completa em contracts/backend-v1.md. |

estimated_loss inclui perda estimada e custo da operação para a quantidade informada, usando a distância de stop configurada na cotação de referência. net_expected_reward é o retorno estimado depois do custo e precisa ser positivo. sources inclui evidência technical, com interpretação do modelo quando executada. Os blocos têm type, status, source, observed_at, valid_until, summary e dados específicos em data. A resposta acionável expira em até um minuto e nunca depois da validade do snapshot/cotação.

### Respostas de erro

Falhas da aplicação retornam schema_version, message_type "error", request_id (ou null) e error: { code, message, retryable }. HTTP 400 identifica versão incompatível; HTTP 422 identifica objeto inválido; HTTP 503 cobre indisponibilidade de credencial/modelo/provedor/armazenamento. Códigos e condições completas constam no contrato normativo. Erros 422 de sintaxe JSON malformada gerados antes da rota seguem o formato padrão do FastAPI.

Falhas internas não tratadas podem resultar em HTTP 500 no formato padrão do FastAPI.

| HTTP | error.code | Significado |
| --- | --- | --- |
| 400 | unsupported_schema_version | Campo schema_version ausente ou diferente de 1.5. |
| 422 | invalid_request | Objeto JSON com campos/tipos/valores que não cumprem o contrato. JSON sintaticamente inválido pode receber o 422 padrão do FastAPI. |
| 503 | provider_key_missing | Credencial da API do provedor LLM não configurada. |
| 503 | model_not_configured | Modelo necessário para agente ativo não configurado. |
| 503 | credential_storage_unavailable | Armazenamento local da credencial indisponível. |
| 503 | provider_timeout | Timeout do provedor; retryable=true. |
| 503 | provider_unavailable | Provedor inacessível ou falha HTTP; 429/5xx são repetíveis. |
| 503 | model_parameters_unsupported | Modelo não atende à combinação exigida de ferramentas/saída estruturada. |
| 503 | invalid_model_output | Saída do modelo não corresponde ao schema esperado. |
| 503 | storage_unavailable | Persistência local indisponível; retryable=true. |

Para HTTP 200 no_signal, os reason_code implementados são:

| reason_code | Significado |
| --- | --- |
| insufficient_market_data | Menos de 5 candles válidos, ou dados parciais (5–19 candles) impedem decisão acionável. |
| stale_market_snapshot | Snapshot/cotação venceu antes ou durante a análise. |
| decision_agent_disabled | Agente DECISION desligado; subagentes não são executados. |
| model_no_signal | DECISION não propôs operação. |
| invalid_direction | Direção candidata não é BUY ou SELL. |
| symbol_properties_unavailable | Especificações de tick/stops não permitem validar o plano derivado. |
| invalid_prices | Cotação de referência ou preços derivados sem preço positivo válido. |
| off_tick | Entrada, stop ou alvo derivados não respeitam tick_size. |
| stop_level_violation | Stop/alvo derivados violam distância mínima do broker. |
| risk_limit_unconfigured | Distância de stop, RR, custo ou quantidade necessários são inválidos/ausentes. |
| net_return_non_positive | Custos zeram ou negativam o retorno esperado. |

## Environment settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `BACKEND_HOST` | `127.0.0.1` | Bind address. |
| `BACKEND_PORT` | `9000` | Bind port (1–65535). |
| `BACKEND_LOG_LEVEL` | `info` | Uvicorn log level. |
| `DATABASE_URL` | `sqlite:///./data/assisted_trading.db` | Local SQLAlchemy database. |
| `ANALYSIS_RETENTION_DAYS` | `30` | Retention period (1–3650 days). |
| `MACRO_VALIDITY_MINUTES` | `90` | Validity recorded by the separate macro refresh command (1–1440 minutes). |
| `SEARXNG_URL` | `http://localhost:8080` | Local SearXNG instance used as the web search source of the macro report. |
| `MACRO_RESEARCH_MAX_SEARCHES` | `12` | Web searches allowed in one macro research run. |
| `MACRO_RESEARCH_MAX_FETCHES` | `10` | Pages allowed in one macro research run. |
| `MACRO_RESEARCH_MAX_TURNS` | `16` | Model turns allowed in one macro research run (collection plus consolidation). |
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
| `MARKET_SNAPSHOT_MAX_AGE_SECONDS` | `30` | Maximum age of `sent_at` and quote at arrival and completion (1–300 seconds). |
| `AGENT_DECISION_ENABLED` | `true` | Run the principal DECISION agent. |
| `AGENT_DECISION_ENTRY_STRICTNESS` | `50` | Default DECISION entry strictness from 0 to 100 when the request omits the setting. Invalid values prevent startup. |
| `AGENT_NEWS_ANALYSIS_ENABLED` | unset | Enables the persisted macroeconomic context: the manual `refresh-macro` command and the reuse of the stored report by DECISION. Absent means disabled. The live news agent is always inactive online. |
| `AGENT_TECHNICAL_INTERPRETATION_ENABLED` | `true` | Run the technical interpretation subagent. |
| `OPENAI_API_BASE_URL` | `https://openrouter.ai/api/v1` | Base URL of any OpenAI-compatible chat-completions provider. |
| `OPENAI_MODEL_NEWS_ANALYSIS` | unset | Model for the macro report. It must emit tool calls: the backend executes `web_search` and `web_fetch` itself. |
| `OPENAI_MODEL_MACRO_ANALYST` | unset | Optional dedicated model for the macro consolidation turn; unset follows `OPENAI_MODEL_NEWS_ANALYSIS`. |
| `OPENAI_MODEL_TECHNICAL_INTERPRETATION` | unset | Model for the technical interpretation agent. |
| `OPENAI_MODEL_DECISION` | unset | Model for the decision agent. |
| `OPENAI_MODEL` | unset | Fallback for all three agents when the agent-specific model is blank. |
| `OPENAI_API_TIMEOUT_SECONDS` | `60` | Provider timeout (0.5–120 seconds). |
| `OPENAI_API_SESSION_HEADER` | dialect default | Session-affinity header name; unset sends `x-opencode-session` only on an `opencode.ai` base, an explicit value applies to every provider and an empty value disables it. |
| `OPENAI_API_SESSION_ID_PREFIX` | `ses_` | Prefix of the session id sent in the session header; a new random alphanumeric token is generated for every provider request. |
| `OPENAI_API_REASONING_EFFORT` | dialect default | `reasoning_effort` in the request body; unset sends `low` on the Go dialect and omits it elsewhere, an empty value omits it everywhere. |
| `OPENAI_API_MAX_TOKENS` | unset | Optional completion token cap (positive integer); unset keeps the provider default. |
| `OPENAI_API_KEY` | unset | Provider credential; environment/`.env` value takes precedence over a saved vault credential. |

Use the DECISION and technical `AGENT_*_ENABLED` flags as the online switches, and `AGENT_NEWS_ANALYSIS_ENABLED` to enable the persisted macroeconomic context. A boolean value in the legacy `TECHNICAL_INTERPRETATION` variable is still accepted as a switch for compatibility; every other `OPENROUTER_*` variable is ignored, so existing `.env` files must be renamed to the `OPENAI_API_*`/`OPENAI_MODEL_*` names. Model settings should contain only model IDs. The news agent that performs live research remains disabled online; the flag only controls the stored report.

The default database URL is `sqlite:///./data/assisted_trading.db`. Relative SQLite paths resolve from the repository root, independent of the service's working directory. Override it with `DATABASE_URL`, then apply schema updates with `.venv/bin/alembic upgrade head`. For SQLite the parent directory is created automatically. Database migrations are versioned under `backend/migrations/`. `ANALYSIS_RETENTION_DAYS` sets record retention (1–3650 days; default 30).
