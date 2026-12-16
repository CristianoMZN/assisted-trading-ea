# Spec Delta

## MODIFIED Requirements

### Requirement: Boleta respeita limites do símbolo e risco configurado
Antes de qualquer envio automático, o EA SHALL validar quantidade contra volume mínimo, máximo e passo do símbolo, preços contra tick size e stops level, stop máximo em pontos de mercado e retorno líquido após o custo configurado. Um ponto de mercado SHALL equivaler a 1,0 unidade de preço; distâncias configuradas e executadas SHALL respeitar incrementos negociáveis do símbolo. Não SHALL exigir limite financeiro por operação.

#### Scenario: Quantidade fora dos limites do símbolo
- **WHEN** a quantidade é inferior, superior ou incompatível com o passo permitido pelo broker
- **THEN** o EA bloqueia o envio e identifica o campo que precisa de ajuste

#### Scenario: Preço ou stop incompatível
- **WHEN** entrada a mercado, stop ou alvo viola precisão ou distância mínima aplicável ao símbolo
- **THEN** o EA bloqueia o envio e mostra quais valores precisam ser corrigidos

#### Scenario: Limite de risco excedido ou não configurado
- **WHEN** o stop excede o máximo configurado em pontos de mercado ou o máximo não é positivo
- **THEN** o EA bloqueia o envio e identifica a configuração ou valor incompatível

#### Scenario: Custo inviabiliza o retorno líquido
- **WHEN** o retorno estimado após o custo de ida e volta informado é zero ou negativo
- **THEN** o EA bloqueia o envio e informa que os custos inviabilizam o retorno esperado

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
- **THEN** o EA desliga a automação e informa o motivo sem fechar posições existentes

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
