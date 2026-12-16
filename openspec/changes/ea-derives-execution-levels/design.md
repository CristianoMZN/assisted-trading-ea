# Design

## Context

O EA envia schema 1.4 e o backend devolve `reference_price`, `stop_loss` e `take_profit` ancorados na cotação do snapshot. `Execution.mqh` recalcula o risco com a cotação viva e exige `|reward − risk × RR| ≤ tick_size`; com RR 1:2 e tick 0,5, um deslocamento de meio ponto já reprova. O modelo DECISION propõe entrada e stop (`DECISION_SCHEMA` com 7 campos) e o backend deriva o alvo. A janela entre captura e envio inclui o round-trip do LLM, o que torna o deslocamento inevitável em mercado ativo.

## Goals / Non-Goals

**Goals:**
- Eliminar a reprovação por deslocamento de preço: a entrada usa sempre a cotação do instante do envio.
- Manter o risco por operação determinístico e idêntico ao que o operador configurou (distância de stop × contratos em pontos-contrato).
- Preservar todas as travas existentes: exposição, volume, apuração diária, permissão de negociação, distância mínima do broker, custos, proteção pós-trade e auditoria.
- Manter uma única rota de análise (`POST /v1/analyze`) e a ausência de ordens no backend.

**Non-Goals:**
- Criar ordens pendentes (`BUY_LIMIT`, `SELL_STOP` etc.): fora do escopo.
- Adicionar guarda de deslocamento máximo (drift): apenas registrar o deslocamento na auditoria e no painel; a validade da resposta (`expires_at` ≤ 1 min) limita o caso extremo.
- Alterar a estratégia dos modelos além de remover a proposta de preços.
- Compilar ou validar execução MQL5 fora do MetaEditor/MT5 do usuário.

## Decisions

1. **Contrato incompatível 1.5.** A resposta `actionable` mantém `direction`, `entry_type`, `reference_price` (informativo), `risk_reward` (eco), `scenario`, `confidence`, `estimated_loss` e `net_expected_reward`; `stop_loss`/`take_profit` são removidos. `preferences.max_stop_points` vira `preferences.stop_distance_points`. Clientes 1.4 são rejeitados com o mecanismo de versão existente.
2. **Distância arredondada para baixo ao tick.** A distância efetiva é o maior múltiplo do `tick_size` menor ou igual à configurada, com mínimo de 1 tick. O risco configurado nunca é excedido; backend e EA aplicam a mesma regra (`_effective_stop_distance` em `risk.py`, `ExecutionStopTicks` em `ExecutionLevelMath.mqh`), garantindo que `estimated_loss`/`net_expected_reward` reflitam o que será executado.
3. **Stops level medido do lado de fechamento.** No envio, SL/TP são validados contra `SYMBOL_TRADE_STOPS_LEVEL` a partir do bid (compra) ou ask (venda), como o broker faz; `OrderCheck` permanece o árbitro final. O backend valida na cotação de referência de forma conservadora (a partir da entrada), sem falsa aceitação.
4. **RR exato por construção.** Com distância múltipla de tick e RR inteiro, o alvo cai exatamente no grid; a checagem defensiva `|reward − distance × rr| ≤ tick` permanece para capturar bugs de derivação.
5. **Níveis efetivos persistidos na análise.** `AnalysisData` ganha `execution_entry`/`execution_sl`/`execution_tp`, preenchidos no envio e usados pela verificação pós-trade e pela auditoria. Sem isso, a comparação de proteção com os preços do backend reprovaria toda operação reancorada.
6. **Aritmética pura testável.** `ExecutionLevelMath.mqh` usa apenas operações portáveis e é compilado como C++ nos testes (com shims de `MathFloor`/`MathIsValidNumber`), no padrão de `DailyMath.mqh`.
7. **Modelo sem preços.** `DECISION_SCHEMA` reduz para `action`/`confidence`/`scenario`; o prompt v9 mantém os critérios de abstenção e recebe a distância de stop configurada como contexto de risco. O backend remove os códigos de reprovação ligados a preços propostos.

## Risks / Trade-offs

- [Contrato 1.5 quebra clientes 1.4] → Atualizar EA, backend, validador, geradores, exemplos e documentação juntos; rejeitar explicitamente a versão anterior.
- [O stop deixa de ser estrutural (nível escolhido pelo modelo)] → O operador assume o risco com a distância configurada; o prompt v9 recebe a distância como contexto e pode abstir-se quando o setup não cabe nela. Registrado como troca consciente.
- [Entrada atrasada em mercado em alta] → Sem guarda de drift (decisão do operador); o deslocamento é registrado para telemetria e `expires_at` limita o caso extremo.
- [Distância pequena pode não cobrir custos] → `net_return_non_positive` bloqueia antes do envio, no backend e no EA.
- [Execução MQL5 não pode ser validada neste ambiente] → Testes estáticos e aritmética isolada cobrem a lógica local; validação final de compilação e execução fica com o usuário no MetaEditor/MT5 e em conta demo.

## Migration Plan

1. Atualizar o backend para schema 1.5 (config, validador, risk, openrouter, prompt, log) e suas ferramentas/documentação.
2. Atualizar os fontes MQL5 (config, tipos, aritmética, execução, cliente, captura, painel e EA) e o `INSTALL.md`.
3. Atualizar testes Python e estáticos MQL5; adicionar os testes de aritmética de níveis.
4. Atualizar contratos, exemplos, READMEs, `AGENTS.md`, `docs/integrated-verification.md` e as especificações vivas.
5. Compilar no MetaEditor e validar em conta demo conforme o roteiro do `INSTALL.md`.
