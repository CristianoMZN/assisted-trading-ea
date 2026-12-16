# Spec Delta

## ADDED Requirements

### Requirement: Preferências de análise não incluem limites financeiros
O contrato de análise SHALL receber stop máximo em pontos, custo de ida e volta por contrato, risco-retorno e contratos, sem exigir nem aplicar limites financeiros por operação ou por dia. A perda diária em pontos SHALL permanecer local à boleta.

#### Scenario: Preferências sem limites financeiros
- **WHEN** um snapshot válido contém as preferências de análise e não contém os limites financeiros anteriores
- **THEN** o backend valida e processa o snapshot sem exigir esses limites

#### Scenario: Dados de mercado indisponíveis
- **WHEN** volumes direcionais ou outros campos de mercado não estão disponíveis no terminal
- **THEN** o snapshot os representa como indisponíveis conforme o contrato e não inventa valores

#### Scenario: Alvo de operação
- **WHEN** uma decisão BUY ou SELL possui stop válido a 50 pontos da entrada e a preferência é 1:2
- **THEN** o alvo calculado fica a 100 pontos da entrada na direção de lucro, sujeito às regras do instrumento
