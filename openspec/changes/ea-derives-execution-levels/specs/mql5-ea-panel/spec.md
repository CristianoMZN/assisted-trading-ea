# Spec Delta

## MODIFIED Requirements

### Requirement: EA apresenta painel de análise e boleta
O EA SHALL apresentar símbolo negociável, timeframe M5, duração configurada da janela de dados (24 a 168 horas inteiras, com padrão de 24 horas), direção recebida (compra, venda ou sem sinal), cenário, horário, confiança, relação risco-retorno e estado da conexão/resposta. O painel SHALL organizar recomendação, estado operacional e configurações em áreas visualmente distintas e SHALL destacar a decisão e os níveis de preço.

#### Scenario: Análise disponível
- **WHEN** uma resposta válida é recebida para o símbolo configurado
- **THEN** o painel apresenta a decisão e o plano executável (entrada pela cotação atual, stop loss e take profit derivados do stop e do RR configurados) com os campos de evidência e horário retornados, em uma área de recomendação claramente identificada

#### Scenario: Nenhuma análise válida
- **WHEN** ainda não existe análise válida para a configuração atual
- **THEN** o painel mostra sem sinal e não reaproveita direção ou boleta anterior como atual

#### Scenario: Resposta sem sinal ou falha operacional
- **WHEN** o backend retorna `no_signal` ou a consulta falha
- **THEN** o painel exibe o motivo da ausência de oportunidade ou o erro de serviço em estado distinto, sem apresentá-lo como recomendação

### Requirement: Painel configura preferências de risco e custo
O painel SHALL permitir configurar relação risco-retorno 1:2 ou 1:3, distância do stop loss em pontos, custo estimado de ida e volta por contrato, contratos e limite de perda diária local em pontos. Não SHALL exigir limites financeiros diários ou por operação.

#### Scenario: Preferências válidas
- **WHEN** o operador define valores válidos para os parâmetros
- **THEN** o painel apresenta as configurações e o EA envia apenas as preferências de análise ao backend

#### Scenario: Preferência ausente ou inválida
- **WHEN** um valor obrigatório está ausente, fora do intervalo permitido ou não representa configuração válida
- **THEN** o painel identifica o campo e impede a ativação da automação

### Requirement: Boleta inicia com os valores operacionais definidos
Na ausência de edição pelo operador, o EA SHALL iniciar com timeout HTTP de 30.000 ms, stop loss de 10 pontos de mercado, custo de ida e volta de 6 por contrato, limite diário de 15 pontos-contrato, 1 contrato e polling de 2 minutos.

#### Scenario: Configuração padrão carregada
- **WHEN** o EA inicia sem alterações dos campos pelo operador
- **THEN** o painel apresenta timeout 30 s, stop 10 pontos, custo 6, limite diário 15 pontos-contrato, 1 contrato e polling 2 min

#### Scenario: Operador altera configuração
- **WHEN** o operador define valores válidos nas propriedades ou no painel
- **THEN** os valores efetivos substituem os padrões e são usados na captura, validação de risco e polling correspondentes
