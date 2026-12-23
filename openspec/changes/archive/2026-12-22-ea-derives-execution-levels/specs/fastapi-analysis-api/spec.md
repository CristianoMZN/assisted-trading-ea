# Spec Delta

## MODIFIED Requirements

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

#### Scenario: Ferramenta gera snapshot de teste
- **WHEN** o operador gera um snapshot com a ferramenta oficial
- **THEN** o corpo usa schema 1.5 e passa pelo mesmo validador de `POST /v1/analyze`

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
