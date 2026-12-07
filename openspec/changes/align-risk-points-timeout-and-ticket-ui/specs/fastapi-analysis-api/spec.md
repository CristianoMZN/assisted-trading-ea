# Spec Delta

## ADDED Requirements

### Requirement: Contrato 1.3 define pontos de mercado sem ambiguidade
O endpoint único `POST /v1/analyze` SHALL aceitar snapshots schema 1.3, nos quais `preferences.max_stop_points` usa pontos de mercado, com 1 ponto igual a 1,0 unidade de preço. As propriedades técnicas `symbol_properties.point`, `tick_size` e `stops_level_points` SHALL manter suas unidades de terminal/broker e não SHALL ser reinterpretadas como pontos de mercado.

#### Scenario: Snapshot 1.3 válido
- **WHEN** um snapshot schema 1.3 envia limite de stop em pontos de mercado e propriedades de preço/tick válidas
- **THEN** o backend valida e processa a requisição pela rota `POST /v1/analyze`, correlacionando a resposta pelo mesmo `request_id`

#### Scenario: Cliente schema 1.2 ou outra versão
- **WHEN** a rota recebe schema 1.2 ou outra versão não suportada
- **THEN** responde HTTP 400 com `unsupported_schema_version` e não interpreta o limite antigo como pontos de mercado

#### Scenario: Propriedades técnicas e unidade de risco
- **WHEN** `point` difere de 1,0 e `tick_size` representa meio ponto de mercado
- **THEN** `max_stop_points` continua representando pontos de mercado, enquanto `stops_level_points` é convertido usando `symbol_properties.point`

#### Scenario: Ferramenta gera snapshot de teste
- **WHEN** o operador gera um snapshot com a ferramenta oficial
- **THEN** o corpo usa schema 1.3 e passa pelo mesmo validador de `POST /v1/analyze`
