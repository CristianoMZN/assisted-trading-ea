# assisted-trade-ticket Specification

## Purpose

Permite ao cliente configurar quantidade, risco e os tipos de entrada permitidos (à mercado, Limit e/ou Stop) e, com automação ligada ou aplicação manual explícita, enviar as decisões válidas do backend — a mercado ou como ordens pendentes Limit/Stop — sem confirmação por operação quando automática.

## Requirements

### Requirement: Boleta apresenta a decisão do backend
O EA SHALL apresentar direção (`BUY`/`SELL`/`NO_SIGNAL`), `entry_type` (`MARKET`/`LIMIT`/`STOP`) e contexto da decisão do backend, e permitir configurar quantidade, RR 1:2/1:3, `stop_distance_points` e `allowed_entry_types`. O backend escolhe direção e `entry_type` dentro dos permitidos. Em `MARKET` o EA deriva entrada/SL/TP da cotação viva no envio; em `LIMIT`/`STOP` o EA usa `decision.entry_price` como gatilho e deriva SL/TP dele pelo stop e RR configurados.

#### Scenario: Backend retorna decisão válida a mercado com automação desligada
- **WHEN** existe uma resposta atual e válida do backend com compra ou venda `entry_type: "MARKET"` e a automação está desligada
- **THEN** o EA exibe símbolo, entrada a mercado, quantidade, stop loss e take profit derivados da cotação viva, do stop e do RR configurados, e a relação risco-retorno, com botão `APLICAR ANÁLISE`, sem enviar ordem

#### Scenario: Backend retorna ordem pendente Limit ou Stop com automação desligada
- **WHEN** existe resposta atual e válida com `entry_type` `LIMIT` ou `STOP` e `entry_price` positivo alinhado a `tick_size`, habilitado na máscara da boleta, com automação desligada
- **THEN** o painel mostra `BUY LIMIT`/`SELL LIMIT` ou `BUY STOP`/`SELL STOP`, `Gatilho <entry_price> | SL ... | TP ...` derivados do gatilho (não oscilando com a cotação viva), cenário/confiança e botão `COLOCAR ORDEM PENDENTE` enquanto vigente, sem enviar ordem antes do clique

#### Scenario: Sem decisão válida
- **WHEN** não há resposta válida e atual para o símbolo configurado
- **THEN** o EA informa sem sinal e não prepara uma ordem acionável

#### Scenario: Backend retorna direção ou tipo inválido ou fora dos permitidos
- **WHEN** a resposta não corresponde à direção esperada (`BUY`/`SELL`), tem `entry_type` fora de `MARKET`/`LIMIT`/`STOP`, tem `entry_price` não positivo ou fora de `tick_size`, ou tem `entry_type` acionável fora da máscara configurada na boleta
- **THEN** o EA rejeita a boleta, grava motivo de rejeição quando aplicável e bloqueia o envio (nunca executa como mercado)

### Requirement: Boleta respeita limites do símbolo e risco configurado
Antes de enviar entrada manual ou automática, o EA SHALL validar volume (mín/máx/passo do símbolo), preços contra tick size e stops level, distância de stop em pontos de mercado (1 ponto = 1,0 unidade de preço, alinhada ao tick negociável) e retorno líquido após o custo configurado, sem exigir limite financeiro por operação. Em `MARKET` deriva SL/TP da cotação viva; em `LIMIT`/`STOP` exige `PendingTriggerIsValid` para o gatilho contra a cotação viva e deriva SL/TP dele via `ExecutionLevels`.

#### Scenario: Quantidade fora dos limites do símbolo
- **WHEN** a quantidade é inferior, superior ou incompatível com o passo permitido pelo broker
- **THEN** o EA bloqueia o envio e identifica o campo que precisa de ajuste

#### Scenario: Preço ou stop incompatível
- **WHEN** entrada a mercado, stop ou alvo viola precisão ou distância mínima aplicável ao símbolo
- **THEN** o EA bloqueia o envio e mostra quais valores precisam ser corrigidos

#### Scenario: Limite de risco excedido ou não configurado
- **WHEN** a distância de stop configurada não é positiva ou a distância derivada não cabe no instrumento
- **THEN** o EA bloqueia o envio e identifica a configuração ou valor incompatível

#### Scenario: Custo inviabiliza o retorno líquido
- **WHEN** o retorno estimado após o custo de ida e volta informado é zero ou negativo
- **THEN** o EA bloqueia o envio e informa que os custos inviabilizam o retorno esperado

### Requirement: Automação exige ativação explícita e começa desligada
O EA SHALL iniciar a automação conforme variável configurável no código-fonte, ligada por padrão, e SHALL executar decisões válidas sem confirmação individual somente após validações de dados, símbolo e risco. O cliente SHALL poder desligá-la no painel.

#### Scenario: Cliente ativa a automação
- **WHEN** o cliente liga a automação e endpoint, símbolo, quantidade e configurações obrigatórias estão válidos
- **THEN** o EA indica automação ativa e inicia polling

#### Scenario: Inicialização automática habilitada
- **WHEN** a variável está ligada e a inicialização e validações necessárias são bem-sucedidas
- **THEN** o EA inicia a consulta ao backend sem aguardar ativação manual

#### Scenario: Primeira instalação
- **WHEN** não existe estado diário anterior porque é a primeira instalação
- **THEN** o EA mantém automação e execução bloqueadas até o operador conferir o histórico no terminal e confirmar explicitamente essa conferência

#### Scenario: Histórico inicial confirmado
- **WHEN** o operador confirma a conferência e a apuração, persistência e demais travas são validadas
- **THEN** o EA cria o estado inicial e permite ativar a automação conforme a configuração

#### Scenario: Automação está desligada
- **WHEN** a automação está desligada
- **THEN** o EA não envia ordens automaticamente, mesmo que exista recomendação válida

#### Scenario: Existe posição aberta no símbolo
- **WHEN** há posição ou ordem ativa no símbolo configurado, independentemente de origem, e o Feedback de posição está desligado (padrão), ou existe ordem ativa no símbolo
- **THEN** o EA suspende polling e não envia nova ordem até cessar a exposição (ou até cessar a ordem ativa quando a posição única for revisável com feedback ligado)

#### Scenario: Posição única aberta com Feedback de posição ligado
- **WHEN** há exatamente uma posição aberta no símbolo configurado, nenhuma ordem ativa, Feedback de posição ligado e demais travas elegíveis
- **THEN** o EA pode consultar a revisão de posição no polling conforme o modo de automação, sem nunca enviar nova ordem de entrada

#### Scenario: Posição encerra com automação ativa
- **WHEN** não há mais posição ou ordem ativa, o fechamento foi identificado e apurado com segurança e a automação continua ativa
- **THEN** o EA retoma o polling no próximo intervalo configurado, desde que não haja outra trava ativa

#### Scenario: Execução parcial confirmada
- **WHEN** uma ordem da interface é parcialmente executada e a posição e suas proteções são confirmadas
- **THEN** o EA acompanha o volume efetivamente aberto, não tenta completar o volume automaticamente e mantém o polling pausado enquanto houver exposição (salvo revisão de Feedback de posição habilitada, que apenas revisa/sai e nunca completa volume)

#### Scenario: Execução ou intervenção incerta
- **WHEN** a execução é ambígua, SL/TP não são confirmados ou uma intervenção externa não pode ser apurada com segurança
- **THEN** o EA bloqueia novas operações e solicita conferência, sem fechar a posição nem remover suas proteções

#### Scenario: Cliente desliga a automação
- **WHEN** o cliente desliga a automação pelo painel
- **THEN** o EA cancela polling futuro e não envia novas ordens automáticas, preservando stops e alvos de posições existentes e mantendo ordens pendentes já colocadas no broker (sem cancelá-las automaticamente)

#### Scenario: Conta do terminal não permite a operação
- **WHEN** negociação algorítmica ou negociação para o símbolo ou conta está desabilitada
- **THEN** o EA não tenta enviar a ordem e informa a condição impeditiva

#### Scenario: Servidor rejeita ou não conclui a ordem
- **WHEN** `OrderSend` falha, o servidor rejeita a solicitação ou a transação não é concluída
- **THEN** o EA apresenta o resultado real e não repete automaticamente uma solicitação ambígua

### Requirement: Registro contém decisão automática e resultado real
O sistema SHALL registrar snapshot enviado, resposta recebida, parâmetros usados, decisão automática e resultado efetivo da ordem, sem credenciais.

#### Scenario: Snapshot registrado antes da consulta
- **WHEN** a captura monta um snapshot completo para análise manual ou automática
- **THEN** o EA registra o corpo completo com seu request_id antes de enviá-lo, inclusive se a resposta posterior for `no_signal` ou um erro

#### Scenario: Falha no registro do snapshot
- **WHEN** o EA não consegue registrar o snapshot antes da consulta
- **THEN** ele interrompe a consulta, bloqueia novas operações e informa a falha

#### Scenario: Ordem aceita, rejeitada ou parcialmente executada
- **WHEN** o servidor reporta o resultado da solicitação ou a transação da ordem
- **THEN** o registro relaciona o resultado e os identificadores retornados à decisão automática e ao snapshot associado

#### Scenario: Registro não pode ser concluído
- **WHEN** ocorre falha ao persistir registro ou resultado de execução
- **THEN** o EA informa a falha e não a apresenta como registro concluído

### Requirement: Limite diário protege as operações deste EA
O EA SHALL apurar localmente o resultado líquido em pontos-contrato de mercado de operações fechadas gerenciadas no símbolo e dia do servidor e comparar com o limite diário positivo configurado. Um ponto SHALL equivaler a 1,0 unidade de preço; frações SHALL seguir incrementos negociáveis do símbolo (0,5 ponto para o instrumento configurado). Para cada fechamento identificável, SHALL usar o preço médio ponderado pelo volume efetivamente executado da ordem de entrada e multiplicar a diferença direcional em pontos pelo volume fechado. Saídas parciais preservam a média da posição restante. O EA não SHALL reconciliar automaticamente aumentos externos ou reversões; se o resultado não puder ser apurado com segurança, SHALL bloquear novas operações. Ganhos compensam perdas; posições abertas e custos monetários não integram este cálculo.

#### Scenario: Fechamento parcial após execução em parcelas
- **WHEN** uma compra é executada em parcelas de um contrato a 100 e um contrato a 110 e depois fecha um contrato a 105, com ponto de mercado igual a 1
- **THEN** o resultado realizado é zero pontos-contrato e o contrato restante mantém preço médio 105

#### Scenario: Fechamento de meio ponto
- **WHEN** um contrato fecha com diferença direcional de 0,5 ponto de mercado
- **THEN** o resultado realizado é 0,5 ponto-contrato

#### Scenario: Fechamento identificável
- **WHEN** uma posição gerenciada fecha por stop, alvo ou ação manual e seu resultado pode ser apurado com segurança
- **THEN** o EA registra o resultado realizado e avalia o limite diário antes de retomar o polling

#### Scenario: Limite diário atingido
- **WHEN** o resultado acumulado alcança ou ultrapassa a perda diária em pontos-contrato
- **THEN** o EA desliga a automação e informa o motivo sem fechar posições existentes nem remover SL/TP, e cancela por `TRADE_ACTION_REMOVE` somente ordens pendentes com `ORDER_SYMBOL` igual ao símbolo configurado e `ORDER_MAGIC` igual a `InpMagicNumber` dos tipos Buy Limit, Sell Limit, Buy Stop ou Sell Stop (nunca tocando em ordens manuais ou de outro Magic); falha/ambiguidade na remoção seta `g_execution_blocked = true`, mantém a trava diária e orienta cancelamento manual no MT5

#### Scenario: Operações de outros sistemas
- **WHEN** existem operações que não pertencem a este EA ou símbolo
- **THEN** elas não alteram o cálculo nem são fechadas por essa trava

#### Scenario: Início de novo dia de operação
- **WHEN** começa um novo dia do servidor
- **THEN** a apuração recomeça em zero e a automação não é religada automaticamente pela virada do dia

#### Scenario: Reativação manual após bloqueio
- **WHEN** o usuário reativa a automação após a trava e as demais validações são atendidas
- **THEN** a boleta passa a contar a partir do resultado acumulado no momento da reativação, sem disparar novamente pelo mesmo prejuízo

#### Scenario: Histórico necessário indisponível
- **WHEN** o EA não consegue apurar o resultado das operações fechadas necessárias
- **THEN** mantém a automação desligada e informa a indisponibilidade

### Requirement: Cliente aplica manualmente uma recomendação vigente
Com a automação desligada, o EA SHALL permitir que o cliente aplique explicitamente uma recomendação acionável, válida, habilitada nos tipos da boleta e correspondente ao símbolo atual, usando a quantidade e os limites de risco configurados no terminal, por meio do botão **APLICAR ANÁLISE** (para `MARKET`) ou **COLOCAR ORDEM PENDENTE** (para `LIMIT`/`STOP`) na aba **Início** da boleta.

#### Scenario: Aplicar recomendação válida
- **WHEN** o cliente aciona o botão de aplicação vigente (`APLICAR ANÁLISE` ou `COLOCAR ORDEM PENDENTE`) para uma recomendação ainda vigente e válida com `entry_type` habilitado na máscara da boleta, com automação desligada e sem posição ou ordem ativa no símbolo
- **THEN** o EA executa as validações de volume, risco, preços/gatilho, permissão de negociação e bloqueios e envia a ordem a mercado (`TRADE_ACTION_DEAL` para `MARKET`) ou pendente (`TRADE_ACTION_PENDING` para `LIMIT`/`STOP`) somente se todas forem aprovadas

#### Scenario: Recomendação sem sinal, vencida ou inválida
- **WHEN** o cliente tenta aplicar uma recomendação que não é acionável, está vencida, foi rejeitada na validação ou não corresponde ao símbolo atual
- **THEN** o EA não envia a ordem e apresenta o motivo do bloqueio

#### Scenario: Posição/ordem ativa ou automação ligada
- **WHEN** o cliente tenta aplicar uma recomendação de entrada com posição ou ordem ativa no símbolo, com Feedback de posição desligado ou com a automação ligada
- **THEN** o EA não envia a ordem e informa que a aplicação manual está indisponível nesse estado

#### Scenario: Resultado da aplicação manual
- **WHEN** uma ordem manual é enviada, rejeitada ou tem resultado ambíguo
- **THEN** o EA registra a resposta do backend, a recomendação aplicada, os parâmetros efetivos e o resultado real da execução associados ao mesmo `request_id`, sem registrar rejeição ou ambiguidade como ordem executada

### Requirement: Feedback de posição revisa posição aberta com postura cética e travas próprias
O EA SHALL oferecer **Feedback de posição** na aba **Configurações** (botão `POSITION_FEEDBACK`, padrão `InpPositionFeedbackEnabled=false`, estado em memória). Com feedback ligado, exatamente uma posição no símbolo e nenhuma ordem ativa nele, além das demais travas elegíveis, o EA SHALL enviar a `POST /v1/analyze` o snapshot com `position_feedback` (sem enviar o limite diário) e tratar `HOLD`/`CLOSE` ou `no_signal`. O feedback SHALL NOT abrir, adicionar, fazer martingale nem reverter posição.

#### Scenario: Feedback desligado preserva a trava atual
- **WHEN** existe posição aberta no símbolo e o Feedback de posição está desligado
- **THEN** o polling automático pausa e a análise manual fica indisponível, sem consulta nem ordem

#### Scenario: Ordem ativa ou múltiplas posições pausam o feedback
- **WHEN** existe ordem ativa/pendente no símbolo ou há mais de uma posição aberta no símbolo (conta hedging)
- **THEN** o EA não envia consulta de feedback e informa o motivo no status, mantendo a posição e suas proteções

#### Scenario: HOLD mantém posição e SL/TP
- **WHEN** a revisão retorna `status: "position_feedback"` com `action: "HOLD"` válido e correspondente à posição revisada
- **THEN** o EA exibe manutenção com cenário e confiança, não envia ordem e preserva integralmente SL/TP atuais

#### Scenario: CLOSE automático somente com automação ligada e revalidações
- **WHEN** a revisão retorna `CLOSE` válido, a automação e o feedback estão ligados e a posição única ainda existe com o mesmo `POSITION_IDENTIFIER` e direção revisada, sem ordens ativas e com resposta vigente
- **THEN** o EA adquire o lock de execução, revalida a trava diária e o histórico, grava o evento `close_requested` na auditoria local (exigindo sucesso da gravação) e envia ordem de saída a mercado (`TRADE_ACTION_DEAL` com `request.position` igual ao `POSITION_TICKET` atual, volume igual a `POSITION_VOLUME` relido, tipo oposto à posição e cotação viva bid/ask), sem anexar novos SL/TP na ordem de fechamento

#### Scenario: CLOSE manual exige confirmação por botão
- **WHEN** a revisão retorna `CLOSE` válido com a automação desligada
- **THEN** o EA apenas exibe a recomendação e habilita o botão `FECHAR POSIÇÃO` enquanto a resposta estiver vigente; só após clique explícito do operador e revalidação das mesmas condições (incluindo automação ainda desligada e mesma posição/direção) envia a saída a mercado

#### Scenario: Posição identificada na resposta e nunca confundida com entrada
- **WHEN** chega resposta para uma requisição enviada em modo feedback
- **THEN** o EA só aceita `status: "no_signal"` (sem ordem) ou `status: "position_feedback"` cujo `position_id` string e `direction` coincidam exatamente com os da posição revisada; rejeita `status: "actionable"` nesse modo e rejeita `status: "position_feedback"` fora de um pedido de feedback, mantendo `analysis.actionable = false` em resultados de feedback

#### Scenario: Falhas, expiração e dados parciais nunca fecham posição
- **WHEN** a revisão retorna `no_signal` (incluindo `insufficient_market_data` por menos de 5 candles ou análise parcial de 5–19 candles, `stale_market_snapshot`, `decision_agent_disabled`, `quote_unavailable` por mercado fechado/sem `current_quote`, `off_tick` ou `invalid_prices`), erro HTTP, timeout, falha de transporte, JSON inválido, fontes vencidas ou resposta vencida/divergente
- **THEN** o EA não fecha posição, não remove nem altera SL/TP e exibe o motivo no painel; se a posição tiver encerrado por SL/TP ou ação manual durante/após a consulta, o resultado de feedback é descartado

#### Scenario: Fechamento ambíguo não é repetido
- **WHEN** o envio do fechamento falha de forma ambígua (`OrderSend` falso, `TIMEOUT`, `PLACED` ou `CONNECTION`)
- **THEN** o EA bloqueia novas operações (`g_execution_blocked`), desliga a automação, registra auditoria e informa conferência da posição no terminal, sem repetir o fechamento automaticamente; confirmação real de encerramento ou saída parcial ocorre por `OnTradeTransaction` em ramo separado do de entrada

#### Scenario: Limite diário nunca fecha posição nem deixa feedback automático ligado
- **WHEN** o limite de perda diária é atingido enquanto há posição aberta
- **THEN** o EA desliga a automação e suspende consultas e botões de ação da boleta sem fechar a posição nem remover seus SL/TP

#### Scenario: Alternar botão não tem efeitos colaterais operacionais
- **WHEN** o operador clica no botão Feedback de posição em Configurações
- **THEN** apenas a opção em memória muda, a análise atual é invalidada e o estado é registrado em log, sem confirmar histórico, sem alterar a automação e sem consultar backend ou enviar ordem

### Requirement: Boleta executa ordens pendentes Limit e Stop sem conversão nem deslocamento de gatilho
O EA SHALL enviar `LIMIT`/`STOP` só por `TRADE_ACTION_PENDING` (Buy/Sell Limit ou Buy/Sell Stop, nunca Stop Limit) com `ORDER_FILLING_RETURN`, gatilho `entry_price` revalidado na cotação viva, SL/TP do gatilho anexados e `OrderCheck` antes de `OrderSend`. `type_time` segue `SYMBOL_EXPIRATION_MODE`: `ORDER_TIME_SPECIFIED` -> `ORDER_TIME_DAY` -> `ORDER_TIME_GTC`. O EA SHALL NOT mover o gatilho nem converter pendente inválida em ordem a mercado.

#### Scenario: Pendente válida colocada no broker
- **WHEN** `ValidateAndSendPendingOrder` passa nas validações locais e `OrderCheck` e `OrderSend` retornam `TRADE_RETCODE_PLACED` com `result.order > 0`, a ordem está ativa no terminal e `result.deal == 0`
- **THEN** o EA grava `pending_order_placed`/`manual_pending_order_placed` com gatilho, SL/TP e expiração (salvando valores antes de zerar `g_analysis`), libera o lock de execução, mantém `g_execution_pending = false` e `g_manual_execution_pending = false`, consome a recomendação e mostra status de ordem pendente colocada

#### Scenario: Pendente respeita lados de referência e distância mínima
- **WHEN** `PendingTriggerIsValid` valida o `order_price` contra `bid`/`ask` e `min_distance = stops_level * SYMBOL_POINT`
- **THEN** exige `> 0` e no tick, com Buy Limit `< ask` (`ask - price >= min_distance`), Sell Limit `> bid` (`price - bid >= min_distance`), Buy Stop `> ask` (`price - ask >= min_distance`) e Sell Stop `< bid` (`bid - price >= min_distance`)

#### Scenario: Preço vivo cruzou gatilho ou entrou em stops level
- **WHEN** `order_price` de `entry_price` não passa em `PendingTriggerIsValid` frente ao `bid`/`ask` vivo e ao `stops_level` (mercado já ultrapassou o gatilho ou está mais perto que a distância mínima), ou `OrderCheck` rejeita
- **THEN** o EA não chama `OrderSend` (ou não prossegue após rejeição) e informa no status o motivo pedindo nova análise, sem alterar `entry_price` e sem enviar ordem a mercado

#### Scenario: Validade da ordem na bolsa difere da validade da análise
- **WHEN** uma ordem pendente é colocada com sucesso antes de `analysis.expires_at`
- **THEN** `analysis.expires_at` apenas limitava o envio; a ordem permanece ativa no servidor do broker até `ORDER_TIME_EXPIRATION` (padrão 15 min via `InpPendingOrderExpirationMinutes` quando `SYMBOL_EXPIRATION_SPECIFIED` existe) ou validade de dia/GTC do fallback, disparo ou cancelamento

#### Scenario: Pendente ativa pausa polling e botões e expiração retoma
- **WHEN** há ordem pendente ativa no símbolo sem posição aberta
- **THEN** polling de entrada, análise manual de entrada e feedback ficam pausados, os botões manuais ficam desabilitados com rótulo `ORDEM PENDENTE ATIVA`, `POLL` e `POSITION` exibem o resumo da pendente lido do terminal; quando a ordem expira ou é cancelada sem abrir posição, o polling automático pode retomar no próximo timer conforme as demais travas

#### Scenario: Envio de pendente com resultado ambíguo
- **WHEN** `OrderSend` de uma pendente retorna falso, `TIMEOUT`, `CONNECTION` ou `PLACED` sem confirmação de ticket ativo
- **THEN** o EA seta `g_execution_blocked = true`, desliga `g_automation_enabled` (`PanelSetAutomation(false)`), registra `manual_order_ambiguous`/`order_result_ambiguous`, retém estado de lock para conferência e não repete a ordem automaticamente

#### Scenario: Pendente dispara depois de a recomendação ter expirado
- **WHEN** uma pendente colocada pelo EA dispara minutos depois (já sem `g_analysis` válida) e chega transação com `DEAL_ENTRY_IN` do `InpMagicNumber` no símbolo
- **THEN** `OnTradeTransaction` localiza a posição por `DEAL_POSITION_ID`, exige `POSITION_SL`/`POSITION_TP` positivos e (com `HistoryOrderSelect` + `HistoryOrderGetDouble` disponível) iguais a `ORDER_SL`/`ORDER_TP` da ordem dentro de 1 tick: em sucesso grava `pending_order_filled`; em falta/divergência grava `protection_missing`, seta `g_execution_blocked = true` e desliga a automação sem fechar a posição. A varredura `ManagedPositionProtectionMissing` mantém essa proteção independente de `g_analysis`

#### Scenario: Mudança de tipos ou remoção do EA não cancela pendentes
- **WHEN** o operador desliga a automação, altera os botões de tipos permitidos ou remove/recompila o EA com pendentes já colocadas no broker
- **THEN** nenhuma chamada `TRADE_ACTION_REMOVE` é feita por essas ações; as pendentes permanecem no servidor com SL/TP e validade até disparar, expirar ou ser canceladas manualmente. Ao iniciar o EA com ordem ativa/pendente pré-existente no símbolo, `OnInit` seta `g_execution_blocked = true` para conferência (sem impedir `UpdateDailyRisk` de cancelar pendentes do EA se o limite diário já estiver ativo)
