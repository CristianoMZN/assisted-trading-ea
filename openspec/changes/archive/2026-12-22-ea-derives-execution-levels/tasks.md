# Tasks

## 1. Contrato 1.5 e backend

- [x] 1.1 Atualizar `backend/config.py` para `CONTRACT_VERSION = "1.5"`; reescrever `backend/risk.py` para derivar e validar o plano com `preferences.stop_distance_points` e `preferences.risk_reward` na cotação de referência (arredondamento ao tick, stops level, custos, retorno líquido), sem preços propostos; verificar `tests/test_risk.py`.
- [x] 1.2 Reduzir `DECISION_SCHEMA` para `action`/`confidence`/`scenario` em `backend/openrouter.py`, criar `backend/prompts/decision_v9.txt`, registrar em `backend/prompts.py` e atualizar o log final em `backend/main.py`; verificar `tests/test_openrouter.py` e `tests/test_analysis_api.py`.
- [x] 1.3 Atualizar `scripts/backend_contract.py` (versão, `stop_distance_points`, nova `decision`), os exemplos em `contracts/examples/`, `scripts/hopscotch_snapshot.py` e `backend/hoppscotch-wdo-pre-request.js`; verificar `tests/test_backend_contract.py`, `tests/test_online_flow.py` e `tests/test_hopscotch_snapshot.py`.

## 2. EA: derivação dos níveis e boleta

- [x] 2.1 Criar `Include/ExecutionLevelMath.mqh` com a aritmérica pura (arredondamento ao tick, SL/TP por direção e RR) e o teste espelho `tests/test_execution_level_math.py`.
- [x] 2.2 Reescrever `Include/Execution.mqh` para derivar entrada/SL/TP da cotação viva e revalidar tick, stops level do lado de fechamento, invariantes de RR e custos; devolver os níveis efetivos; verificar `tests/test_mql_request_fields.py`.
- [x] 2.3 Atualizar `Include/Types.mqh` (níveis efetivos), `Include/BackendClient.mqh` (parse 1.5 sem preços), `Include/MarketData.mqh` (`stop_distance_points`, schema 1.5) e `Include/Config.mqh` (`InpStopDistancePoints = 10.0`).
- [x] 2.4 Atualizar `Include/Panel.mqh` (campo "Stop Loss (pontos)", plano executável com drift) e `AssistedTradingEA.mq5` (fiação, logs com níveis efetivos, verificação pós-trade contra os níveis efetivos).

## 3. Documentação e especificações

- [x] 3.1 Atualizar `contracts/backend-v1.md`, `backend/README.md`, `backend/HOPSCOTCH.md`, `README.md`, `MQL5/Experts/AssistedTradingEA/INSTALL.md`, `AGENTS.md` (incluindo defaults defasados) e `docs/integrated-verification.md`.
- [x] 3.2 Atualizar as especificações vivas: `assisted-trade-ticket`, `fastapi-analysis-api`, `multi-agent-market-analysis`, `mql5-ea-panel` e `market-context-analysis`.

## 4. Verificação e entrega

- [x] 4.1 Executar a suíte completa (`python3 -m unittest discover -s tests`) e confirmar sem resíduos do modelo antigo (1.4, `max_stop_points`, códigos removidos).
- [ ] 4.2 Compilar os fontes MQL5 no MetaEditor e validar em conta demo conforme o roteiro do `INSTALL.md` (pendente do usuário).
- [ ] 4.3 Arquivar a mudança após a validação do usuário (`openspec archive`).
