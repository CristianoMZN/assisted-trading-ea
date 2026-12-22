# Contrato EA ↔ backend Python, versão 1

O EA faz `POST` periódico para `POST /v1/analyze` no backend Python/FastAPI configurado pelo cliente, com intervalo de polling selecionável no EA de 30 a 300 segundos (padrão 60 s). Não faz polling quando já existe posição aberta no símbolo. O backend valida a requisição, calcula indicadores reproduzíveis e executa o agente de análise gráfica (`technical_interpretation`) quando habilitado, antes do agente de decisão (`decision`). Aplica validações determinísticas de risco antes de responder. A rota não coleta RSS, não pesquisa na web e não sintetiza relatório macro: o agente de análise macroeconômica roda apenas no comando manual. Quando o contexto macro persistido está habilitado, a rota reutiliza o último relatório macroeconômico armazenado do mesmo instrumento, sem produzir nova pesquisa, e o entrega ao DECISION. Mensagens usam UTF-8 e timestamps ISO 8601 com fuso horário. Versão incompatível retorna erro HTTP, corpo inválido retorna erro HTTP e snapshot vencido retorna `no_signal` sem decisão acionável.

## Superfície HTTP

A aplicação expõe exatamente duas rotas: `GET /health` e `POST /v1/analyze`. As rotas automáticas de documentação do FastAPI (`/docs`, `/redoc` e `/openapi.json`) estão desativadas. Não adicionar rotas alternativas de análise, administração ou teste; geradores e ferramentas de teste devem usar o mesmo `POST /v1/analyze` que o EA.

### `GET /health`

Não recebe parâmetros nem body. Retorna o estado do serviço, as versões e os flags efetivos dos agentes:

```json
{
  "status": "ok",
  "service_version": "0.1.0",
  "contract_version": "1.5",
  "agents": {
    "decision": true,
    "technical_interpretation": true,
    "macro_context": true
  }
}
```

`agents` contém exatamente os três booleanos `decision`, `technical_interpretation` e `macro_context`. `decision` e `technical_interpretation` refletem `AGENT_DECISION_ENABLED` e `AGENT_TECHNICAL_INTERPRETATION_ENABLED`. `macro_context` reflete `AGENT_MACRO_CONTEXT_ENABLED`: quando está `true`, a rota reutiliza o último relatório macroeconômico persistido do instrumento no DECISION; quando está `false` (ou a variável está ausente), a rota não lê o contexto macro. O exemplo também está em [`contracts/examples/health.json`](examples/health.json).

Um valor não booleano em `AGENT_DECISION_ENABLED`, `AGENT_TECHNICAL_INTERPRETATION_ENABLED` ou `AGENT_MACRO_CONTEXT_ENABLED` causa erro HTTP 500 não estruturado durante a leitura do health check.

Para testar pelo Hoppscotch, gere um snapshot sintético atualizado com `.venv/bin/python -m backend generate-test-request ...` e envie-o para o mesmo `POST /v1/analyze` usado pelo EA. Assim, o teste exercita o contrato e o fluxo de análise configurado na rota real.

## Requisição `market_snapshot`

O corpo HTTP é um objeto JSON UTF-8. O endpoint também decodifica uma camada de string JSON quando um cliente envia o objeto JSON serializado como texto. O validador exige os campos abaixo; propriedades extras atualmente são ignoradas, mas clientes devem enviar apenas o contrato documentado.

**Migração 1.3 → 1.4:** atualize backend e EA como um conjunto. A versão 1.3 é rejeitada com HTTP 400. A versão 1.4 preserva as unidades de risco introduzidas na 1.3 e passa a exigir a série de indicadores M5 capturada pelo terminal.

**Migração 1.4 → 1.5:** o backend deixa de devolver preços de execução. A resposta `actionable` traz apenas a direção; entrada, stop loss e take profit são derivados no EA a partir da cotação viva, de `preferences.stop_distance_points` e de `preferences.risk_reward` no momento do envio. `preferences.max_stop_points` é substituído por `preferences.stop_distance_points`. Clientes 1.4 e anteriores são rejeitados com HTTP 400.

| Campo | Tipo | Obrigatório | Validação e significado |
| --- | --- | --- | --- |
| `schema_version` | string | sim | Exatamente `1.5`. A versão 1.4 e anteriores são rejeitadas com HTTP 400 `unsupported_schema_version`; atualize backend e EA em conjunto. |
| `message_type` | string | sim | Exatamente `market_snapshot`. |
| `request_id` | string UUID | sim | UUID válido. É devolvido na resposta para correlação. |
| `sent_at` | timestamp ISO 8601 | sim | Deve conter fuso horário. Representa o instante da captura; timestamps são normalizados para UTC para comparação. |
| `instrument` | objeto | sim | Identifica o ativo lógico e o símbolo do broker. |
| `symbol_properties` | objeto | sim | Especificações do símbolo do broker no momento da captura. |
| `timeframe` | string | sim | Exatamente `M5`. |
| `window` | objeto | sim | Janela solicitada, com `from` e `to`. Duração de 24 horas a 7 dias, inclusive; `to` deve ser igual ou anterior a `sent_at`, com no máximo 5 minutos de diferença. |
| `server_utc_offset_seconds` | inteiro | sim | Deslocamento do horário do servidor em segundos usado na conversão das barras para UTC. |
| `history_first_available_at` | timestamp ISO 8601 | sim | Primeiro histórico M5 disponível. Deve ser igual ou anterior a `window.from`. |
| `current_quote` | objeto | sim | Último tick conhecido. A cotação deve ter no máximo 5 minutos de diferença para `sent_at`; o limite de idade configurado do snapshot também se aplica no processamento. |
| `tick_flow` | objeto | sim | Volume agregado no intervalo anterior, de 1 a 5 minutos, terminando exatamente em `sent_at`. No EA, o intervalo agregado é igual ao polling configurado limitado a 60–300 segundos (60 s quando o polling for de 30 a 59 s). |
| `candles` | array de objetos | sim | Não vazio, cronológico sem timestamps repetidos, dentro da janela e com OHLC coerente. Cada barra é M5. |
| `terminal_indicators` | objeto | sim | Série de indicadores MetaTrader M5 em candles fechados, com origem, definições e timestamps alinhados aos candles. |
| `unavailable_fields` | array de strings | sim | Campos indisponíveis no snapshot. Para os indicadores do terminal, identifica disponibilidade na linha mais recente; linhas históricas individualmente indisponíveis continuam representadas como `null`. A lista pode ser vazia. Ausência não deve ser codificada como zero. |
| `preferences` | objeto | sim | Parâmetros de análise e limites usados para validar uma eventual decisão. Valores monetários estão na moeda da conta. |

### Campos aninhados da requisição

| Objeto e campo | Tipo e regra |
| --- | --- |
| `instrument.logical_symbol` | string `WIN` ou `WDO`. |
| `instrument.broker_symbol` | string não vazia, por exemplo `WDOZ26`; deve corresponder ao símbolo usado pelo terminal. |
| `symbol_properties.point` | número finito positivo: unidade de ponto técnico `SYMBOL_POINT` do broker/terminal; usado para converter `stops_level_points` em distância de preço. Não define a unidade de `preferences.stop_distance_points`. |
| `symbol_properties.tick_size` | número finito positivo: variação mínima negociável de preço. Preços de entrada, stop e alvo devem respeitá-la. |
| `symbol_properties.tick_value_loss` | número finito positivo: valor monetário de um tick por contrato em caso de perda. |
| `symbol_properties.tick_value_profit` | número finito positivo: valor monetário de um tick por contrato em caso de ganho. |
| `symbol_properties.stops_level_points` | inteiro não negativo: distância mínima do broker para stop/alvo, expressa em pontos técnicos; a distância de preço é `stops_level_points * symbol_properties.point`. |
| `symbol_properties.digits` | inteiro de 0 a 12: casas decimais do preço do símbolo. |
| `window.from`, `window.to` | timestamps ISO 8601 com fuso horário. A janela é inclusiva para a validação dos timestamps dos candles. |
| `current_quote.timestamp` | timestamp ISO 8601; deve ser igual ou anterior a `sent_at`, com diferença máxima de 5 minutos. |
| `current_quote.bid`, `ask`, `last` | números finitos; `bid >= 0`, `ask >= bid` e `last >= 0`. BUY usa `ask` para conferir o preço de referência e SELL usa `bid`. |
| `current_quote.volume` | inteiro não negativo. |
| `current_quote.volume_real` | número não negativo ou `null` quando indisponível. |
| `current_quote.flags` | inteiro com flags de tick fornecidas pelo terminal. |
| `tick_flow.from`, `tick_flow.to` | timestamps ISO 8601. `to` precisa ser exatamente igual a `sent_at`; o intervalo precisa cobrir de 60 a 300 segundos. |
| `tick_flow.classification_available` | booleano. Indica se o broker classificou o fluxo por lado. |
| `tick_flow.buy_volume`, `sell_volume` | Com classificação disponível: números não negativos. Sem classificação: ambos devem ser `null`, nunca zero por convenção. |
| `candles[].timestamp` | timestamp ISO 8601 dentro de `window.from` e `window.to`; deve aumentar estritamente ao longo do array. |
| `candles[].open`, `high`, `low`, `close` | números finitos com `low <= min(open, close) <= max(open, close) <= high`. |
| `candles[].tick_volume`, `real_volume`, `buy_volume`, `sell_volume` | inteiro não negativo ou `null` se não fornecido pelo broker. |
| `terminal_indicators.source` | enum `MetaTrader5` ou `synthetic`. O validador aceita ambos e não usa esse rótulo como controle de segurança; clientes reais informam `MetaTrader5` e o gerador de transporte informa `synthetic`. |
| `terminal_indicators.timeframe` | string exatamente `M5`. |
| `terminal_indicators.definitions` | Objeto com exatamente as seis chaves e strings: `ema_9`: `iMA(MODE_EMA, PRICE_CLOSE, 9)`; `ema_20`: `iMA(MODE_EMA, PRICE_CLOSE, 20)`; `ema_50`: `iMA(MODE_EMA, PRICE_CLOSE, 50)`; `rsi_14`: `iRSI(PRICE_CLOSE, 14)`; `atr_14`: `iATR(14)`; `daily_vwap`: `Daily_VWAP: typical price weighted by tick_volume (minimum 1), reset by broker server day`. |
| `terminal_indicators.values` | array ordenado de 1 a 288 registros M5 fechados, correspondentes a no máximo as 288 barras mais recentes do snapshot. |
| `terminal_indicators.values[].timestamp` | timestamp ISO 8601 igual ao de um candle de `candles`, em ordem estrita. O registro final deve corresponder ao candle mais recente e a barra deve estar fechada até `sent_at`. |
| `terminal_indicators.values[].ema_9`, `ema_20`, `ema_50`, `rsi_14`, `atr_14`, `daily_vwap` | número finito ou `null` quando indisponível. RSI fica entre 0 e 100; EMA, ATR e VWAP não podem ser negativos. |
| `preferences.risk_reward` | enum string `1:2` ou `1:3`. |
| `preferences.stop_distance_points` | número finito maior que zero, em pontos de mercado: 1 ponto equivale a 1,0 unidade de preço. É a distância da entrada até o stop loss que o EA aplicará em cada operação; o take profit é derivado dela por `preferences.risk_reward`. O backend valida o plano derivado contra `tick_size`, `stops_level_points` e os custos, e arredonda a distância efetiva para baixo ao tick (mínimo 1 tick) antes de estimar perda e retorno. |
| `preferences.round_trip_cost_per_contract` | número finito não negativo, na moeda da conta por contrato, ida e volta. |
| `preferences.contracts` | número finito maior que zero. Quantidade para estimativas; não autoriza o backend a enviar ordens. |
| `preferences.entry_strictness` | inteiro opcional de 0 a 100, inclusive. Se omitido, usa `AGENT_DECISION_ENTRY_STRICTNESS` do backend, cujo padrão é 50. Valores presentes inválidos, inclusive `null`, retornam HTTP 422 `invalid_request`. |

O Daily VWAP instalado (`Daily_VWAP`) usa preço típico `(high + low + close) / 3`, ponderado por `tick_volume` (mínimo 1), e reinicia quando muda o dia do servidor do broker. O EA lê seu buffer em M5, sem alterar o arquivo do plugin.

O rigor de entrada orienta o DECISION. Em 0, um gatilho M5 concreto pode bastar. Em 50, o agente busca confirmação no contexto. Em 100, exige evidências fortes e convergentes. Qualquer valor permite `NO_SIGNAL` e todas as propostas passam pelas mesmas validações de risco. O valor efetivo aparece no log do backend quando o DECISION é chamado.

### Idade e quantidade de candles

Além das relações temporais acima, o backend calcula um prazo de validade a partir do menor entre `sent_at` e `current_quote.timestamp`, acrescido de `MARKET_SNAPSHOT_MAX_AGE_SECONDS` (padrão de 30 segundos; configurável de 1 a 300). Se o prazo já tiver vencido quando a análise começa ou terminar, a resposta é `no_signal` com `stale_market_snapshot`.

O contrato estrutural aceita um array não vazio, mas a análise exige pelo menos 5 candles OHLC válidos. Com menos de 5, retorna `insufficient_market_data`. De 5 a 19 candles, os indicadores disponíveis são calculados parcialmente e uma proposta do modelo não pode virar resposta acionável. A partir de 20 candles ficam disponíveis SMA5, SMA20, RSI14 e ATR14. Fins de semana e fechamentos de mercado podem reduzir o número de candles; não invente barras para preencher lacunas.

O arquivo examples/request-valid.json ilustra o formato estrutural, mas contém apenas um candle para manter a fixture curta; se enviado ao endpoint, produz HTTP 200 no_signal com insufficient_market_data. Para uma análise de teste com indicadores completos, gere um snapshot novo pelo comando descrito em backend/README.md.

## Resposta `analysis_response`

- `schema_version`: string exatamente `1.5`; `message_type`: string exatamente `analysis_response`; `request_id`: o UUID recebido.
- `created_at`, `expires_at`: timestamps ISO 8601 UTC. A resposta expira no máximo um minuto após a conclusão e uma decisão acionável também não ultrapassa a validade do snapshot/cotação. O cliente deve ignorar decisões quando `now >= expires_at`.
- `instrument`: objeto ecoado da requisição (`logical_symbol`, `broker_symbol`).
- `status`: `actionable` ou `no_signal` em conclusão HTTP 200. Falhas operacionais usam o envelope `error` e status HTTP não-200.
- `decision`: preenchido quando `status=actionable`, `null` quando `status=no_signal`.
- `reason_code`, `reason`: obrigatórios como texto não vazio quando `status=no_signal`; ambos `null` quando `status=actionable`.
- `sources`: evidências efetivamente usadas ou calculadas. Cada bloco contém `type`, `status`, `source`, `observed_at`, `valid_until`, `summary` e `data`; todos os tipos de evidência produzidos atualmente incluem `data`.

### Campos de `decision` em resposta acionável

| Campo | Tipo | Regra |
| --- | --- | --- |
| `direction` | string | `BUY` ou `SELL`. É a única informação operacional da decisão; o EA deriva todos os preços de execução. |
| `entry_type` | string | Atualmente sempre `MARKET`. |
| `reference_price` | número | Preço de referência da análise: BUY coincide com `current_quote.ask` e SELL com `current_quote.bid`, alinhado ao tick. É informativo (telemetria de deslocamento); **não** é o preço de execução. |
| `risk_reward` | string | `1:2` ou `1:3`; eco de `preferences.risk_reward`. O EA aplica a razão ao derivar o alvo. |
| `scenario` | string | Explicação curta, não vazia, em português brasileiro, até 240 caracteres. Chaves e enumerações fixas permanecem conforme os valores definidos no contrato. |
| `confidence` | string | `low`, `medium` ou `high`. |
| `estimated_loss` | número | Perda bruta estimada mais custo de ida e volta para `preferences.contracts`, na moeda da conta, usando a distância de stop configurada (arredondada ao tick) na cotação de referência. Incluído pelo backend após validação de risco. |
| `net_expected_reward` | número | Retorno bruto estimado menos custo de ida e volta para a quantidade configurada, na moeda da conta; precisa ser positivo. Incluído pelo backend após validação de risco. |

O modelo propõe apenas a direção. O backend deriva o plano de execução a partir de `preferences.stop_distance_points` e `preferences.risk_reward` na cotação de referência do snapshot, e o valida contra tick size, distância mínima do broker (`stops_level_points`), custos e retorno líquido positivo; a distância efetiva é o maior múltiplo do `tick_size` menor ou igual à configurada (mínimo 1 tick). `stops_level_points` continua convertido por `symbol_properties.point`; `tick_size` continua governando alinhamento/arredondamento de preços. Calcula perda estimada incluindo custos, sem aplicar limite financeiro por operação. Nenhuma ordem é enviada pelo endpoint. Os preços exatos da execução (entrada, stop e alvo) são determinados pelo EA no momento do envio, a partir da cotação viva.

### `reason_code` de respostas HTTP 200 `no_signal`

| Código | Quando ocorre |
| --- | --- |
| `insufficient_market_data` | Menos de 5 candles válidos ou análise parcial (5–19 candles) que não pode sustentar a proposta acionável. |
| `stale_market_snapshot` | Snapshot/cotação expirou antes ou durante a análise. |
| `decision_agent_disabled` | Agente DECISION desligado na configuração. |
| `model_no_signal` | Agente DECISION concluiu que não há operação proposta. |
| `invalid_direction` | A direção candidata não é `BUY` ou `SELL`. |
| `symbol_properties_unavailable` | Dados de tick ou distância mínima não permitem validar o plano derivado. |
| `invalid_prices` | Cotação de referência ou preços derivados do plano não são preços positivos válidos. |
| `off_tick` | Entrada, stop ou alvo derivados não respeitam o tick size do símbolo. |
| `stop_level_violation` | Stop ou alvo derivados violam a distância mínima do broker. |
| `risk_limit_unconfigured` | Distância de stop, relação risco-retorno, quantidade ou custo necessário está inválido/ausente para validar a operação. |
| `net_return_non_positive` | Custos eliminam o retorno líquido esperado. |

### Envelope de erro

Erros produzidos pelo endpoint usam este formato JSON. `request_id` é repetido quando uma string estava disponível na requisição; caso contrário, é `null`.

```json
{
  "schema_version": "1.5",
  "message_type": "error",
  "request_id": "123e4567-e89b-42d3-a456-426614174000",
  "error": {
    "code": "invalid_request",
    "message": "Descrição segura do problema.",
    "retryable": false
  }
}
```

| HTTP | `error.code` | Condição e tratamento |
| --- | --- | --- |
| 400 | `unsupported_schema_version` | `schema_version` não é `1.5`; corrigir/atualizar cliente, não repetir sem mudança. A versão 1.4 e anteriores não usam `preferences.stop_distance_points` nem a resposta sem preços de execução. |
| 422 | `invalid_request` | JSON objeto foi decodificado, mas não cumpre o contrato; `message` descreve o campo/regra inválida. Corrigir a requisição. |
| 503 | `provider_key_missing` | Credencial da API do provedor LLM não configurada. |
| 503 | `model_not_configured` | Modelo requerido pelo agente ativo não configurado. |
| 503 | `credential_storage_unavailable` | O armazenamento local da credencial não pôde ser consultado. |
| 503 | `provider_timeout` | Timeout do provedor; `retryable=true`. |
| 503 | `provider_unavailable` | Provedor inacessível ou resposta HTTP de falha; repetibilidade depende do status do provedor (429/5xx são repetíveis). |
| 503 | `model_parameters_unsupported` | Modelo não suporta combinação de ferramentas/saída estruturada solicitada. |
| 503 | `invalid_model_output` | Resposta do modelo ausente ou não conforme ao schema. |
| 503 | `storage_unavailable` | Persistência local indisponível, por exemplo migrações ausentes; `retryable=true`. |

O FastAPI valida a sintaxe JSON antes de chamar a função da rota. JSON malformado no fio ou corpo vazio, portanto, pode gerar HTTP 422 no formato padrão do FastAPI (`detail`), sem o envelope acima. Um JSON válido cujo valor é array, string não decodificável ou outro tipo que não objeto recebe `invalid_request`. O backend também aceita uma camada de string JSON válida para compatibilidade com clientes que serializam variável de corpo. Falhas internas não tratadas podem retornar HTTP 500 no formato padrão do FastAPI; não fazem parte dos envelopes de erro controlados da aplicação.

Dados técnicos insuficientes retornam HTTP 200 `no_signal` com `reason_code: insufficient_market_data`. Se `sent_at` ou a cotação vencer antes ou durante os modelos, a resposta é HTTP 200 `no_signal`, `reason_code: stale_market_snapshot`, sem preços acionáveis. O limite inicial de idade de `sent_at` e `current_quote.timestamp` é 30 segundos, configurável em `MARKET_SNAPSHOT_MAX_AGE_SECONDS`. A validade da resposta acionável é limitada a um minuto após a conclusão e pela validade do snapshot/cotação; a validade de contexto macro não altera esse prazo. Se o agente principal DECISION estiver desativado, a rota retorna `no_signal` com `reason_code: decision_agent_disabled`.

O backend persiste as evidências e versões dos agentes executados junto ao resultado. Registra durações de indicadores, subagentes, decisão e persistência em milissegundos no log local, sem credenciais ou respostas brutas do provedor. `GET /health` informa os flags ativos.

O EA verifica envelope, validade, símbolo, direção e alinhamento ao tick do preço de referência. Relação 1:2 significa distância entrada-stop : entrada-alvo = 1:2; 1:3 significa 1:3. O EA não recalcula a decisão: usa a direção recebida e deriva entrada, stop e alvo da cotação viva, de `stop_distance_points` e do RR configurados. Correlação da resposta é feita por `request_id`.

O backend interpreta essa relação como razão geométrica entre distâncias de preço e a aplica ao derivar o plano avaliado. Custos são aplicados separadamente ao cálculo em moeda da conta: compõem a perda estimada e o retorno líquido esperado precisa permanecer positivo após custos. O backend não recebe nem aplica limites financeiros por operação ou por dia. Campos extras são ignorados, não reinterpretados.

## Resposta de erro `error`

Em falha HTTP ou de aplicação, o servidor pode devolver `schema_version`, `message_type: error`, `request_id`, `error.code`, `error.message` e `error.retryable`. O EA mostra o código/estado e não transforma erro em sinal neutro nem reaproveita análise vencida. Clientes e servidores devem rejeitar versões de esquema incompatíveis.

## Execução

O contrato não envia ordem ao backend. `preferences.contracts` é informativo para estimativa e auditoria; depois de receber decisão válida, o EA usa a quantidade configurada no painel. A automação inicia desligada e deve ser ligada manualmente no painel; enquanto ativa, uma decisão válida gera ordem a mercado sem confirmação por operação, desde que limites de risco, símbolo e demais validações estejam configurados e válidos. O polling pausa enquanto houver posição no símbolo e retoma após encerramento.

A entrada é sempre a mercado com a cotação disponível no instante do envio. No momento de enviar, o EA lê a cotação viva, define a entrada como o ask (compra) ou bid (venda), posiciona o stop loss a `stop_distance_points` (arredondado para baixo ao tick, mínimo 1 tick) e o take profit a `risk_reward` vezes essa distância. Todos os níveis são revalidados contra tick size, distância mínima do broker (medida do lado de fechamento: bid na compra, ask na venda), custos e retorno líquido, e enviados com SL/TP anexados. A resposta expira em até um minuto e nunca depois do snapshot/cotação; o deslocamento entre o preço da análise e o de execução é registrado na auditoria do EA.

### Tipos e dados de sources

Todo bloco tem type, status, source, observed_at, valid_until e summary; também pode conter data.

| type | Quando aparece | Dados e status |
| --- | --- | --- |
| technical | Sempre, com os indicadores calculados do snapshot. | data contém o status do cálculo (ready, partial ou insufficient), versão, valores, campos ausentes e interpretação determinística. Com o agente de análise gráfica ativo, também contém model_interpretation (trend: `bullish`/`bearish`/`sideways`/`unclear`; momentum: `positive`/`negative`/`mixed`/`unclear`; saturation: `none`/`overbought`/`oversold`/`exhaustion_up`/`exhaustion_down`; structure: `top_formation`/`bottom_formation`/`breakout`/`breakdown`/`pullback`/`range`/`unclear`; support e resistance: preço numérico positivo ou `null`, com support ≤ resistance quando ambos numéricos; entry_timing: `favorable`/`wait_pullback`/`extended`/`avoid`; summary: texto de 1 a 240 caracteres; rationale: texto de 1 a 300 caracteres; e model_id). O status do bloco é valid ou insufficient. |
| macroeconomic_news | Quando o contexto macro está habilitado e existe relatório armazenado do mesmo instrumento (WDO ou WIN), produzido pelo agente de análise macroeconômica a partir de coleta executada pelo backend. O valor `macroeconomic_news` de `type` é mantido por compatibilidade com o EA, que valida esse identificador. | data contém report_id, instrument, report_version, state, as_of, completed_at, report_valid_until, age_minutes, stale, model_id, prompt_version, research (`searches` buscas solicitadas, `searched` buscas que devolveram resultados, `fetches` downloads de página tentados, `readable_fetches` páginas legíveis, `turns` chamadas LLM de síntese — 1 ou 2 —, `max_searches`, `max_fetches`, `executed`, `calls` registros de busca/download com `operation` `search` ou `fetch`, `source` (`searxng`), `search_endpoint`, `model_id` e `prompt_version`), assessment (bias, confidence, horizon, attention, rationale, invalidators), drivers, events e sources (até seis fontes, cada uma com URL, confirmação, relevância e a leitura individual: direction, impact e channel). O status do bloco é available ou no_relevant_news. |

DECISION e o agente de análise gráfica só rodam quando AGENT_DECISION_ENABLED está ativo; a análise gráfica também requer `AGENT_TECHNICAL_INTERPRETATION_ENABLED`. Se DECISION estiver desativado, a análise responde `decision_agent_disabled` sem chamar a análise gráfica. A rota nunca executa coleta no SearXNG nem síntese do agente macro.

### Contexto macroeconômico persistido

O comando manual `refresh-macro` (atalho `make macro-analysis INSTRUMENT=WDO` ou `INSTRUMENT=WIN`) coleta dados, executa o agente de análise macroeconômica, valida o relatório e o grava no banco local. A requisição HTTP nunca pesquisa: quando `AGENT_MACRO_CONTEXT_ENABLED` está `true`, o backend reutiliza o último relatório armazenado reutilizável do **mesmo** instrumento e o entrega ao DECISION como bloco de evidência `macroeconomic_news` e como `macro_context` no contexto do DECISION. O relatório gerado para outro instrumento nunca é usado.

A coleta é inteiramente executada pelo backend, sem ferramentas de LLM: ele monta as consultas a partir de um catálogo próprio de WDO ou de WIN e de até três consultas derivadas de eventos de impacto `high` do calendário econômico, consulta um SearXNG local (cada busca usa `language` `pt-BR` ou `en` e `time_range` `day` ou `week`), deduplica as URLs citáveis e abre páginas da lista de fontes permitidas até o teto de tentativas de download. Os tetos por execução vêm de `MACRO_RESEARCH_MAX_SEARCHES` (padrão 12) e `MACRO_RESEARCH_MAX_FETCHES` (padrão 10, contando **tentativas** de download, inclusive as bloqueadas ou ilegíveis). No pacote entregue ao modelo, cada consulta traz até 10 resultados (snippets de até 500 caracteres) e cada página lida tem texto de até 12.000 caracteres; páginas não legíveis recebem `status` de falha e texto vazio.

O agente de análise macroeconômica faz **uma única chamada LLM sem `tools`**, usando o modelo `OPENAI_MODEL_MACRO_ANALYSIS` (ou `OPENAI_MODEL` como fallback), com o prompt `macroeconomic-analysis-wdo-v1` (WDO) ou `macroeconomic-analysis-win-v1` (WIN), e produz o relatório estruturado diretamente a partir dos dados coletados anexados. Não há fase separada de consolidação nem segundo modelo de consolidação. Se a resposta falhar na validação fechada do relatório, o backend faz **no máximo uma** segunda chamada de correção de formato com o diagnóstico do erro (máximo de 2 chamadas LLM por execução). `make macro-check` verifica o SearXNG e faz uma chamada pequena de teste para confirmar que o modelo macro responde JSON válido no schema do relatório.

Uma execução falha com `research_unavailable` e não grava relatório quando nenhuma busca devolveu resultados no SearXNG (`searched` zero) ou quando nenhuma página permitida retornou texto legível. Nesses casos e em erros de provedor/modelo, grava um registro de falha com o estado da coleta em `research` para auditoria. Uma execução válida grava exatamente um registro por comando; `no_relevant_news` com listas vazias é um desfecho válido quando páginas lidas não confirmaram fato material e não dispara reexecução automática.

O bloco `macroeconomic_news` tem `valid_until` igual ao prazo do mercado e `observed_at` igual ao horário de conclusão do relatório; a validade própria do relatório aparece em `data.report_valid_until`, com `data.age_minutes` e `data.stale`. Um relatório vencido continua sendo reutilizado, marcado como `stale`, e o DECISION o pesa pela idade: ele informa viés e confiança, nunca define entrada, stop ou alvo, e não substitui as validações determinísticas de risco. Sem relatório reutilizável do instrumento, nenhum bloco macro é emitido e o DECISION decide apenas com as evidências técnicas.

O relatório é estruturado (versão `macroeconomic-report-v9`, mesmo schema para WDO e WIN): `status`, `summary`, `assessment` (viés, confiança, horizonte, atenção, racional e invalidadores), `drivers` (fatores macro e seus canais de transmissão), `events` (calendário econômico) e `sources` (até seis fontes verificadas). Cada fonte carrega, além da URL e do nível de confirmação, sua leitura individual: `direction` (`supports_upside`, `supports_downside`, `mixed` ou `unclear` — efeito no preço do instrumento, WDO ou WIN), `impact` (`low`, `medium` ou `high` — força do efeito no preço) e `channel` (canal de transmissão da página para o instrumento). A direção de uma fonte pode divergir do viés agregado. As regras de consistência são validadas de forma fechada: viés `unclear` exige confiança `low`; confiança `high` exige viés direcional, pelo menos dois fatores de relevância `high` e nenhum fator na direção oposta; fatores de relevância `high` em direções opostas proíbem viés direcional (o conjunto é `unclear`, conflito de sinais, ou `neutral`, estagnação declarada); `available` exige ao menos um fator e uma fonte; `no_relevant_news` exige `bias: unclear`, `confidence: low` e as três listas (`drivers`, `events`, `sources`) vazias. Na gravação, cada URL citada em `sources` deve ser a URL exata de uma página aberta com `status: "ok"` naquela coleta. Ambos WDO e WIN usam esse relatório estruturado. Registros antigos de banco sem `report` (formato legado `items`) não são reutilizados e nunca são gravados novamente.

As fontes citáveis são fontes oficiais e imprensa financeira estabelecida da lista permitida (`MACRO_CITABLE_DOMAINS`). Uma página que responde sem texto legível — normalmente renderizada por JavaScript — é marcada como `unreadable` e não confirma fato nenhum nem pode ser citada.

Redes sociais não são fonte do relatório: o backend não lê publicações de rede social, e uma fonte fora da lista permitida ou de domínio `x.com`/`twitter.com` é rejeitada na gravação, descartando o relatório inteiro. O valor `unverified_rumor` continua existindo no enum para alegações de veículo permitido, e um fato que circule em rede social só entra no relatório quando uma página da lista permitida o confirmar e for lida.

O calendário econômico do relatório traz o horário de Brasília, o nível de impacto, a projeção e a leitura anterior de cada evento; o feed não traz eventos do Brasil nem o valor atual, e um evento só recebe `state: released` quando o valor atual foi confirmado em uma página aberta. As cotações de índice do dólar, treasury de dez anos e petróleo (lidas preferencialmente da CNBC, com fallback ao Yahoo conforme `MACRO_CORRELATION_PROVIDERS`) são contexto de mercado: nunca entram na lista de fontes do relatório nem viram fator sozinhas.

## Fixtures e validação

Exemplos ficam em `contracts/examples/`. Rode `python3 -m unittest discover -s tests` para validar envelope, ausência de campos, expiração, versão e coerência básica da boleta sem dependências externas.
