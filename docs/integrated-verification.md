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
