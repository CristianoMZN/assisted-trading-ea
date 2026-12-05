# Spec Delta

## MODIFIED Requirements

### Requirement: Decisão final é validada deterministicamente
Antes de responder ao EA, o backend SHALL validar direção, preços, tick size, limite máximo de stop, custo e retorno líquido esperado. SHALL calcular o alvo a partir da distância efetiva entrada-stop e da relação 1:2 ou 1:3, com tolerância de um tick, e validar os limites do instrumento. Custos SHALL compor a perda estimada e o retorno líquido esperado SHALL permanecer positivo.

#### Scenario: Sinal passa pelas regras operacionais
- **WHEN** a direção e stop propostos respeitam as preferências e regras do instrumento e o alvo calculado é válido
- **THEN** o backend retorna uma boleta coerente com os preços, relação e perda estimada

#### Scenario: Sinal falha em regra operacional
- **WHEN** qualquer limite ou validação impede a operação
- **THEN** o backend substitui a recomendação por `no_signal` com código de motivo e explicação curta

#### Scenario: Modelo fornece alvo divergente
- **WHEN** o modelo fornece um alvo incompatível com a relação selecionada
- **THEN** o alvo da resposta é calculado pelo backend a partir do stop válido e não depende do alvo proposto pelo modelo
