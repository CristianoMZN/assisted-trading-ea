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
- Relatório macro: o schema estruturado `macroeconomic-report-v8` foi validado de forma fechada — enumerações estritas, limites de texto, listas com no máximo três fatores, três eventos e quatro fontes, URL de fonte permitida, viés incerto exigindo confiança baixa, confiança alta exigindo viés direcional com dois fatores de relevância alta e nenhum fator na direção oposta.
- Persistência: o relatório, o modelo, a versão do prompt e a validade são gravados em `macro_executions`; a leitura reutiliza o último relatório do mesmo instrumento mesmo após o vencimento, marcando-o como vencido e com a idade em minutos.
- Decisão: com o contexto habilitado, a resposta inclui o bloco de evidência `macroeconomic_news`, o contexto `macro_context` chega ao DECISION e o registro da análise referencia o `macro_execution_id` e a versão `macro_context`; sem relatório do instrumento, nenhum bloco macro é emitido.
- Isolamento: relatório de outro instrumento e registro legado não são reutilizados; relatório corrompido é ignorado; o subagente técnico continua interpretando apenas o gráfico.
- Compatibilidade com o terminal: o bloco macro usa tipo `macroeconomic_news`, status `available`/`no_relevant_news` e timestamps UTC com sufixo `Z`, exatamente as regras aceitas por `ValidateSourceBlocks`; uma verificação em Python reproduziu essas regras sobre a resposta real.
- Comando manual: `make macro-analysis INSTRUMENT=WDO` executa a pesquisa, persiste o relatório e informa instrumento, estado, identificador, validade, idade e versão do prompt; sem `AGENT_NEWS_ANALYSIS_ENABLED` o comando não pesquisa e orienta a habilitá-lo.

## Limites da verificação

Os testes do EA são estáticos sobre o código-fonte. MetaEditor/terminal MetaTrader 5 não está disponível neste ambiente, então a compilação MQL5 e uma execução real de ordens/fechamento diário ainda precisam ser verificadas em uma instalação MT5 compatível. Não foram feitas chamadas a feeds reais nem ao provedor LLM configurado; esses caminhos usam respostas controladas nos testes. A pesquisa macro real, com as ferramentas de busca do provedor, também não foi executada neste ambiente: o formato do relatório e a gravação foram verificados com respostas controladas. Nenhuma alteração de MQL5 foi feita nesta revisão, portanto o EA continua aceitando as fontes da rota.
