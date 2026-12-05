# Spec Delta

## MODIFIED Requirements

### Requirement: Boleta respeita limites do símbolo e risco configurado
Antes de qualquer envio automático, o EA SHALL validar quantidade contra volume mínimo, máximo e passo do símbolo, preços contra tick size e stops level, stop máximo em pontos e retorno líquido após o custo configurado. Não SHALL exigir limite financeiro por operação.

#### Scenario: Quantidade fora dos limites do símbolo
- **WHEN** a quantidade é inferior, superior ou incompatível com o passo permitido pelo broker
- **THEN** o EA bloqueia o envio e identifica o campo que precisa de ajuste

#### Scenario: Preço ou stop incompatível
- **WHEN** entrada a mercado, stop ou alvo viola precisão ou distância mínima aplicável ao símbolo
- **THEN** o EA bloqueia o envio e mostra quais valores precisam ser corrigidos

#### Scenario: Limite de risco excedido ou não configurado
- **WHEN** o stop excede o máximo configurado ou o máximo não é positivo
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
- **WHEN** há posição ou ordem ativa no símbolo configurado, independentemente de origem
- **THEN** o EA suspende polling e não envia nova ordem até cessar a exposição

#### Scenario: Posição encerra com automação ativa
- **WHEN** não há mais posição ou ordem ativa e a automação continua ativa
- **THEN** o EA retoma o polling no próximo intervalo configurado

#### Scenario: Cliente desliga a automação
- **WHEN** o cliente desliga a automação pelo painel
- **THEN** o EA cancela polling futuro e não envia novas ordens automáticas, preservando stops e alvos existentes

#### Scenario: Conta do terminal não permite a operação
- **WHEN** negociação algorítmica ou negociação para o símbolo ou conta está desabilitada
- **THEN** o EA não tenta enviar a ordem e informa a condição impeditiva

#### Scenario: Servidor rejeita ou não conclui a ordem
- **WHEN** `OrderSend` falha, o servidor rejeita a solicitação ou a transação não é concluída
- **THEN** o EA apresenta o resultado real e não repete automaticamente uma solicitação ambígua

### Requirement: Limite diário protege as operações deste EA
O EA SHALL apurar localmente o resultado líquido em pontos-contrato de operações fechadas gerenciadas no símbolo e dia do servidor e comparar com o limite diário positivo configurado. Para cada fechamento, SHALL usar o preço médio ponderado pelo volume da posição aberta, multiplicando a diferença direcional em pontos pelo volume fechado. Entradas adicionais atualizam a média; saídas parciais preservam a média da posição restante; reversões fecham o volume anterior e abrem o excedente no preço da reversão. Ganhos compensam perdas; posições abertas e custos monetários não integram esse cálculo.

#### Scenario: Fechamento parcial após múltiplas entradas
- **WHEN** compra um contrato a 100 e outro a 110 e vende um contrato a 105, com ponto igual a 1
- **THEN** o resultado realizado é zero pontos-contrato e o contrato restante mantém preço médio 105

#### Scenario: Limite diário atingido
- **WHEN** o resultado acumulado alcança ou ultrapassa a perda diária em pontos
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
