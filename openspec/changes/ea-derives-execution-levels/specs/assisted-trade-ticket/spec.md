# Spec Delta

## MODIFIED Requirements

### Requirement: Boleta apresenta a decisão do backend
O EA SHALL receber e apresentar ação (compra, venda ou sem sinal) e execução a mercado. O cliente SHALL poder configurar quantidade, relação risco-retorno 1:2 ou 1:3 e a distância do stop loss em pontos de mercado. O backend decide se há operação e a direção; entrada, stop loss e take profit são derivados pelo EA no momento do envio a partir da cotação viva, da distância de stop e do RR configurados.

#### Scenario: Backend retorna decisão válida com automação desligada
- **WHEN** existe uma resposta atual e válida do backend com compra ou venda e a automação está desligada
- **THEN** o EA exibe símbolo, entrada a mercado, quantidade, stop loss e take profit derivados do stop e do RR configurados, e a relação risco-retorno, sem enviar ordem

#### Scenario: Sem decisão válida
- **WHEN** não há resposta válida e atual para o símbolo configurado
- **THEN** o EA informa sem sinal e não prepara uma ordem acionável

#### Scenario: Backend retorna direção inválida
- **WHEN** a resposta não corresponde à direção esperada ou seus campos essenciais são inválidos
- **THEN** o EA rejeita a boleta e bloqueia o envio

### Requirement: Boleta respeita limites do símbolo e risco configurado
Antes de qualquer envio automático, o EA SHALL derivar entrada, stop loss e take profit da cotação viva e da distância de stop configurada, e validar quantidade contra volume mínimo, máximo e passo do símbolo, preços contra tick size e stops level, distância de stop em pontos de mercado e retorno líquido após o custo configurado. Um ponto de mercado SHALL equivaler a 1,0 unidade de preço; distâncias configuradas e executadas SHALL respeitar incrementos negociáveis do símbolo. Não SHALL exigir limite financeiro por operação.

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
