# Spec Delta

## MODIFIED Requirements

### Requirement: Backend é a única camada de análise e decisão
O EA SHALL enviar dados locais ao endpoint configurado e SHALL apresentar a análise e decisão recebidas sem calcular direção ou substituir resposta ausente por análise própria. Para o fluxo online atual, o backend SHALL combinar indicadores determinísticos e interpretação técnica do snapshot antes de solicitar ao agente DECISION a decisão final. Pesquisa macroeconômica, notícias e mercados de previsão não fazem parte deste fluxo.

#### Scenario: Backend devolve uma decisão válida
- **WHEN** o EA recebe uma resposta atual e compatível com o contrato
- **THEN** apresenta separadamente a evidência técnica e a direção decidida pelo backend, junto do plano executável (entrada, stop loss e take profit) derivado pelo EA da cotação viva, do stop configurado e do RR

#### Scenario: Backend não encontra mercado de previsão pertinente
- **WHEN** o backend não dispõe de mercado de previsão pertinente, que está fora do fluxo desta mudança
- **THEN** o backend não inventa probabilidade nem condiciona a análise técnica à pesquisa macroeconômica

#### Scenario: Serviço indisponível ou resposta inválida
- **WHEN** a consulta falha, excede timeout, ou a resposta está ausente, vencida ou incompatível
- **THEN** o painel informa a falha e fica sem sinal; não reutiliza decisão anterior como atual
