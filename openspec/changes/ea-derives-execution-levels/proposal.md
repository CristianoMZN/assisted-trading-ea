# Proposal

## Why

Em mercados ativos, a ordem quase nunca passa: o backend devolve stop e alvo ancorados na cotação do snapshot, e o EA compara esses preços absolutos com a cotação viva no instante do envio. A tolerância é de um tick, então qualquer deslocamento de meio ponto entre o round-trip do DECISION e o `OrderSend` reprova a ordem (`Execution.mqh` rejeitava com "Cotação de mercado mudou" e, quando o preço já passara do alvo, com "Stop/alvo incompatível"). O modelo vigente ainda exigia que o modelo propusesse entrada e stop, e o backend derivava o alvo — uma cadeia de preços que se tornou obsoleta entre captura e execução.

## What Changes

- **BREAKING** Criar o contrato 1.5: a resposta `actionable` traz apenas a direção (`BUY`/`SELL`) e o contexto; `stop_loss`/`take_profit` saem da resposta. `preferences.max_stop_points` é substituído por `preferences.stop_distance_points` (distância da entrada até o SL que o EA aplicará).
- O EA deriva entrada, stop loss e take profit no momento do envio: entrada = cotação viva (ask na compra, bid na venda), SL = entrada ∓ distância de stop arredondada para baixo ao tick (mínimo 1 tick), TP = entrada ± RR × distância. Todos os níveis são revalidados contra tick, stops level (medido do lado de fechamento), custos e retorno líquido; `OrderCheck` é o árbitro final.
- O schema do modelo DECISION reduz para `action`, `confidence` e `scenario` (prompt `market-decision-v9` ciente da distância de stop configurada); o backend valida o plano derivado na cotação de referência e remove os códigos `entry_price_mismatch`, `invalid_price_order`, `max_stop_exceeded` e `risk_reward_mismatch`.
- A boleta ganha o campo "Stop Loss (pontos)" (padrão 10), substituindo "Stop máximo (pontos)"; o painel passa a exibir o plano executável derivado da cotação atual, com o drift em relação ao preço da análise.
- A auditoria registra os níveis efetivos e o drift; a verificação pós-trade de proteção SL/TP passa a comparar a posição real com os níveis efetivos enviados.

## Capabilities

### New Capabilities

### Modified Capabilities
- `assisted-trade-ticket`: define que a boleta recebe apenas a direção e deriva os níveis da cotação viva com o stop configurado.
- `fastapi-analysis-api`: define o contrato 1.5, `stop_distance_points` e a resposta sem preços de execução.
- `multi-agent-market-analysis`: define a validação determinística do plano derivado (distância configurada + RR) em vez de preços propostos.
- `mql5-ea-panel`: define o campo Stop Loss, o plano executável exibido e os defaults.
- `market-context-analysis`: define que o backend decide a direção e o EA deriva o plano executável.

## Impact

Afeta `scripts/backend_contract.py`, `backend/main.py`, `backend/risk.py`, `backend/openrouter.py`, `backend/prompts.py`, `backend/config.py`, o prompt do DECISION, geradores de snapshot, exemplos e documentação do contrato; fontes MQL5 de captura, execução, cliente HTTP, painel e configuração (novo `ExecutionLevelMath.mqh`); testes Python e estáticos MQL5 (novo `test_execution_level_math.py`). A API mantém somente `GET /health` e `POST /v1/analyze`. Backend e EA sobem juntos para 1.5; clientes 1.4 são rejeitados. A compilação e validação final do EA continuam dependendo do MetaEditor/MT5 do usuário.
