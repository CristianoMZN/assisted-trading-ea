# Verificação integrada do backend de trading

Verificação registrada em 2026-11-26 para o contrato 1.1.

## Resultados

- `python -m unittest discover -s tests -q`: 49 testes aprovados.
- `python -m compileall -q backend tests`: compilação sintática Python concluída.
- `alembic upgrade head` sobre SQLite vazio em arquivo temporário: migrations 0001, 0002 e 0003 aplicadas.
- Health e registro de rotas: `/health` retorna status `ok`, versão do serviço `0.1.0` e contrato `1.1`; `/v1/analyze` está registrado.
- Contrato: fixtures válidas, versões incompatíveis, snapshot inválido/expirado, resposta `no_signal` e códigos estáveis cobertos por testes.
- Análise: cenário acionável validado e persistido; dados insuficientes geram `no_signal` persistido sem chamada ao modelo; candidato com retorno líquido não positivo gera `no_signal`.
- Indisponibilidade: chave ausente, timeout, resposta do provedor fora do esquema e falha de armazenamento não geram compra/venda; mensagens e persistência de versões cobertas pelos testes.
- Risco: direção, cotação, tick, distância mínima do broker, distância de stop configurada, RR geométrico exato, perda incluindo custo e retorno líquido positivo cobertos.
- Notícias: casos com item relevante, feed vazio, fonte indisponível e configuração ausente mantêm estados distintos.
- EA: testes estáticos verificam serialização v1.5, `reason_code`, derivação dos níveis de execução da cotação viva, validação final de custos, P&L limitado ao Magic ID, persistência do bloqueio diário e reinício sem reativação automática.

## Verificação do relatório macro persistido (2026-12-17)

Verificação registrada para o contrato 1.5, com o contexto macro persistido habilitado.

- `python -m unittest discover -s tests -q`: 185 testes aprovados.
- `python -m compileall -q backend scripts tests`: compilação sintática Python concluída.
- `alembic upgrade head`: migration `0006_macro_report` aplicada sobre o banco local existente, preservando os registros anteriores.
- Relatório macro: o schema estruturado `macroeconomic-report-v9` foi validado de forma fechada — enumerações estritas, limites de texto, listas com no máximo três fatores, três eventos e seis fontes, URL de fonte permitida, viés incerto exigindo confiança baixa, confiança alta exigindo viés direcional com dois fatores de relevância alta e nenhum fator na direção oposta, fatores de relevância alta em direções opostas proibindo viés direcional e leitura individual por fonte (direção, força de impacto e canal de transmissão).
- Persistência: o relatório, o modelo, a versão do prompt e a validade são gravados em `macro_executions`; a leitura reutiliza o último relatório do mesmo instrumento mesmo após o vencimento, marcando-o como vencido e com a idade em minutos.
- Decisão: com o contexto habilitado, a resposta inclui o bloco de evidência `macroeconomic_news`, o contexto `macro_context` chega ao DECISION e o registro da análise referencia o `macro_execution_id` e a versão `macro_context`; sem relatório do instrumento, nenhum bloco macro é emitido.
- Isolamento: relatório de outro instrumento e registro legado não são reutilizados; relatório corrompido é ignorado; o subagente técnico continua interpretando apenas o gráfico.
- Compatibilidade com o terminal: o bloco macro usa tipo `macroeconomic_news`, status `available`/`no_relevant_news` e timestamps UTC com sufixo `Z`, exatamente as regras aceitas por `ValidateSourceBlocks`; uma verificação em Python reproduziu essas regras sobre a resposta real.
- Comando manual: `make macro-analysis INSTRUMENT=WDO` executa a pesquisa, persiste o relatório e informa instrumento, estado, identificador, validade, idade e versão do prompt; sem `AGENT_NEWS_ANALYSIS_ENABLED` o comando não pesquisa e orienta a habilitá-lo.

## Verificação da pesquisa web do relatório macro (2026-12-18)

Verificação registrada para o contrato 1.5, com a pesquisa web executada pelo backend.

- `python -m unittest discover -s tests -q`: 205 testes aprovados.
- `python -m compileall -q backend scripts tests`: compilação sintática Python concluída.
- `alembic upgrade head`: migration `0007_macro_research_evidence` aplicada sobre o banco local existente, preservando os registros anteriores.
- Diagnóstico do provedor: a busca hospedada do endpoint configurado não executa (a requisição com ferramenta hospedada é recusada com HTTP 400 e, sem ela, o modelo responde da própria memória). A função comum, executada pelo backend, funciona: `claude-haiku-5-5`, `gpt-6-luna`, `qwen3.8-max`, `kimi-k3` e `minimax-m3.1-flash` emitem chamadas de ferramenta no mesmo endpoint e com a mesma chave.
- SearXNG local: serviço definido no `docker-compose.yml` da raiz, iniciado com `make searxng` (`docker compose up -d --wait`); o container ficou saudável pelo healthcheck de `/healthz` e a API JSON respondeu com resultados reais de busca.
- Execução real ponta a ponta: `make macro-analysis INSTRUMENT=WDO` produziu `state=available` com 2 buscas e 5 downloads, gravando um relatório com fato verificado, canal de transmissão e fontes dentro da lista permitida; a evidência da pesquisa ficou persistida com o registro.
- Consumo pela rota: `POST /v1/analyze` reutilizou o relatório real, publicou o bloco `macroeconomic_news` com a avaliação e a evidência da pesquisa, entregou `macro_context` ao DECISION e gravou o `macro_execution_id`.
- Falha honesta: uma execução sem nenhuma busca web falha com `research_unavailable`, não grava relatório utilizável e o registro anterior não é reutilizado como pesquisa atual; a evidência da pesquisa é a garantia disso.
- Fontes: URL fora da lista, página redirecionada para fora da lista, esquema não HTTPS e credenciais na URL são recusados; fontes de rede social (`x.com`/`twitter.com`) são rejeitadas como fonte e um relatório com fonte social é descartado.
- Preflight: `make macro-check` informa se a fonte de busca responde e se o modelo emite chamadas de ferramenta, sem produzir relatório.
- Compose: `tests/test_compose.py` verifica o serviço declarado, a porta, o volume do `settings.yml`, o healthcheck compatível com a imagem, o formato JSON do SearXNG e o uso de `docker compose` no `Makefile`.

## Limites da verificação

Os testes do EA são estáticos sobre o código-fonte. MetaEditor/terminal MetaTrader 5 não está disponível neste ambiente, então a compilação MQL5 e uma execução real de ordens/fechamento diário ainda precisam ser verificadas em uma instalação MT5 compatível. Não foram feitas chamadas a feeds reais nem ao provedor LLM configurado; esses caminhos usam respostas controladas nos testes. A pesquisa macro real foi executada contra o SearXNG local e o provedor configurado, com o container de busca em execução durante a verificação; o comportamento do provedor pode variar conforme o modelo e a conta. Nenhuma alteração de MQL5 foi feita nesta revisão, portanto o EA continua aceitando as fontes da rota.

## Verificação da arquitetura de três agentes e coleta determinística (2026-12-22)

Seções anteriores são registros históricos datados. Esta seção registra a revisão que removeu o agente/formato legado `news` (RSS, `items` e tool calls do LLM) e consolidou três agentes: macroeconômica (`macro_analysis`, manual e persistido, sem `tools` no LLM), análise gráfica (`technical_interpretation`, online, prompt `technical-interpretation-v5`) e decisão/construção de posição (`decision`, online, prompt `market-decision-v11`). Contrato HTTP `schema_version` continua `1.5`.

- Suíte Python: `make test` (`python -m unittest discover -s tests`) executou **242 testes, 0 falhas, 1 skipped** (`OK (skipped=1)`), em ~1 s, sem chamadas de rede externa (incluindo testes novos em `tests/test_macro_research.py` e provas de que variáveis antigas `AGENT_NEWS_ANALYSIS_ENABLED`, `OPENAI_MODEL_NEWS_ANALYSIS` e `OPENAI_MODEL_MACRO_ANALYST` são ignoradas).
- Compilação sintática: `.venv/bin/python -m compileall -q backend scripts tests` concluído sem erro.
- Rotas HTTP: inspeção de `app.routes` confirmou exatamente `[('GET', '/health'), ('POST', '/v1/analyze')]` (sem `/docs`, `/redoc`, `/openapi.json`).
- OpenSpec: `openspec validate macroeconomic-context-cache --strict` e `openspec validate multi-agent-market-analysis --strict` passaram com **exit 0 e zero avisos**.
- Coerência contrato ↔ exemplos: teste automatizado confere que `contracts/examples/health.json` tem exatamente as chaves de `backend.main.health()` (`decision`, `technical_interpretation`, `macro_context` em `agents`) e que `model_interpretation` de `response-valid.json` e `response-no-signal.json` passa em `validate_technical_interpretation` após retirar `model_id`. `contracts/backend-v1.md`, `backend/README.md`, `README.md` e `AGENTS.md` foram atualizados na mesma mudança.
- Persistência e banco local: nenhuma migration Alembic nova foi criada; o teste de upgrade (`0003` → `head`) passou e as colunas históricas `items` e `rss_evidence` continuam presentes e `nullable` no schema, gravadas como `NULL` nos novos registros. Registros antigos sem `report` são ignorados pela leitura e nunca alimentam o DECISION.
- `.env` local: apenas linhas não secretas foram atualizadas (`AGENT_NEWS_ANALYSIS_ENABLED=TRUE` → `AGENT_MACRO_CONTEXT_ENABLED=TRUE`, `OPENAI_MODEL_NEWS_ANALYSIS=claude-haiku-5-5` → `OPENAI_MODEL_MACRO_ANALYSIS=claude-haiku-5-5`, remoção de `OPENAI_MODEL_MACRO_ANALYST`), preservando chaves de API; `.env` permanece fora do Git (`.gitignore`).
- SearXNG e preflight real: `make searxng` manteve o container `assisted-trading-searxng` saudável e `make macro-check` executado contra o provedor real retornou:
  - `search_source=ok` (25 resultados em `http://localhost:8080`);
  - `macro_model=ok` (`claude-haiku-5-5` respondeu JSON válido no schema do relatório macro **sem ferramentas**);
  - `macro research=ready`.
  Esse preflight não grava nada em `macro_executions`.
- Coletor determinístico real (SearXNG + páginas, **sem chamar LLM e sem gravar no banco**): para WDO executou 12 buscas (12 com resultados, `searched=12`), tentou 10 downloads (teto padrão), obteve **3 páginas legíveis** (`readable_fetches=3`), 35 eventos de calendário e 3 cotações de mercado via CNBC (`DX-Y.NYB`, `^TNX`, `BZ=F`). O user prompt resultante mediu **84.762 caracteres**. Entre os 10 downloads houve timeout de 20 s em URLs do FRED, HTTP 401 no MarketWatch, HTTP 403 no IMF e páginas JavaScript `unreadable` (ex.: `bcb.gov.br`) — todos tratados sem abortar a execução, sem entrar em `readable_urls` e sem `text` para o modelo. Para priorizar mais fontes legíveis por execução, o operador pode ajustar `MACRO_RESEARCH_MAX_FETCHES` (por exemplo, 16) e/ou reduzir `MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS` (por exemplo, 10) no `.env`, sem mudar código.
- Limites desta verificação: `make macro-analysis` completo **não foi executado** para não gastar a chamada de síntese real nem gravar um relatório novo na base local além das verificações acima; o caminho ponta a ponta de `refresh_macro` com `OpenAIApiClient` real sobre HTTP mockado (conferindo ausência de `tools`, schema, gravação limpa de `report` e `research`) passou em teste automatizado. O usuário pode rodar `make macro-analysis INSTRUMENT=WDO` para validar o relatório real de ponta a ponta.
- MQL5/MT5: nenhum arquivo `.mq5`/`.mqh` foi alterado e nada foi compilado localmente. A compatibilidade de resposta é preservada porque `sources` continua emitindo `type` `technical` (status `valid`/`insufficient`) e `macroeconomic_news` (status `available`/`no_relevant_news`) com timestamps UTC `Z` — exatamente o que `ValidateSourceBlocks` aceita em `BackendClient.mqh` (regras conferidas por teste). A compilação e validação da boleta no ambiente MT5 Linux continuam dependendo da validação do usuário no MetaEditor, conforme a migração MQL5 em andamento já registrada no projeto.

## Verificação do Feedback de posição (2026-12-22)

Seções anteriores são registros históricos datados. Esta seção registra a inclusão do **Feedback de posição** (revisão cética de posição aberta) no contrato 1.5 (campo opcional `position_feedback` e `status` HTTP 200 `position_feedback` com `HOLD`/`CLOSE`), no backend e na boleta `AssistedTradingEA`, mantendo `schema_version: "1.5"` e exatamente duas rotas HTTP.

- Suíte Python: `make test` (`.venv/bin/python -m unittest discover -s tests`) executou **280 testes, 0 falhas, 1 skipped** (`OK (skipped=1)`), sem chamadas a provedores LLM reais ou à web. Inclui `tests/test_position_feedback.py` (contrato request/response, exemplos JSON, métricas determinísticas MFE/MAE/giveback, modelo com `httpx.MockTransport` e retry único, fluxo HTTP com mocks de agentes, integração ponta a ponta com `OpenAIApiClient` real sobre provedor HTTP mockado, fallback de modelo, travas `no_signal` de insuficiência/parcial/vencimento/off-tick, persistência e gerador CLI) e `tests/test_mql_position_feedback.py` (testes estáticos dos fontes MQL5, incluindo igualdade das chaves JSON entre serializador/parser MQL5 e validadores Python).
- Compilação sintática Python: `.venv/bin/python -m compileall -q backend scripts tests` sem erro.
- Rotas HTTP: `app.routes` confirmou exatamente `[('GET', '/health'), ('POST', '/v1/analyze')]`; `GET /health` continua com exatamente `decision`, `technical_interpretation` e `macro_context` em `agents`.
- OpenSpec: `openspec validate multi-agent-market-analysis --strict` e `openspec validate market-context-analysis --strict` passaram sem avisos (`exit=0`). `assisted-trade-ticket`, `mql5-ea-panel` e `fastapi-analysis-api` passaram `openspec validate` com `exit=0` e exatamente os mesmos avisos pré-existentes (>500 caracteres em requisitos antigos) que já existiam no commit `HEAD` `c1cce94` (2, 2 e 1 avisos, respectivamente), sem nenhum aviso novo.
- Documentação e exemplos sincronizados na mesma mudança: `contracts/backend-v1.md`, `backend/README.md`, `README.md`, `AGENTS.md`, `.env.example`, `contracts/examples/request-position-feedback.json`, `response-position-feedback-hold.json`, `response-position-feedback-close.json`, `MQL5/Experts/AssistedTradingEA/INSTALL.md` (incluindo roteiro pendente de validação em conta demo nos passos 11–15) e as cinco especificações vivas.
- **MQL5/MT5 não compilado nem executado neste ambiente:** nenhum binário local ou Wine foi usado, conforme a regra do projeto. Os fontes `.mq5`/`.mqh` e `INSTALL.md` foram atualizados para o usuário copiar para sua instalação, compilar no MetaEditor do seu MT5 Linux (F7) e validar em conta demo. Nenhuma compilação ou ordem real/testada no terminal é declarada como concluída aqui.
