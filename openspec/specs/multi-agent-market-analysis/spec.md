# multi-agent-market-analysis Specification

## Purpose
Define a execução condicional do agente de análise gráfica online e o uso opcional do relatório do agente macro persistido, consolidados pelo agente de decisão e validados deterministicamente antes de chegar ao EA.

## Requirements

### Requirement: Análise técnica determinística usa somente dados recebidos
A análise técnica determinística SHALL derivar indicadores do snapshot recebido fora do modelo (`technical.py`, calculados somente sobre os candles de `snapshot.candles` — candles fechados enviados pelo EA — sem incluir `forming_candle`) e identificar dados insuficientes. `forming_candle` NÃO conta para os mínimos de candles. Com 5 a 19 candles M5 válidos, SHALL calcular apenas os indicadores possíveis e impedir decisão acionável; com menos de 5 candles, SHALL retornar dados insuficientes sem chamar os modelos.

#### Scenario: Snapshot contém dados suficientes
- **WHEN** o snapshot contém candles e campos necessários para os indicadores configurados
- **THEN** a análise técnica retorna valores, período utilizado e interpretação associada aos dados

#### Scenario: Snapshot insuficiente
- **WHEN** os candles ou campos não permitem calcular a análise configurada
- **THEN** o resultado identifica os dados ausentes e não inventa indicadores

#### Scenario: Snapshot parcial de cinco a dezenove candles
- **WHEN** há de 5 a 19 candles M5 válidos
- **THEN** o backend calcula os indicadores possíveis, marca os demais ausentes (`partial`) e nenhuma resposta é acionável

### Requirement: O agente de análise gráfica avalia picos, saturação e timing da entrada
Quando habilitado, o agente de análise gráfica (`technical_interpretation`, prompt `technical-interpretation-v9`, arquivo `backend/prompts/technical_interpretation_v9.txt` e `PROMPT_VERSIONS["technical_interpretation"] = "technical-interpretation-v9"`) SHALL receber no contexto JSON enviado ao LLM `snapshot` completo (contendo `snapshot.candles` fechados, `snapshot.current_quote` **quando presente** — opcional e omitido pelo EA em mercado fechado/sem BID-ASK, `snapshot.tick_flow`, `snapshot.forming_candle` quando presente com seus `indicators` instantâneos e `snapshot.terminal_indicators`), `terminal_indicators` também espelhado no topo do contexto, `indicators` do backend (sobre `candles` fechados) e `evidence` com `[technical_evidence]`. O prompt SHALL explicitar as localizações reais desses dados, instruir correspondência de `terminal_indicators` com `candles` por `timestamp` (série de até as 288 barras fechadas finais, nunca assumida 1:1 com janelas maiores), separar fontes/fórmulas (RSI/ATR de Wilder do MT5 vs médias simples do backend), tratar `forming_candle` como contexto vivo e mutável que não confirma rompimento/estrutura de candle fechado, tratar `null`/`unavailable_fields`/campos omitidos como desconhecido (nunca zero) e, quando `snapshot.current_quote` estiver ausente, deixar claro que não há preço vivo confirmado (analisar apenas candles fechados e indicadores, sem inventar bid/ask). A saída validada permanece o mesmo JSON com `trend`, `momentum`, `saturation`, `structure`, `support`, `resistance`, `entry_timing`, `summary` e `rationale`, sem definir ordem, entrada, stop ou alvo nem usar notícias. Com `snapshot.position_feedback`, o schema não muda e os textos indicam se a leitura favorece a posição ou virou contra ela. Revisão (`position-feedback-v1`) continua com prompt inalterado e recebe `forming_candle` dentro de `snapshot` (assim como DECISION `market-decision-v13`), sem alterar `risk.py` (que usa `candles` fechados e `support`/`resistance`). `technical-interpretation-v9` instrui ainda contra falsas relações: RSI caindo em linha reta para 30 é força vendedora e não sinal de compra (compra exige virada/divergência e reação do preço), volume alto em candles direcionais sem pavios confirma a direção e não exaustão, afastamento das médias/VWAP em tendência não implica retorno imediato, fundos/topos anteriores não são suportes/resistências garantidos sem reação de preço, estrutura e momentum têm precedência sobre indicadores isolados e três ou mais candles seguidos de corpo cheio sem pavio de rejeição indicam continuidade (nunca `entry_timing` `favorable` para contra-tendência nesse caso).

#### Scenario: Estrutura, saturação e timing chegam ao DECISION
- **WHEN** a análise gráfica está habilitada e o modelo responde conforme o schema
- **THEN** `subagent_outputs.technical_interpretation` leva todos esses campos ao DECISION, `model_interpretation` aparece em `data` da evidência `technical` e o bloco mantém `type: "technical"` e `status` `valid` ou `insufficient`

#### Scenario: Níveis e textos são validados de forma fechada
- **WHEN** `support` ou `resistance` não é número finito positivo nem `null`, `support > resistance`, falta chave obrigatória ou `summary`/`rationale` saem de 1–240/1–300 caracteres ou de seus enums
- **THEN** o backend rejeita a saída com `invalid_model_output` e faz no máximo 1 retry com feedback; persistindo o erro, responde erro de aplicação sem recomendação

#### Scenario: Resumo curto preserva o painel do EA
- **WHEN** a análise gráfica é aceita
- **THEN** `summary` tem de 1 a 240 caracteres em uma frase em português e atualiza o `summary` do bloco `technical`, enquanto `rationale` (1–300 caracteres) traz a explicação mais completa para o DECISION

### Requirement: Decisão de modelo usa provedor compatível com a API OpenAI
Os agentes `decision` e `technical_interpretation` SHALL usar o provedor de `OPENAI_API_BASE_URL` e a chave do operador, com modelos independentes, e responder JSON validado localmente. A análise gráfica roda antes da decisão como evidência consultiva, sem substituir indicadores nem regras determinísticas; a rota nunca executa coleta ou síntese macro.

#### Scenario: Decision reviews enabled subagents
- **WHEN** há dados técnicos suficientes, DECISION e análise gráfica estão habilitados e os modelos respondem validamente
- **THEN** a análise gráfica é chamada primeiro e DECISION recebe o snapshot, os indicadores e sua interpretação para propor `BUY`, `SELL` ou `NO_SIGNAL`

#### Scenario: Rota sem pesquisa macro e health com três flags
- **WHEN** uma requisição é processada ou `GET /health` é consultado
- **THEN** a rota não coleta RSS, não consulta SearXNG nem chama o agente macro, e `/health` traz em `agents` exatamente `decision`, `technical_interpretation` e `macro_context` (sem `news_analysis`, ignorando `AGENT_NEWS_ANALYSIS_ENABLED`)

#### Scenario: Contexto macro desabilitado
- **WHEN** `AGENT_MACRO_CONTEXT_ENABLED` está ausente ou é falso
- **THEN** o backend não consulta o contexto macro armazenado, não emite evidência macroeconômica e o agente de decisão recebe `macro_context.available` falso

#### Scenario: Technical interpretation is disabled
- **WHEN** `AGENT_TECHNICAL_INTERPRETATION_ENABLED` é falso
- **THEN** o backend não chama esse modelo e DECISION recebe o snapshot e os indicadores determinísticos sem saída de interpretação gráfica

#### Scenario: DECISION desligado gera no_signal sem chamar subagentes
- **WHEN** `AGENT_DECISION_ENABLED` é falso
- **THEN** a análise gráfica não é executada e a resposta é `no_signal` com `reason_code` `decision_agent_disabled`

#### Scenario: Rigor de entrada efetivo
- **WHEN** a requisição envia `preferences.entry_strictness` inteiro de 0 a 100, ou o omite
- **THEN** DECISION recebe esse valor em `entry_strictness` ou, quando omitido, `AGENT_DECISION_ENTRY_STRICTNESS` (padrão 50); valores fora de 0–100 são rejeitados com HTTP 422 antes de chamar modelos

#### Scenario: DECISION recebe stop, RR e distância do alvo sem devolver preços
- **WHEN** `decision_context` é montado
- **THEN** ele contém `stop_distance_points` e `risk_reward` de `preferences` (também espelhados no topo), mais `take_profit_distance_points` no topo igual à distância efetiva de stop arredondada para baixo ao tick (mínimo 1 tick) multiplicada pelo múltiplo de RR (2 para `1:2`, 3 para `1:3`), e DECISION responde apenas `action`, `entry_type`, `confidence` e `scenario`, sem preços

#### Scenario: Decisão recebida do modelo
- **WHEN** o provedor retorna uma resposta que corresponde ao formato de decisão
- **THEN** o backend valida e associa a resposta às versões do modelo e dos prompts usados

#### Scenario: Cada agente online tem um modelo configurado
- **WHEN** o operador define `OPENAI_MODEL_DECISION` e `OPENAI_MODEL_TECHNICAL_INTERPRETATION`
- **THEN** cada chamada usa o modelo do respectivo agente e registra seus identificadores no resultado persistido

#### Scenario: Chave ausente ou provedor indisponível
- **WHEN** não há chave configurada ou a chamada de um agente ativo não pode ser concluída
- **THEN** o backend retorna indisponibilidade sem criar recomendação de compra ou venda

#### Scenario: Provedor alternativo compatível com a API OpenAI
- **WHEN** o operador aponta `OPENAI_API_BASE_URL` para a base de um provedor diferente do padrão
- **THEN** o backend envia a mesma chamada de chat completions para a base configurada, sem campos exclusivos de outro provedor e sem ferramentas de busca, e mantém a validação fail-closed da saída

#### Scenario: Provedor recusa a saída estruturada fora do dialeto Go
- **WHEN** um provedor fora do dialeto Go recusa `response_format` por não suportar o parâmetro
- **THEN** o backend classifica a falha como `model_parameters_unsupported` e não reaproveita uma saída não validada

#### Scenario: Provedor Go recusa response_format
- **WHEN** a base configurada é do dialeto OpenCode Go e o provedor responde 400/404/422 citando `response_format` ou `json_schema`
- **THEN** o backend repete uma vez sem `response_format` e valida o JSON extraído pelos mesmos validadores locais fail-closed

### Requirement: Mensagens do modelo separadas em system e user
O backend SHALL enviar a cada agente um system prompt definido em arquivo versionado em `backend/prompts/` e um user prompt montado em código, contendo o cabeçalho de execução (data/hora UTC e de Brasília, fuso e `request_id` quando disponível) e o payload JSON íntegro do snapshot, dos indicadores e das evidências.

#### Scenario: Montagem da requisição
- **WHEN** o backend chama um agente habilitado
- **THEN** a mensagem system vem do arquivo versionado correspondente e a mensagem user traz os dados de execução seguidos do JSON, sem perder campos do contexto

#### Scenario: Alteração do texto de instruções
- **WHEN** o texto de instruções de um agente é alterado
- **THEN** o arquivo versionado e `PROMPT_VERSIONS` são atualizados juntos e a versão persistida na análise identifica o prompt usado

### Requirement: Decisão final é validada deterministicamente
Antes de responder, o backend SHALL calcular `entry_price` (`ask`/`bid` em `MARKET`; gatilho determinístico em `LIMIT`/`STOP`), derivar SL/TP por `stop_distance_points` e `risk_reward` dele e validar direção, `entry_type` em `allowed_entry_types` (default `["MARKET"]`), lado do gatilho, tick, `stops_level_points` (via `point`), custo e retorno líquido > 0. Stop efetivo é arredondado para baixo ao tick (mín. 1 tick; 1 ponto = 1,0 preço). Plano reprovado retorna `no_signal`, nunca outro tipo.

#### Scenario: Sinal passa pelas regras operacionais
- **WHEN** a direção e `entry_type` permitido propostos e a distância de stop configurada respeitam as regras de tick/stops level do instrumento
- **THEN** o backend retorna uma boleta coerente com `direction`, `entry_type`, `entry_price`, `reference_price`, a relação, a perda estimada e o retorno líquido do plano derivado, sem `stop_loss`/`take_profit`

#### Scenario: Sinal falha em regra operacional
- **WHEN** qualquer limite ou validação impede a operação do tipo escolhido
- **THEN** o backend substitui a recomendação por `no_signal` com código de motivo e explicação curta e não devolve `MARKET` nem outro tipo alternativo

#### Scenario: Modelo não fornece preços
- **WHEN** o modelo devolve `action`, `entry_type`, `confidence` e `scenario` (sem preços)
- **THEN** o backend calcula `entry_price` deterministicamente e valida SL/TP derivados do plano configurado sem depender de preços propostos pelo modelo

#### Scenario: Fórmulas determinísticas do gatilho pendente
- **WHEN** `risk.py` calcula `entry_price` para `entry_type` `LIMIT` ou `STOP` com `t = tick_size`, `min_dist = stops_level_points * point` e `swing_high`/`swing_low` dos últimos `min(12, len(candles))` candles M5
- **THEN** Buy Limit usa `floor_tick(min(anchor, ask - min_dist - t))` (`anchor` = `support` positivo `< ask` ou `swing_low`), Sell Limit usa `ceil_tick(max(anchor, bid + min_dist + t))` (`anchor` = `resistance` positivo `> bid` ou `swing_high`), Buy Stop usa `ceil_tick(max(swing_high + t, ask + min_dist + t))` e Sell Stop usa `floor_tick(min(swing_low - t, bid - min_dist - t))` (Buy Limit/Buy Stop medidos de `ask`; Sell Limit/Sell Stop de `bid`)

#### Scenario: Fallback de suporte e resistência na Limit
- **WHEN** a análise gráfica está desligada, retorna `support`/`resistance` `null` ou retorna níveis do lado errado do mercado (por exemplo suporte `>= ask` para `BUY`)
- **THEN** `risk.py` ancora Buy Limit em `swing_low` e Sell Limit em `swing_high` dos últimos ≤ 12 candles M5, mantendo o resultado alinhado ao tick e a `stops_level_points`

#### Scenario: Alvo deriva do múltiplo de RR configurado
- **WHEN** o plano é validado com `risk_reward` `1:2` ou `1:3`
- **THEN** o alvo é o múltiplo correspondente da distância de stop derivada, e os custos entram na perda estimada e devem deixar o retorno líquido esperado positivo

#### Scenario: Distância de stop em pontos de mercado com ponto MT5 diferente
- **WHEN** `point=0.001`, `tick_size=0.5` e a distância de stop é 5 pontos de mercado
- **THEN** uma distância de preço de 5,0 é respeitada, desde que entrada, stop e alvo derivados respeitem o tick e o stops level do broker

### Requirement: DECISION escolhe action e entry_type permitidos com prompt market-decision-v13
Na entrada normal, o DECISION SHALL usar prompt `market-decision-v13` e schema estrito de `action` (BUY/SELL/NO_SIGNAL), `entry_type` (MARKET/LIMIT/STOP), `confidence` e `scenario` (1–240), sem preços, com `allowed_entry_types` no topo do contexto. `decide` SHALL restringir `entry_type.enum` a `allowed_entry_types` e validar fail-closed com no máximo 1 retry (máx. 2 chamadas LLM; sem retry de formato em erro HTTP). `technical-interpretation-v9` não escolhe ordem nem preços.

#### Scenario: DECISION de entrada e revisor de posição são pulados sem current_quote
- **WHEN** o request não tem `current_quote` (`quote_available` falso) e `AGENT_DECISION_ENABLED=true`
- **THEN** `interpret_technical` roda quando habilitado (sem `current_quote` no snapshot), mas nem `decide` (entrada) nem `review_position` (feedback) são chamados; a resposta é HTTP 200 `no_signal` `quote_unavailable` com `model_interpretation` e `summary` gráfico em `sources[0]` e `expires_at`/`sources[].valid_until` de `completed + 1 min`, sem risco de ordem (mesmo que a análise gráfica leve mais que o prazo inicial de chegada do `sent_at`, pois candles são fechados e a resposta é `no_signal`)

#### Scenario: Tipo escolhido dentro da lista permitida é aceito pelo validador do modelo
- **WHEN** `allowed_entry_types` é `["LIMIT", "STOP"]` e o modelo responde exatamente `action: "BUY"`, `entry_type: "LIMIT"`, `confidence: "medium"`, `scenario` válido em português
- **THEN** `validate_candidate`/`decide` aceita a saída (registrando `model_id`) e o esquema enviado ao provedor tinha `entry_type.enum` igual a `["LIMIT", "STOP"]`

#### Scenario: entry_type fora dos permitidos dispara retry único e depois falha fechado
- **WHEN** `allowed_entry_types` é `["LIMIT"]` e o modelo responde `entry_type: "MARKET"` (ou com chave de preço extra, ou sem `entry_type`)
- **THEN** `decide` rejeita localmente com `invalid_model_output`, faz no máximo 1 retry incluindo o diagnóstico e a lista `["LIMIT"]` no system prompt, aceita se a segunda resposta for válida e permitida, e propaga HTTP 503 `invalid_model_output` se a segunda também for inválida (contabilizando no máximo 2 chamadas HTTP ao provedor). Erros HTTP/transporte do provedor seguem suas próprias regras e não recebem esse retry de formato

#### Scenario: Prompt orienta direção pós-preenchimento e playbook sem forçar tipo proibido
- **WHEN** `decision_v13.txt` é carregado
- **THEN** instrui escolher `entry_type` somente em `allowed_entry_types`, explica que `action` é o lado da posição após preencher (Buy Limit abaixo/suporte para subir depois; Sell Limit acima/resistência para cair depois; Buy Stop acima/máxima recente na continuação; Sell Stop abaixo/mínima recente na queda), orienta Market para gatilho fresco, Limit para recuo/rejeição em nível confirmado (proibindo `LIMIT` passivo contra aceleração direcional sem exaustão confirmada) e Stop para `breakout`/`breakdown`, pondera `entry_strictness` e `macro_context` por `age_minutes`/`stale` e manda usar `NO_SIGNAL` (ou setup permitido genuíno) em vez de tipo proibido

#### Scenario: Prompt orienta checagem de stop, alvo e barreiras estruturais
- **WHEN** `decision_v13.txt` é carregado e o `decision_context` traz `stop_distance_points`, `risk_reward` e `take_profit_distance_points`
- **THEN** o prompt instrui comparar o stop com volatilidade (`ATR14`/amplitude) e invalidação natural do setup, estimar a zona do alvo a partir da cotação de referência e `take_profit_distance_points` contra `support`/`resistance` e topos/fundos próximos, preferir `NO_SIGNAL` quando o stop não comporta a volatilidade ou o alvo fica além de barreira próxima (resistência para BUY, suporte para SELL) e mencionar a proximidade do alvo à barreira no `scenario` (aviso principal dentro dos ~140 primeiros caracteres exibidos no painel), sem bloqueio determinístico novo em `risk.py`

#### Scenario: NO_SIGNAL usa schema de quatro chaves sem ordem
- **WHEN** o DECISION não encontra setup adequado nos `allowed_entry_types` e devolve `action: "NO_SIGNAL"` com `entry_type` permitido, `confidence` e `scenario` válidos
- **THEN** a rota responde HTTP 200 `no_signal` com `reason_code: "model_no_signal"` e `decision: null`

### Requirement: Prompts e versões da análise são auditáveis
Cada análise SHALL identificar as versões dos prompts e configurações de modelo utilizadas e associá-las ao resultado registrado sem armazenar segredo do provedor.

#### Scenario: Resultado persistido
- **WHEN** uma análise é concluída ou falha após iniciar
- **THEN** o registro contém identificadores de versão, resultado operacional e estado das etapas sem conter chaves secretas

### Requirement: Contexto macroeconômico é reutilizado fora do caminho online
Com dados técnicos suficientes, o backend SHALL rodar a análise gráfica antes do DECISION e, com contexto macro habilitado, reutilizar o último relatório persistido do mesmo instrumento sem pesquisar nem atualizar cache. Relatório sem `report` ou sem `research.executed` SHALL NOT ser reutilizado. O macro é dado com avaliação, idade e validade como viés/confiança, nunca como entrada, stop ou alvo; a análise gráfica usa só dados técnicos.

#### Scenario: Requisição usa somente relatório estruturado com coleta executada
- **WHEN** o último registro do instrumento é legado (`report` nulo) ou tem `research.executed` falso
- **THEN** o backend o ignora e busca o último relatório reutilizável do mesmo instrumento, sem emitir macro se não houver nenhum

#### Scenario: Contexto atual e snapshot suficiente
- **WHEN** a requisição contém dados técnicos suficientes e existe contexto macro válido para o instrumento
- **THEN** o agente técnico interpreta os dados recebidos e o agente de decisão recebe essa interpretação e a evidência macro persistida com seus horários, versões, avaliação e idade

#### Scenario: Alegação sem confirmação no contexto
- **WHEN** o relatório entregue ao agente de decisão traz alegação marcada como `unverified_rumor`
- **THEN** a decisão a pesa como comentário sem direção e ela não define o viés agregado sozinha

#### Scenario: Leitura de mercado no contexto
- **WHEN** o relatório entregado ao agente de decisão usa cotações de corroboração
- **THEN** elas chegam como contexto de mercado e não como fonte verificada nem como fator de direção

#### Scenario: Contexto macro vencido
- **WHEN** o último relatório persistido do instrumento já passou da sua validade
- **THEN** o relatório continua sendo entregue ao agente de decisão marcado como vencido e com a idade em minutos, sem bloquear a análise por si só

#### Scenario: Requisições sucessivas
- **WHEN** duas requisições do mesmo instrumento chegam enquanto o contexto macro permanece válido
- **THEN** ambas podem reutilizar o contexto salvo, mas cada uma recebe interpretação técnica e decisão específicas para seu próprio snapshot

#### Scenario: Dados técnicos insuficientes
- **WHEN** o snapshot não permite calcular os indicadores exigidos
- **THEN** o backend retorna `no_signal` sem acionar os modelos técnico e de decisão e sem exigir uma nova pesquisa macroeconômica

### Requirement: Revisão cética de posição aberta usa prompt e schema próprios validados fail-closed
Com `position_feedback` no request, o backend SHALL chamar `client.review_position` em vez de `decide`, com prompt `position-feedback-v1` (`PROMPT_VERSIONS["position_feedback"]`) e validador `validate_position_feedback_candidate` fail-closed (`action` em `HOLD`/`CLOSE`, `confidence` e `scenario` 1–240), sem tools nem pesquisa web. Usa `AGENT_DECISION_ENABLED` e recebe `position_metrics` determinísticos.

#### Scenario: Schema e postura do revisor são fechados
- **WHEN** o modelo devolve chave extra, falta `action`/`confidence`/`scenario`, `action` fora de `HOLD`/`CLOSE` (como `BUY`, `SELL` ou `NO_SIGNAL`), `confidence` fora do enum ou `scenario` vazio/maior que 240 caracteres
- **THEN** `validate_position_feedback_candidate` rejeita com `OpenAIApiError` código `invalid_model_output`, `review_position` faz **no máximo 1 retry** de formato com o diagnóstico (máximo 2 chamadas LLM do revisor) e, persistindo erro, propaga `invalid_model_output` para a resposta HTTP 503 sem criar decisão de saída

#### Scenario: Prompt exige ceticismo sem ancoragem nem preços
- **WHEN** o prompt `position-feedback-v1` for carregado
- **THEN** ele instrui revisão cética da posição a partir do preço atual (risco e retorno restantes até SL/TP, estrutura, momentum, saturação, suporte/resistência e `position_metrics` incluindo MFE/MAE e `giveback_from_mfe_points`), proíbe segurar apenas para voltar ao preço de entrada ou por esperança, proíbe fechar por ruído isolado sem deterioração, proíbe propor preços/stops/alvos, abrir, adicionar ou reverter posição, trata `entry_timing` como leitura de entrada nova e não como veto automático de posição boa, e exige `scenario` em português brasileiro

#### Scenario: Modelo do revisor tem cadeia de fallback e flag compartilhada
- **WHEN** `OPENAI_MODEL_POSITION_FEEDBACK` está definido e não vazio, ou está vazio/ausente
- **THEN** `openai_api_model("position_feedback")` usa `OPENAI_MODEL_POSITION_FEEDBACK` quando preenchido (ignorando strings booleanas), senão `OPENAI_MODEL_DECISION` e por fim `OPENAI_MODEL`; se `AGENT_DECISION_ENABLED` for falso a revisão não roda (`decision_agent_disabled`) e `/health` mantém exatamente os três booleanos em `agents`

#### Scenario: Métricas determinísticas de posição são objetivas e auditáveis
- **WHEN** `build_position_metrics` recebe uma requisição com `position_feedback`
- **THEN** calcula `reference_exit_price` (bid para BUY, ask para SELL), `unrealized_points` direcional em pontos (1 ponto = 1,0 preço), `mfe_points` e `mae_points` não negativos sobre candles de `candles` cuja barra M5 se sobrepõe após `opened_at` mais a cotação atual e, quando presente, `forming_candle` com `timestamp <= sent_at` e `timestamp + 5 min > opened_at` (`high`/`low` da barra viva entram nas excursões; `candles_since_open` continua contando só os candles sobrepostos de `candles`), `giveback_from_mfe_points = max(0, mfe - unrealized)`, `stop_buffer_points`, `take_profit_remaining_points`, `remaining_reward_risk_ratio` (quando risco restante > 0), `minutes_open`, `unrealized_profit` e `daily_realized_points`, sem exigir campos ausentes inventados (`null` preservado)

#### Scenario: Contexto da revisão inclui gráfica e macro opcional ponderado por idade
- **WHEN** a revisão roda com análise gráfica e/ou contexto macro persistido habilitados
- **THEN** o revisor recebe `subagent_outputs.technical_interpretation` (quando análise gráfica rodou) e `macro_context` (com `available`, `age_minutes` e `stale`) nas mesmas condições do DECISION, e a evidência macro não decide sozinha `CLOSE` ou `HOLD`

#### Scenario: Versões e estado persistidos refletem a revisão e não entrada
- **WHEN** uma análise de feedback é persistida com resposta `position_feedback`
- **THEN** `versions` inclui componente `position_feedback` com a versão do prompt e `position_feedback_model` com `model_id`, sem `decision`/`decision_model` de entrada, e o repositório local grava `state` `"position_feedback"` com o objeto da revisão na coluna `decision`
