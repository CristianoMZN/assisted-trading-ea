# Spec Delta

## MODIFIED Requirements

### Requirement: Decisão final é validada deterministicamente
Antes de responder ao EA, o backend SHALL validar direção, preços, tick size, limite máximo de stop em pontos de mercado, custo e retorno líquido esperado. Um ponto de mercado equivale a 1,0 unidade de preço; o limite é comparado com a distância de preço, enquanto `stops_level_points` é convertido usando `symbol_properties.point`. SHALL calcular o alvo a partir da distância efetiva entrada-stop e da relação 1:2 ou 1:3, com tolerância de um tick, e validar os limites do instrumento. Custos SHALL compor a perda estimada e o retorno líquido esperado SHALL permanecer positivo.

#### Scenario: Sinal passa pelas regras operacionais
- **WHEN** a direção e stop propostos respeitam o máximo em pontos de mercado e as regras de tick/stops level do instrumento
- **THEN** o backend retorna uma boleta coerente com preços, relação e perda estimada

#### Scenario: Sinal falha em regra operacional
- **WHEN** qualquer limite ou validação impede a operação
- **THEN** o backend substitui a recomendação por `no_signal` com código de motivo e explicação curta

#### Scenario: Modelo fornece alvo divergente
- **WHEN** o modelo fornece um alvo incompatível com a relação risco-retorno selecionada
- **THEN** o alvo da resposta é calculado pelo backend a partir do stop válido e não depende do alvo proposto pelo modelo

#### Scenario: Stop máximo em pontos de mercado com ponto MT5 diferente
- **WHEN** `point=0.001`, `tick_size=0.5` e o limite é 5 pontos de mercado
- **THEN** uma distância de preço de 5,0 respeita o limite de 5 pontos, desde que entrada, stop e alvo respeitem o tick e o stops level do broker
