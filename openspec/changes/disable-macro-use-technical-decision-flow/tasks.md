# Tasks

## 1. Desativar a análise macro no fluxo online

- [ ] 1.1 Fazer a configuração efetiva do endpoint tratar NEWS como desativado, ignorando valores legados de `AGENT_NEWS_ANALYSIS_ENABLED`, e reportar `news_analysis: false` em `/health`; verificar com testes para valores `true`, `false` e ausente.
- [ ] 1.2 Remover do `POST /v1/analyze` as chamadas de RSS/pesquisa macro e qualquer leitura ou vínculo de cache; manter interpretação técnica antes de DECISION, sem NEWS na lista de agentes ativos; verificar com teste de integração que a rota funciona sem cache mesmo quando a flag NEWS legada está `true` e que RSS/provedor macro não são chamados.
- [ ] 1.3 Atualizar `contracts/backend-v1.md`, `backend/README.md`, `.env.example` e exemplos afetados para descrever o fluxo online sem NEWS, cache ou erro `research_unavailable`, preservando contrato 1.1, as duas rotas e configurações necessárias ao comando macro legado fora da API; conferir documentação contra `backend/main.py` e `scripts/backend_contract.py`.

## 2. Completar testes unitários do fluxo ativo

- [ ] 2.1 Auditar `OpenRouterClient` com `httpx.MockTransport` para URL, headers, modelo, schema estruturado, parsing e erros; cobrir casos válidos, limites, timeout e redação de segredos sem rede.
- [ ] 2.2 Auditar testes de contrato, indicadores técnicos, risco e transformação/persistência das evidências dos agentes ativos; verificar entradas válidas, limites e falhas, sem tornar cache ou pesquisa macro requisito do endpoint.

## 3. Verificar integração HTTP e atualidade

- [ ] 3.1 Exercitar `/health` e `POST /v1/analyze` via cliente ASGI com banco temporário e OpenRouter simulado; cobrir BUY, SELL e NO_SIGNAL, request inválido, snapshot vencido e falha do provedor; verificar envelopes 1.1, `request_id`, evidências, expiração, auditoria e ausência de RSS, pesquisa web e cache macro na rota.
- [ ] 3.2 Usar relógio controlado para vencer snapshot/cotação durante as chamadas técnica ou de decisão; verificar `no_signal` com `stale_market_snapshot`, ausência de preços acionáveis e motivo auditado.

## 4. Smoke test e verificação offline

- [ ] 4.1 Adicionar smoke test opt-in de inferência OpenRouter para modelo gratuito configurado e credencial local; verificar que é ignorado por padrão, valida saída estruturada de agente ativo, não exige direção específica e não revela segredos.
- [ ] 4.2 Executar a suíte offline completa sem credenciais nem chamadas de rede; registrar e separar falhas preexistentes fora do escopo, sem alterar o EA como parte desta mudança.

## Workflow follow-up

- Após revisão e validação dos artefatos, executar `/opsx-apply disable-macro-use-technical-decision-flow` para alinhar a implementação ao contrato.
- Depois de concluída e revisada a implementação, arquivar a mudança pelo fluxo OpenSpec.
