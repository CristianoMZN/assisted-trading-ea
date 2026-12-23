# Contrato EA ↔ backend Python, versão 1

O EA faz `POST` periódico para `POST /v1/analyze` no backend Python/FastAPI configurado pelo cliente, com intervalo de polling selecionável no EA de 30 a 300 segundos (padrão 60 s). Por padrão (**Feedback de posição** desligado), o EA não faz polling quando existe posição ou ordem ativa no símbolo. Quando o operador liga o **Feedback de posição** na aba **Configurações** (input inicial `InpPositionFeedbackEnabled`, padrão `false`), há exatamente uma posição aberta no símbolo configurado e nenhuma ordem ativa nesse símbolo, o EA pode continuar consultando o mesmo `POST /v1/analyze` enviando o objeto opcional `position_feedback` junto ao histórico de candles, cotação, fluxo de ticks e indicadores. Sem `position_feedback` na requisição, a rota segue o fluxo de entrada normal: valida a requisição, calcula indicadores reproduzíveis, executa o agente de análise gráfica (`technical_interpretation`) quando habilitado e o agente de decisão (`decision`), e aplica validações determinísticas de risco antes de responder. Com `position_feedback` na requisição, a rota entra em **modo de revisão de posição**: executa a análise gráfica (quando habilitada) e em seguida a revisão cética de posição (prompt `position-feedback-v1`), devolvendo `status: "position_feedback"` com `action` `HOLD` (manter) ou `CLOSE` (sair), ou `no_signal` em falhas de dados/atualidade/configuração — nunca uma direção de entrada `BUY`/`SELL`. A rota não coleta RSS, não pesquisa na web e não sintetiza relatório macro: o agente de análise macroeconômica roda apenas no comando manual. Quando o contexto macro persistido está habilitado, a rota reutiliza o último relatório macroeconômico armazenado do mesmo instrumento, sem produzir nova pesquisa, e o entrega ao DECISION. Mensagens usam UTF-8 e timestamps ISO 8601 com fuso horário. Versão incompatível retorna erro HTTP, corpo inválido retorna erro HTTP e snapshot vencido retorna `no_signal` sem decisão acionável.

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

Para testar pelo Hoppscotch, gere um snapshot sintético atualizado com `.venv/bin/python -m backend generate-test-request ...` e envie-o para o mesmo `POST /v1/analyze` usado pelo EA. Para simular revisão de posição aberta pelo Hoppscotch (o backend não conhece a conta do MT5, então o corpo sintético leva os dados informados na linha de comando), acrescente `--with-position-feedback` (e opcionalmente `--position-direction BUY|SELL`, `--position-entry-price`, `--position-opened-minutes-ago`, `--position-sl`, `--position-tp`, `--position-daily-realized`). Assim, o teste exercita o contrato e o fluxo de análise configurado na rota real.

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
| `preferences` | objeto | sim | Parâmetros de análise e limites usados para validar uma eventual decisão de entrada. Valores monetários estão na moeda da conta. |
| `position_feedback` | objeto | não | Presente apenas em revisão de posição aberta. Se a chave existir no JSON, precisa ser um objeto — `position_feedback: null` ou outro tipo retorna HTTP 422 `invalid_request`. Quando ausente, o fluxo é o de entrada normal. |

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
| `preferences.entry_strictness` | inteiro opcional de 0 a 100, inclusive. Se omitido, usa `AGENT_DECISION_ENTRY_STRICTNESS` do backend, cujo padrão é 50. Valores presentes inválidos, inclusive `null`, retornam HTTP 422 `invalid_request`. Ignorado no modo feedback (revisão de posição não usa `entry_strictness`). |
| `position_feedback.position_id` | string de 1 a 20 caracteres formada somente por dígitos ASCII `0`–`9` e representando inteiro > 0. No EA é o `POSITION_IDENTIFIER` da posição, enviado como string para não perder precisão de 64 bits. |
| `position_feedback.direction` | string `"BUY"` ou `"SELL"`: sentido da posição aberta (`POSITION_TYPE` BUY/SELL). Não é direção de nova entrada. |
| `position_feedback.volume` | número finito > 0 (bool não é aceito): volume atual da posição (`POSITION_VOLUME`). |
| `position_feedback.entry_price` | número finito > 0 (bool não é aceito): preço médio de abertura da posição (`POSITION_PRICE_OPEN`). |
| `position_feedback.stop_loss` | número finito > 0 ou `null`: stop loss atual da posição (`POSITION_SL`; 0 vira `null` no EA). Não é stop de uma entrada nova. |
| `position_feedback.take_profit` | número finito > 0 ou `null`: take profit atual da posição (`POSITION_TP`; 0 vira `null` no EA). |
| `position_feedback.opened_at` | timestamp ISO 8601 com fuso horário, convertido para UTC e com instante **menor ou igual a `sent_at`** (`POSITION_TIME` convertido para UTC no EA). Pode ser anterior a `window.from`. |
| `position_feedback.unrealized_profit` | número finito (bool não é aceito): resultado flutuante monetário da posição na moeda da conta (`POSITION_PROFIT`). Pode ser negativo, zero ou positivo. |
| `position_feedback.daily_realized_points` | número finito (bool não é aceito): resultado realizado fechado do dia em pontos-contrato apurado localmente pela boleta. Pode ser negativo, zero ou positivo. É apenas contexto; o **valor do limite diário não é enviado** e permanece local à boleta. |

O Daily VWAP instalado (`Daily_VWAP`) usa preço típico `(high + low + close) / 3`, ponderado por `tick_volume` (mínimo 1), e reinicia quando muda o dia do servidor do broker. O EA lê seu buffer em M5, sem alterar o arquivo do plugin.

O rigor de entrada orienta o DECISION. Em 0, um gatilho M5 concreto pode bastar. Em 50, o agente busca confirmação no contexto. Em 100, exige evidências fortes e convergentes. Qualquer valor permite `NO_SIGNAL` e todas as propostas passam pelas mesmas validações de risco. O valor efetivo aparece no log do backend quando o DECISION é chamado.

### Idade e quantidade de candles

Além das relações temporais acima, o backend calcula um prazo de validade a partir do menor entre `sent_at` e `current_quote.timestamp`, acrescido de `MARKET_SNAPSHOT_MAX_AGE_SECONDS` (padrão de 30 segundos; configurável de 1 a 300). Se o prazo já tiver vencido quando a análise começa ou terminar, a resposta é `no_signal` com `stale_market_snapshot`.

O contrato estrutural aceita um array não vazio, mas a análise exige pelo menos 5 candles OHLC válidos. Com menos de 5, retorna `insufficient_market_data`. De 5 a 19 candles, os indicadores disponíveis são calculados parcialmente e uma proposta do modelo não pode virar resposta acionável. Em requisições com `position_feedback`, tanto dados insuficientes (`< 5` candles, sem chamar modelos) quanto análise parcial (`5–19` candles, mesmo que os modelos tenham respondido `CLOSE`) retornam HTTP 200 `no_signal` com `reason_code: insufficient_market_data` — análise incompleta nunca gera recomendação de saída. Antes de chamar os modelos em modo feedback, o backend também confere se a cotação de referência de saída (`current_quote.bid` para posição `BUY` ou `current_quote.ask` para posição `SELL`) é positiva e respeita `tick_size`: falha retorna `no_signal` `invalid_prices` ou `off_tick` sem chamar modelos. A partir de 20 candles ficam disponíveis SMA5, SMA20, RSI14 e ATR14. Fins de semana e fechamentos de mercado podem reduzir o número de candles; não invente barras para preencher lacunas.

O arquivo examples/request-valid.json ilustra o formato estrutural, mas contém apenas um candle para manter a fixture curta; se enviado ao endpoint, produz HTTP 200 no_signal com insufficient_market_data. Para uma análise de teste com indicadores completos, gere um snapshot novo pelo comando descrito em backend/README.md.

## Resposta `analysis_response`

- `schema_version`: string exatamente `1.5`; `message_type`: string exatamente `analysis_response`; `request_id`: o UUID recebido.
- `created_at`, `expires_at`: timestamps ISO 8601 UTC. A resposta expira no máximo um minuto após a conclusão e, tanto uma decisão acionável de entrada quanto uma resposta `position_feedback`, não ultrapassa a validade do snapshot/cotação. O cliente deve ignorar decisões quando `now >= expires_at`.
- `instrument`: objeto ecoado da requisição (`logical_symbol`, `broker_symbol`).
- `status`: `actionable` ou `no_signal` em conclusão HTTP 200 de uma requisição **sem** `position_feedback`. Em requisição **com** `position_feedback`, os valores possíveis em HTTP 200 são `position_feedback` (revisão concluída pelo modelo) ou `no_signal` (falha de dados, atualidade, cotação de referência ou agente desativado); `actionable` nunca é emitido em modo feedback e o EA o rejeita. Falhas operacionais de provedor/armazenamento usam o envelope `error` e status HTTP não-200.
- `decision`: preenchido quando `status=actionable`, `null` quando `status=no_signal` ou `status=position_feedback`.
- `reason_code`, `reason`: obrigatórios como texto não vazio quando `status=no_signal`; ambos `null` quando `status=actionable` ou `status=position_feedback`.
- `position_feedback`: objeto presente **somente** quando `status=position_feedback`; não é emitido em respostas `actionable` nem `no_signal` (o validador também rejeita essa chave preenchida nesses status). O modelo de revisão responde localmente validado apenas `action`, `confidence` e `scenario`; `position_id`, `direction` e `reference_price` são preenchidos deterministicamente pelo backend a partir da requisição. Exemplos: [`examples/request-position-feedback.json`](examples/request-position-feedback.json), [`examples/response-position-feedback-hold.json`](examples/response-position-feedback-hold.json) e [`examples/response-position-feedback-close.json`](examples/response-position-feedback-close.json).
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

### Campos de `position_feedback` em resposta `status: "position_feedback"`

Quando a requisição traz `position_feedback` e os gates de dados/atualidade/configuração passam, o agente de análise gráfica (se habilitado) roda primeiro com `technical-interpretation-v6` e depois o agente revisor de posição responde com o prompt `position-feedback-v1` no modelo `OPENAI_MODEL_POSITION_FEEDBACK` (ou `OPENAI_MODEL_DECISION` se aquele estiver vazio, e `OPENAI_MODEL` como último fallback). A saída do modelo é validada localmente de forma fechada (`action` em `HOLD`/`CLOSE`, `confidence` em `low`/`medium`/`high`, `scenario` não vazio com até 240 caracteres, chaves exatas sem campos extras), com **no máximo 1 retry** de formato com diagnóstico (máximo de 2 chamadas LLM do revisor). Falha persistente de formato ou do provedor usa o envelope `error` HTTP 503 e nunca produz `CLOSE`.

Além de `snapshot` (com `position_feedback`), indicadores e `subagent_outputs.technical_interpretation`, o revisor recebe em `position_metrics` métricas determinísticas calculadas pelo backend (`backend/position_feedback.py`):
- `reference_exit_price`: cotação de saída de referência (`current_quote.bid` para posição `BUY`, `current_quote.ask` para posição `SELL`).
- `unrealized_points`: pontos direcionais desde `entry_price` até `reference_exit_price` (`(exit - entry)` para BUY, `(entry - exit)` para SELL; 1 ponto = 1,0 unidade de preço; arredondado a `digits`). Positivo = lucro flutuante em pontos.
- `mfe_points` e `mae_points`: maiores magnitudes não negativas de ganho flutuante (excursão favorável) e perda flutuante (excursão adversa) em pontos desde `opened_at`, usando candles M5 cuja barra se sobrepõe à vida da posição (`timestamp + 5 min > opened_at`) e incluindo `reference_exit_price`. Se não houver candle sobreposto, usa apenas o resultado atual da cotação (`candles_since_open = 0`).
- `giveback_from_mfe_points`: recuo desde o pico favorável (`max(0, mfe_points - unrealized_points)`).
- `stop_buffer_points`: buffer restante até atingir o SL a partir da cotação atual (`reference_exit_price - stop_loss` para BUY, `stop_loss - reference_exit_price` para SELL; `null` se `stop_loss` for `null`; negativo indica preço já além do SL).
- `take_profit_remaining_points`: pontos favoráveis restantes até o TP (`take_profit - reference_exit_price` para BUY, `reference_exit_price - take_profit` para SELL; `null` se `take_profit` for `null`).
- `remaining_reward_risk_ratio`: `take_profit_remaining_points / stop_buffer_points` (4 casas) quando ambos existem e `stop_buffer_points > 0`; senão `null`.
- `minutes_open` (desde `opened_at` até `sent_at`), `candles_since_open`, `unrealized_profit` (moeda) e `daily_realized_points`.

| Campo de `position_feedback` | Tipo | Regra |
| --- | --- | --- |
| `action` | string | `HOLD` (manter posição com SL/TP atuais; nenhuma ordem é decorrência direta) ou `CLOSE` (recomendação de saída da posição inteira a mercado). |
| `position_id` | string | Eco do `position_feedback.position_id` da requisição, preenchido pelo backend. O EA confere se é exatamente a posição que pediu revisão. |
| `direction` | string | `BUY` ou `SELL`, sentido da posição revisada ecoado da requisição (não é direção de ordem nova). |
| `reference_price` | número | Cópia de `reference_exit_price` (preço de referência de saída do snapshot), finito > 0 e alinhado a `tick_size`. É informativo: a ordem de saída do EA usa a cotação viva do terminal no momento do envio. |
| `scenario` | string | Texto não vazio em português brasileiro de 1 a 240 caracteres (o prompt orienta frase curta abaixo de 180 caracteres) explicando o motivo concreto de manter ou sair. |
| `confidence` | string | `low`, `medium` ou `high`. |

No modo feedback, a decisão **não passa** por `validate_operational_candidate` (`backend/risk.py`): os limites de entrada nova (`risk_reward`, `stops_level_points` de entrada, `net_expected_reward` e `estimated_loss` de plano novo) não se aplicam a sair ou manter uma posição já aberta. `sources` contém o bloco `technical` (`status` `valid`, com `model_interpretation` em `data` quando a análise gráfica rodou) e, quando o contexto macro persistido estiver habilitado e houver relatório reutilizável do instrumento, também `macroeconomic_news` (com `valid_until` limitado ao prazo do mercado para o EA aceitar a fonte). A macro é contexto secundário ponderado por `age_minutes`/`stale` no prompt do revisor, nunca fonte única de `CLOSE` ou `HOLD`.

O backend nunca executa ordens. A execução no EA segue o estado da boleta: com **automação ligada** e Feedback de posição ligado, `CLOSE` só pode virar ordem de saída após revalidações locais (vigência, travas locais, posição ainda única no símbolo com o mesmo `position_id` e mesma direção, sem ordens ativas); com **automação desligada**, o feedback só exibe a recomendação e o fechamento exige clique manual no botão **FECHAR POSIÇÃO** enquanto a recomendação estiver vigente. `HOLD`, `no_signal`, erro HTTP, erro de transporte, resposta inválida ou vencida nunca fecham posição nem removem SL/TP.

### `reason_code` de respostas HTTP 200 `no_signal`

| Código | Quando ocorre |
| --- | --- |
| `insufficient_market_data` | Menos de 5 candles válidos ou análise parcial (5–19 candles) que não pode sustentar a proposta acionável. Vale para entrada e feedback (no feedback, análise parcial sempre retorna este código, mesmo se o modelo pediu `CLOSE`). |
| `stale_market_snapshot` | Snapshot/cotação expirou antes ou durante a análise. |
| `decision_agent_disabled` | Agente DECISION desligado na configuração (`AGENT_DECISION_ENABLED=false`). Vale para entrada e feedback; análise gráfica e modelos não são chamados. |
| `model_no_signal` | Agente DECISION de entrada concluiu que não há operação proposta. Não ocorre no modo feedback (que usa `HOLD` dentro de `status: position_feedback` para manter). |
| `invalid_direction` | A direção candidata não é `BUY` ou `SELL` (somente validação de entrada). |
| `symbol_properties_unavailable` | Dados de tick ou distância mínima não permitem validar o plano derivado. |
| `invalid_prices` | Cotação de referência ou preços derivados do plano não são preços positivos válidos. Também ocorre em feedback se a cotação de saída de referência (`bid` ou `ask`) não for positiva e finita. |
| `off_tick` | Entrada, stop ou alvo derivados não respeitam o tick size do símbolo (entrada); ou cotação de referência de saída fora de `tick_size` (feedback, verificado antes de chamar os modelos). |
| `stop_level_violation` | Stop ou alvo derivados violam a distância mínima do broker (somente entrada). |
| `risk_limit_unconfigured` | Distância de stop, relação risco-retorno, quantidade ou custo necessário está inválido/ausente para validar a operação de entrada (não se aplica à saída em modo feedback). |
| `net_return_non_positive` | Custos eliminam o retorno líquido esperado de uma entrada nova (não impede saída de posição aberta no modo feedback). |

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

Dados técnicos insuficientes retornam HTTP 200 `no_signal` com `reason_code: insufficient_market_data`. Se `sent_at` ou a cotação vencer antes ou durante os modelos, a resposta é HTTP 200 `no_signal`, `reason_code: stale_market_snapshot`, sem preços acionáveis. O limite inicial de idade de `sent_at` e `current_quote.timestamp` é 30 segundos, configurável em `MARKET_SNAPSHOT_MAX_AGE_SECONDS`. A validade da resposta acionável é limitada a um minuto após a conclusão e pela validade do snapshot/cotação; a validade de contexto macro não altera esse prazo. Se o agente principal DECISION estiver desativado, a rota retorna `no_signal` com `reason_code: decision_agent_disabled` (tanto em entrada quanto em feedback).

O backend persiste as evidências e versões dos agentes executados junto ao resultado. Respostas `status: position_feedback` são persistidas com `state` = `position_feedback` e o objeto do feedback (incluindo `action` e `position_id`) gravado no campo `decision` do registro local para auditoria, junto das versões `position_feedback` (prompt) e `position_feedback_model` (modelo) — não `market-decision-v11`. Registra durações de indicadores, subagentes, revisão/decisão e persistência em milissegundos no log local, sem credenciais ou respostas brutas do provedor. `GET /health` informa os flags ativos.

O EA verifica envelope, validade, símbolo, direção e alinhamento ao tick do preço de referência. Relação 1:2 significa distância entrada-stop : entrada-alvo = 1:2; 1:3 significa 1:3. O EA não recalcula a decisão: usa a direção recebida e deriva entrada, stop e alvo da cotação viva, de `stop_distance_points` e do RR configurados. Correlação da resposta é feita por `request_id`.

O backend interpreta essa relação como razão geométrica entre distâncias de preço e a aplica ao derivar o plano avaliado. Custos são aplicados separadamente ao cálculo em moeda da conta: compõem a perda estimada e o retorno líquido esperado precisa permanecer positivo após custos. O backend não recebe nem aplica limites financeiros por operação ou por dia. Campos extras são ignorados, não reinterpretados.

## Resposta de erro `error`

Em falha HTTP ou de aplicação, o servidor pode devolver `schema_version`, `message_type: error`, `request_id`, `error.code`, `error.message` e `error.retryable`. O EA mostra o código/estado e não transforma erro em sinal neutro nem reaproveita análise vencida. Clientes e servidores devem rejeitar versões de esquema incompatíveis.

## Execução

O contrato não envia ordem ao backend. `preferences.contracts` é informativo para estimativa e auditoria; depois de receber decisão válida, o EA usa a quantidade configurada no painel. A automação inicia desligada e deve ser ligada manualmente no painel; enquanto ativa, uma decisão válida gera ordem a mercado sem confirmação por operação, desde que limites de risco, símbolo e demais validações estejam configurados e válidos. Por padrão (Feedback de posição desligado), o polling pausa enquanto houver posição ou ordem ativa no símbolo e retoma após o encerramento. Com Feedback de posição ligado, o EA só revisa quando houver **exatamente uma posição** no símbolo configurado e **nenhuma ordem ativa/pendente** nele; ordem ativa, múltiplas posições (contas hedging), trava diária atingida, histórico não confirmado ou bloqueio de execução continuam pausando as consultas e preservando a posição com seus SL/TP. O feedback nunca abre, aumenta, adiciona (martingale) nem reverte posição: em `HOLD` nenhuma ordem é enviada; em `CLOSE` o fechamento, quando permitido pelo modo (automação ligada no ciclo automático, ou confirmação pelo botão **FECHAR POSIÇÃO** com automação desligada), é enviado pelo EA como `TRADE_ACTION_DEAL` com `request.position` = `POSITION_TICKET` e volume = `POSITION_VOLUME` atual relido antes do envio, direção oposta à posição (SELL para posição BUY, BUY para posição SELL), preço pela cotação viva (bid para sair de BUY, ask para sair de SELL), sem anexar novos `sl`/`tp` na ordem de fechamento. Antes do envio o EA confere que o `POSITION_IDENTIFIER` ainda existe e tem a mesma direção revisada; se a posição fechou por SL/TP ou ação manual durante a consulta, o resultado é descartado. Resultado ambíguo de fechamento bloqueia novas operações do EA e desliga a automação para conferência, sem repetir ordem automaticamente. O limite de perda diária nunca fecha posições — ele desliga automação e suspende consultas e ações da boleta, mantendo SL/TP originais no servidor.

A entrada é sempre a mercado com a cotação disponível no instante do envio. No momento de enviar, o EA lê a cotação viva, define a entrada como o ask (compra) ou bid (venda), posiciona o stop loss a `stop_distance_points` (arredondado para baixo ao tick, mínimo 1 tick) e o take profit a `risk_reward` vezes essa distância. Todos os níveis são revalidados contra tick size, distância mínima do broker (medida do lado de fechamento: bid na compra, ask na venda), custos e retorno líquido, e enviados com SL/TP anexados. A resposta expira em até um minuto e nunca depois do snapshot/cotação; o deslocamento entre o preço da análise e o de execução é registrado na auditoria do EA.

### Tipos e dados de sources

Todo bloco tem type, status, source, observed_at, valid_until e summary; também pode conter data.

| type | Quando aparece | Dados e status |
| --- | --- | --- |
| technical | Sempre, com os indicadores calculados do snapshot. | data contém o status do cálculo (ready, partial ou insufficient), versão, valores, campos ausentes e interpretação determinística. Com o agente de análise gráfica ativo, também contém model_interpretation (trend: `bullish`/`bearish`/`sideways`/`unclear`; momentum: `positive`/`negative`/`mixed`/`unclear`; saturation: `none`/`overbought`/`oversold`/`exhaustion_up`/`exhaustion_down`; structure: `top_formation`/`bottom_formation`/`breakout`/`breakdown`/`pullback`/`range`/`unclear`; support e resistance: preço numérico positivo ou `null`, com support ≤ resistance quando ambos numéricos; entry_timing: `favorable`/`wait_pullback`/`extended`/`avoid`; summary: texto de 1 a 240 caracteres; rationale: texto de 1 a 300 caracteres; e model_id). O status do bloco é valid ou insufficient. |
| macroeconomic_news | Quando o contexto macro está habilitado e existe relatório armazenado do mesmo instrumento (WDO ou WIN), produzido pelo agente de análise macroeconômica a partir de coleta executada pelo backend. O valor `macroeconomic_news` de `type` é mantido por compatibilidade com o EA, que valida esse identificador. | data contém report_id, instrument, report_version, state, as_of, completed_at, report_valid_until, age_minutes, stale, model_id, prompt_version, research (`searches` buscas solicitadas, `searched` buscas que devolveram resultados, `fetches` downloads de página tentados, `readable_fetches` páginas legíveis, `turns` chamadas LLM de síntese — 1 ou 2 —, `max_searches`, `max_fetches`, `executed`, `calls` registros de busca/download com `operation` `search` ou `fetch`, `source` (`searxng`), `search_endpoint`, `model_id` e `prompt_version`), assessment (bias, confidence, horizon, attention, rationale, invalidators), drivers, events e sources (até seis fontes, cada uma com URL, confirmação, relevância e a leitura individual: direction, impact e channel). O status do bloco é available ou no_relevant_news. |

DECISION (entrada ou revisão de posição) e o agente de análise gráfica só rodam quando `AGENT_DECISION_ENABLED` está ativo; a análise gráfica também requer `AGENT_TECHNICAL_INTERPRETATION_ENABLED`. Se DECISION estiver desativado, a análise responde `decision_agent_disabled` sem chamar a análise gráfica. A rota nunca executa coleta no SearXNG nem síntese do agente macro. Versões de prompt online: `technical-interpretation-v6` (análise gráfica; quando `snapshot.position_feedback` está presente, deixa explícito no texto se a leitura favorece ou se voltou contra o lado da posição aberta, mantendo o mesmo schema JSON), `market-decision-v11` (entrada normal) e `position-feedback-v1` (revisão cética de posição). Em requisições de feedback com contexto macro habilitado, o mesmo `macro_context` persistido do instrumento é entregue ao agente revisor.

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

Exemplos ficam em `contracts/examples/`: `health.json`, `request-valid.json`, `response-valid.json`, `response-no-signal.json`, `error-invalid-request.json` e os exemplos de revisão de posição `request-position-feedback.json`, `response-position-feedback-hold.json` e `response-position-feedback-close.json` (note que `request-position-feedback.json` tem poucos candles por ser estrutural, como `request-valid.json`; para análise completa gere um snapshot novo pelo gerador CLI). Rode `.venv/bin/python -m unittest discover -s tests` para validar envelope, tipos, limites, expiração, versão, `position_feedback` (request e response) e coerência da boleta.
