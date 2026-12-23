# fastapi-analysis-api Specification

## Purpose
Define a interface HTTP local usada pelo EA para verificar disponibilidade do backend e submeter snapshots de mercado para análise, com respostas compatíveis e explicáveis.

## Requirements

### Requirement: Backend expõe estado de saúde
O serviço SHALL expor uma rota de health que informe se a API está operacional sem incluir credenciais ou dados de usuário.

#### Scenario: Serviço operacional
- **WHEN** o EA ou operador consulta a rota de health
- **THEN** a resposta indica estado operacional, versão do serviço e flags ativos dos agentes

### Requirement: API valida e analisa snapshots do EA
A rota de análise SHALL aceitar apenas snapshots compatíveis com a versão do contrato, validar campos obrigatórios e retornar uma resposta versionada com decisão, evidências e parâmetros da boleta quando aplicável. Um snapshot tecnicamente suficiente SHALL seguir a interpretação técnica e a decisão, sem exigir pesquisa ou contexto macroeconômico. A duração da janela M5 SHALL ser configurável entre 24 horas e 7 dias, inclusive. O fim da janela SHALL ser anterior ou igual a `sent_at`, com atraso máximo de cinco minutos. O contrato 1.5 aceita adicionalmente o objeto raiz **opcional** `forming_candle` (barra M5 ainda em formação e seus `indicators` instantâneos), validado de forma estrita sempre que a chave estiver presente, e exige `terminal_indicators` com série de até 288 barras M5 fechadas terminando em `candles[-1]`. O objeto opcional `forming_candle` SHALL exigir: `timestamp` com `window.from <= timestamp <= sent_at`, `timestamp > candles[-1].timestamp` e `timestamp + 5 min > sent_at` (podendo ser maior que `window.to` quando `window.to` está até 5 min atrás de `sent_at`); OHLC finito coerente; volumes inteiros ≥ 0 ou `null`; `indicators` objeto com as seis chaves (`ema_9`, `ema_20`, `ema_50`, `rsi_14`, `atr_14`, `daily_vwap`) finitas ou `null` (RSI 0–100, demais ≥ 0).

#### Scenario: Snapshot válido
- **WHEN** a requisição contém snapshot e preferências válidos para a versão declarada (com ou sem `forming_candle` válido)
- **THEN** a API executa o fluxo técnico seguido da decisão e devolve resposta correlacionada compatível com o contrato

#### Scenario: Snapshot inválido ou versão incompatível
- **WHEN** faltam campos obrigatórios ou a versão não é suportada
- **THEN** a API retorna erro estruturado e não produz recomendação acionável

#### Scenario: `current_quote` é opcional e se presente continua sujeito às regras de quote vivo
- **WHEN** o request omite `current_quote` (`current_quote` não está na raiz, com ou sem `"current_quote"` em `unavailable_fields`)
- **THEN** a validação estrutural aceita a requisição (desde que os demais campos obrigatórios estejam válidos)
- **WHEN** o request traz `current_quote` como `null`/não objeto ou com `timestamp` a mais de 5 min de `sent_at` ou preços inválidos
- **THEN** a rota responde HTTP 422 `invalid_request` sem chamar modelos

#### Scenario: Sem `current_quote` roda análise gráfica, pula DECISION e avisa possível mercado fechado
- **WHEN** o request omite `current_quote` (mercado fechado / sem BID/ASK), tem candles e `sent_at` válidos dentro de `MARKET_SNAPSHOT_MAX_AGE_SECONDS` e `AGENT_DECISION_ENABLED=true`
- **THEN** a rota executa `interpret_technical` quando habilitado pelas flags (recebendo `snapshot` sem `current_quote`), grava a leitura do modelo em `sources[0]` (`summary` e `data.model_interpretation`), **não** chama `decide`/`review_position`/`validate_feedback_market`/`build_position_metrics` e devolve HTTP 200 `status: "no_signal"`, `decision: null`, `reason_code: "quote_unavailable"` e chave `position_feedback` ausente na raiz
- **AND** `reason` informa ausência de BID/ASK e possível mercado fechado (para WDO contendo `referência WDO: 9h às 19h`; para WIN texto genérico sem essa referência), e `expires_at` e todos os `sources[].valid_until` são `completed + 1 min` (válidos para o parser do EA), sem qualquer ordem ou saída de posição
- **AND** esses pares request/response também são persistidos em `http_request_logs` quando `HTTP_REQUEST_LOG_ENABLED` está ativo

#### Scenario: `forming_candle` presente e inválido é rejeitado com 422 `invalid_request`
- **WHEN** o request traz `forming_candle` como `null`/não objeto, ou com timestamp ≤ `candles[-1].timestamp`, `timestamp + 5 min <= sent_at` (já fechada), timestamp fora de `[window.from, sent_at]`, OHLC incoerente, volumes negativos/fracionários ou `indicators` ausente/inválido
- **THEN** a rota responde HTTP 422 no envelope de erro `invalid_request` sem chamar modelos

### Requirement: Registro HTTP de debug preserva a superfície de duas rotas
O middleware de logs HTTP (`http_request_logs` no SQLite local) SHALL operar na camada HTTP do ASGI sem registrar rotas adicionais e sem alterar corpos, headers, status HTTP ou envelope de erros/health. A aplicação SHALL continuar expondo somente `GET /health` e `POST /v1/analyze`, com `/docs`, `/redoc` e `/openapi.json` desativados.

#### Scenario: Log HTTP não altera respostas nem cria endpoints
- **WHEN** `HTTP_REQUEST_LOG_ENABLED` está ligado (padrão) ou desligado
- **THEN** os status, corpos e headers devolvidos por `/health` e `/v1/analyze` são idênticos ao comportamento sem log, `/docs`, `/redoc` e `/openapi.json` continuam inexistentes e nenhum endpoint de leitura de logs passa a existir

### Requirement: Contrato 1.5 define pontos de mercado sem ambiguidade
O endpoint único `POST /v1/analyze` SHALL aceitar snapshots schema 1.5, nos quais `preferences.stop_distance_points` usa pontos de mercado, com 1 ponto igual a 1,0 unidade de preço. As propriedades técnicas `symbol_properties.point`, `tick_size` e `stops_level_points` SHALL manter suas unidades de terminal/broker e não SHALL ser reinterpretadas como pontos de mercado.

#### Scenario: Snapshot 1.5 válido
- **WHEN** um snapshot schema 1.5 envia distância de stop em pontos de mercado e propriedades de preço/tick válidas
- **THEN** o backend valida e processa a requisição pela rota `POST /v1/analyze`, correlacionando a resposta pelo mesmo `request_id`

#### Scenario: Cliente schema 1.4 ou outra versão
- **WHEN** a rota recebe schema 1.4 ou outra versão não suportada
- **THEN** responde HTTP 400 com `unsupported_schema_version` e não interpreta o campo antigo como distância de stop

#### Scenario: Propriedades técnicas e unidade de risco
- **WHEN** `point` difere de 1,0 e `tick_size` representa meio ponto de mercado
- **THEN** `stop_distance_points` continua representando pontos de mercado, enquanto `stops_level_points` é convertido usando `symbol_properties.point`

### Requirement: Resposta sem operação explica a decisão
Uma resposta `no_signal` SHALL incluir código de motivo estável e explicação curta voltada à operação, sem expor raciocínio privado do modelo.

#### Scenario: Risco inviável
- **WHEN** stop, alvo, relação risco-retorno, custo ou limite configurado impede uma operação válida
- **THEN** a API retorna `no_signal` com código e descrição que identifiquem a condição impeditiva

### Requirement: API não registra segredos
A API SHALL omitir chaves de provedores e demais segredos dos corpos de resposta, logs operacionais e mensagens de erro.

#### Scenario: Falha em provedor
- **WHEN** uma dependência externa retorna erro
- **THEN** a resposta informa indisponibilidade sem reproduzir chave, cabeçalho de autorização ou conteúdo secreto

### Requirement: API depende de contexto macro válido para sinal acionável
A rota `POST /v1/analyze` SHALL usar somente contexto macro persistido, atual e do mesmo instrumento. Se esse contexto não estiver disponível, SHALL devolver erro estruturado `macro_context_unavailable`, sem decisão acionável e sem iniciar pesquisa web durante a requisição.

#### Scenario: Contexto ausente ou vencido
- **WHEN** chega snapshot tecnicamente suficiente e não há contexto macro utilizável para seu instrumento
- **THEN** a API devolve envelope de erro 1.1 com código `macro_context_unavailable`, sem decisão de compra ou venda

#### Scenario: Contexto válido
- **WHEN** existe contexto utilizável para o instrumento e o snapshot é válido
- **THEN** a resposta mantém o contrato 1.1 e inclui a evidência macro com horário de coleta e validade originais do cache

### Requirement: Recomendação acionável exige mercado ainda atual ao terminar
O backend SHALL verificar a idade do snapshot e da cotação antes das chamadas de modelo e novamente antes de devolver uma decisão acionável, usando limites configuráveis. Um resultado que ultrapasse esses limites SHALL não ser acionável, mesmo que o snapshot fosse atual ao chegar.

#### Scenario: Modelo demora além da validade do snapshot
- **WHEN** a interpretação ou decisão termina depois do limite de atualidade do snapshot ou da cotação
- **THEN** a API devolve `no_signal` com motivo estável `stale_market_snapshot` e não envia preços acionáveis

#### Scenario: Análise termina dentro da validade
- **WHEN** contexto macro, snapshot e cotação ainda estão atuais ao término
- **THEN** a API pode devolver `actionable` somente após as validações determinísticas existentes, com `expires_at` posterior à criação e limitado pela validade dos dados usados

### Requirement: Endpoint não depende de contexto macroeconômico
O endpoint `POST /v1/analyze` SHALL concluir a análise sem coletar RSS, fazer pesquisa macroeconômica ou consultar cache macro, independentemente de configurações NEWS legadas.

#### Scenario: Pesquisa macro indisponível
- **WHEN** um snapshot válido é enviado sem pesquisa macro executada ou contexto macro persistido
- **THEN** a API continua o fluxo técnico e de decisão sem retornar erro por falta de pesquisa ou cache macro

#### Scenario: Configuração NEWS legada habilitada
- **WHEN** o processo contém uma configuração legada que habilitaria NEWS
- **THEN** `POST /v1/analyze` não chama RSS nem pesquisa web e a resposta não apresenta evidência macro como se tivesse sido consultada

### Requirement: Preferências de análise não incluem limites financeiros
O contrato de análise SHALL receber distância de stop em pontos, custo de ida e volta por contrato, risco-retorno e contratos, sem exigir nem aplicar limites financeiros por operação ou por dia. A perda diária em pontos SHALL permanecer local à boleta.

#### Scenario: Preferências sem limites financeiros
- **WHEN** um snapshot válido contém as preferências de análise e não contém os limites financeiros anteriores
- **THEN** o backend valida e processa o snapshot sem exigir esses limites

#### Scenario: Dados de mercado indisponíveis
- **WHEN** volumes direcionais ou outros campos de mercado não estão disponíveis no terminal
- **THEN** o snapshot os representa como indisponíveis conforme o contrato e não inventa valores

#### Scenario: Plano de operação derivado
- **WHEN** uma decisão BUY ou SELL é validada com distância de stop de 50 pontos e a preferência é 1:2
- **THEN** o plano avaliado coloca o alvo a 100 pontos da entrada na direção de lucro, sujeito às regras do instrumento, e a resposta informa perda e retorno líquido com esses valores

### Requirement: Rota única aceita position_feedback opcional para revisão de posição aberta
O endpoint `POST /v1/analyze` (`schema_version` `"1.5"`) SHALL aceitar o objeto opcional `position_feedback` na raiz do snapshot para revisão de posição aberta na mesma rota, validando todos os seus campos quando presente e rejeitando `null`/inválidos com HTTP 422 `invalid_request`. O limite diário não é recebido. O serviço SHALL manter somente `GET /health` e `POST /v1/analyze`.

#### Scenario: Campo ausente mantém fluxo de entrada idêntico
- **WHEN** a requisição não contém a chave `position_feedback`
- **THEN** o validador e a rota executam exatamente o fluxo de entrada normal (`actionable` ou `no_signal`), sem emitir a chave `position_feedback` na resposta

#### Scenario: position_feedback nulo ou malformado retorna 422
- **WHEN** a chave `position_feedback` está presente com valor `null`, array, tipo inválido ou campo ausente/fora das regras
- **THEN** a rota responde HTTP 422 com envelope `message_type: "error"` e `error.code: "invalid_request"`, sem chamar modelos; JSON sintaticamente malformado continua sujeito ao 422 padrão FastAPI (`detail`)

#### Scenario: Revisão concluída responde status position_feedback sem preços de entrada
- **WHEN** a requisição tem `position_feedback` válido, indicadores `ready` (>= 20 candles), mercado atual, cotação de saída válida e `AGENT_DECISION_ENABLED` ativo, e a revisão do modelo responde `HOLD` ou `CLOSE` válidos
- **THEN** a rota devolve HTTP 200 `status: "position_feedback"`, `decision`, `reason_code` e `reason` iguais a `null`, e objeto raiz `position_feedback` com `action` (`HOLD`/`CLOSE`), `position_id` e `direction` ecoados do request pelo backend, `reference_price` (`current_quote.bid` para posição BUY e `current_quote.ask` para SELL, positivo e alinhado a `tick_size`), `confidence` e `scenario` (1–240 caracteres), `expires_at` limitado a um minuto e ao prazo do mercado, e `sources` com evidência `technical` (e `macroeconomic_news` quando macro persistido estiver ativo)

#### Scenario: Revisão nunca retorna sinal de entrada e falha de forma preservadora
- **WHEN** a requisição está em modo feedback
- **THEN** a rota nunca emite `status: "actionable"` nem chama `decide`/`validate_operational_candidate` para entrada nova; menos de 5 candles, 5–19 candles (`partial`, mesmo se o modelo pedir CLOSE), snapshot/cotação vencidos antes ou depois dos modelos, cotação de saída inválida ou fora do tick, ausência de `current_quote` e `AGENT_DECISION_ENABLED=false` produzem HTTP 200 `no_signal` com `reason_code` (`insufficient_market_data`, `stale_market_snapshot`, `invalid_prices`, `off_tick`, `quote_unavailable` ou `decision_agent_disabled`) e sem chave `position_feedback`, preservando a posição no cliente; erros de provedor/formato do revisor retornam HTTP 503 no envelope de erro

#### Scenario: Persistência e exemplos do modo feedback
- **WHEN** uma revisão de posição é concluída com `status: "position_feedback"`
- **THEN** o registro local persiste `state` igual a `"position_feedback"`, grava o objeto do feedback na coluna `decision` para auditoria e registra as versões `position_feedback` e `position_feedback_model` em vez das de entrada; os exemplos `contracts/examples/request-position-feedback.json`, `response-position-feedback-hold.json` e `response-position-feedback-close.json` passam nos validadores oficiais

### Requirement: Contrato 1.5 suporta allowed_entry_types e decisões MARKET, LIMIT e STOP
No `POST /v1/analyze` (schema `"1.5"`), `preferences.allowed_entry_types` SHALL ser array opcional de 1–3 valores únicos em `MARKET`/`LIMIT`/`STOP` (padrão `["MARKET"]`); inválido retorna 422 `invalid_request` sem modelos. Em `actionable` de entrada, `decision` SHALL ter `direction`, `entry_type` permitido e `entry_price` no tick, sem SL/TP, validada com `expected_entry_types`. Em feedback é validado e ignorado. Mantêm-se as 2 rotas.

#### Scenario: Request sem allowed_entry_types mantém mercado
- **WHEN** a requisição de entrada omite `preferences.allowed_entry_types` e o DECISION responde `action: "BUY"` com `entry_type: "MARKET"`
- **THEN** `decision` do contexto enviado ao DECISION informa `allowed_entry_types: ["MARKET"]` e a resposta acionável traz `entry_type: "MARKET"` e `entry_price` igual a `reference_price`

#### Scenario: Limit ou Stop permitido retorna gatilho no tick e do lado correto
- **WHEN** `allowed_entry_types` inclui `LIMIT` e/ou `STOP` e o DECISION escolhe `action` (`BUY`/`SELL`) com `entry_type` desse conjunto, e o plano passa em `validate_operational_candidate` com a saída da análise gráfica
- **THEN** a rota retorna HTTP 200 `actionable` com `entry_type` igual ao escolhido e `entry_price` alinhado a `tick_size` (`< ask` para Buy Limit, `> bid` para Sell Limit, `> ask` para Buy Stop, `< bid` para Sell Stop, e distância `>= stops_level_points * point` da ponta de referência), passando em `validate_response` com `expected_entry_types` igual à lista permitida

#### Scenario: Tipo não permitido ou plano inválido nunca vira mercado silenciosamente
- **WHEN** o modelo tenta `entry_type` fora de `allowed_entry_types` (rejeitado pelo validador local com até 1 retry e HTTP 503 `invalid_model_output` se persistir, ou `no_signal` `invalid_direction` na checagem defensiva de `risk.py`), ou o gatilho/plano do tipo escolhido falha em `risk.py` (`off_tick`, `invalid_prices`, `stop_level_violation`, `risk_limit_unconfigured`, `net_return_non_positive`)
- **THEN** a rota devolve o erro HTTP 503 `invalid_model_output` ou HTTP 200 `no_signal` com `decision: null` e o `reason_code` correspondente, sem emitir decisão de outro tipo nem `MARKET` substituto

#### Scenario: allowed_entry_types inválido retorna 422 sem modelos
- **WHEN** `preferences.allowed_entry_types` vem como `[]`, `["LIMIT","LIMIT"]`, `["BUY_LIMIT"]`, `null`, `"LIMIT"` ou outro formato inválido (mesmo em request com `position_feedback`)
- **THEN** a rota responde HTTP 422 com envelope `error.code: "invalid_request"` e nenhum agente de modelo é chamado

#### Scenario: Campos e enums de decision acionável são estritos
- **WHEN** `status` é `"actionable"` em entrada normal
- **THEN** `decision` contém exatamente os campos obrigatórios `direction` (`BUY`/`SELL`), `entry_type` (`MARKET`/`LIMIT`/`STOP` em `allowed_entry_types`), `entry_price` e `reference_price` (finitos > 0 no tick), `risk_reward` (`1:2`/`1:3`), `scenario` (1–240), `confidence` (`low`/`medium`/`high`), `estimated_loss` e `net_expected_reward` (> 0), sem `stop_loss` nem `take_profit`, com `reason_code`/`reason` nulos

#### Scenario: Feedback ignora allowed_entry_types após validá-lo
- **WHEN** um request com `position_feedback` válido traz `preferences.allowed_entry_types: ["LIMIT"]`
- **THEN** a rota executa apenas revisão de posição (`position_feedback` ou `no_signal`), não chama `decide` de entrada e mantém `expected_position_feedback` na validação de resposta

#### Scenario: Exemplos cobrem tipos permitidos
- **WHEN** os exemplos `request-entry-types.json` e `response-buy-limit.json`/`response-sell-limit.json`/`response-buy-stop.json`/`response-sell-stop.json` são validados
- **THEN** os exemplos passam em `validate_request`/`validate_response` (com `expected_entry_types` correspondente) e `entry_price` das respostas coincide com o cálculo determinístico de `validate_operational_candidate`, sem criar rota adicional
