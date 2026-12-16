# Spec Delta

## MODIFIED Requirements

### Requirement: Decisão final é validada deterministicamente
Antes de responder ao EA, o backend SHALL derivar o plano de execução a partir de `preferences.stop_distance_points` e `preferences.risk_reward` na cotação de referência, e validar direção, tick size, distância mínima do broker, custo e retorno líquido esperado. Um ponto de mercado equivale a 1,0 unidade de preço; a distância de stop é comparada em pontos de mercado, enquanto `stops_level_points` é convertido usando `symbol_properties.point`. SHALL arredondar a distância efetiva para baixo ao tick (mínimo 1 tick), calcular o alvo como múltiplo inteiro da relação 1:2 ou 1:3 e validar os limites do instrumento. Custos SHALL compor a perda estimada e o retorno líquido esperado SHALL permanecer positivo.

#### Scenario: Sinal passa pelas regras operacionais
- **WHEN** a direção proposta e a distância de stop configurada respeitam as regras de tick/stops level do instrumento
- **THEN** o backend retorna uma boleta coerente com a direção, a relação, a perda estimada e o retorno líquido do plano derivado

#### Scenario: Sinal falha em regra operacional
- **WHEN** qualquer limite ou validação impede a operação
- **THEN** o backend substitui a recomendação por `no_signal` com código de motivo e explicação curta

#### Scenario: Modelo não fornece preços
- **WHEN** o modelo devolve apenas direção, confiança e cenário
- **THEN** o backend deriva entrada, stop e alvo do plano configurado sem depender de preços propostos pelo modelo

#### Scenario: Distância de stop em pontos de mercado com ponto MT5 diferente
- **WHEN** `point=0.001`, `tick_size=0.5` e a distância de stop é 5 pontos de mercado
- **THEN** uma distância de preço de 5,0 é respeitada, desde que entrada, stop e alvo derivados respeitem o tick e o stops level do broker
