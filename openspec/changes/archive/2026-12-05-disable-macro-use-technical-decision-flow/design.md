# Design

## Context

Ver `proposal.md` para a motivação e os deltas de `fastapi-analysis-api`, `market-context-analysis` e `multi-agent-market-analysis` para o contrato observável. Atualmente `backend/main.py` ainda pode coletar RSS e chamar pesquisa macro durante a requisição, controlado por NEWS; a configuração e o health check também expõem essa flag. A rota já calcula indicadores, chama interpretação técnica e DECISION, revalida a atualidade do mercado e valida risco deterministamente.

## Goals / Non-Goals

**Goals:**

- Fazer o fluxo online usar indicadores, interpretação técnica habilitada e DECISION, sem RSS, pesquisa web ou cache macro.
- Fazer a configuração efetiva e `/health` representarem NEWS como desativado, mesmo se uma variável legada estiver habilitada.
- Preservar contrato 1.1, persistência de auditoria existente, validação determinística e comportamento fail-closed para dados vencidos ou risco inválido.

**Non-Goals:**

- Remover tabelas, migrações, repositório ou CLI macro que já existam; não são dependências da rota e eventual limpeza fica para mudança futura.
- Refatorar, dividir ou reativar o agente macro.
- Alterar MQL5, adicionar rotas ou fazer o backend executar ordens.

## Decisions

1. **Desativar NEWS na fronteira de configuração efetiva.** A flag antiga `AGENT_NEWS_ANALYSIS_ENABLED` não habilitará chamadas no endpoint. A resposta de `/health` mostrará `news_analysis: false`, evitando anunciar como ativo um agente que não participa do fluxo. Em vez de somente mudar o valor padrão, que poderia ser sobrescrito por instalações antigas, a aplicação online tratará esse agente como inativo.

2. **Manter a ordem dos agentes ativos.** Para dados suficientes e atuais, a rota prepara os indicadores, chama interpretação técnica quando habilitada e depois chama DECISION com snapshot, indicadores e saída técnica disponível. DECISION continua sendo o agente principal; não recebe saída NEWS nem evidência macro.

3. **Não exigir nem consultar armazenamento macro na análise.** A rota não lê cache, não associa nova análise a uma execução macro e não emite erro por ausência ou vencimento de contexto macro. Tabelas e registros históricos existentes permanecem intactos para evitar uma migração destrutiva sem requisito.

4. **Preservar as guardas determinísticas atuais.** A insuficiência de dados pode encerrar antes dos modelos; a idade do snapshot/cotação é conferida no início e após as chamadas; candidatos passam pela validação operacional existente antes de se tornarem acionáveis. Nenhuma dessas regras será substituída pelo modelo.

5. **Alinhar documentação ao comportamento, sem alterar o envelope.** Atualizar o contrato normativo, README, `.env.example` e exemplos afetados para refletir que NEWS não participa da rota e que a evidência online é técnica. Manter schema 1.1 e as duas rotas públicas.

6. **Verificar sem serviços externos.** Testes unitários e ASGI usarão provedor simulado, banco temporário e relógio controlado. Um teste poderá configurar deliberadamente a antiga flag NEWS como verdadeira e comprovar que RSS e pesquisa não são chamados; isso protege instalações com `.env` antigo.

## Risks / Trade-offs

- [Instalações antigas podem esperar que `AGENT_NEWS_ANALYSIS_ENABLED=true` ative notícias] → Ignorar a flag para execução e reportar `news_analysis: false` no health; documentar a descontinuação.
- [Evidências e versões macro antigas continuam no banco] → Não reutilizá-las em novas análises; preservar os dados históricos e limitar a auditoria nova aos agentes executados.
- [Documentação ou fixtures podem ainda tratar NEWS/cache como requisito] → Atualizar em conjunto contrato, README, configuração de exemplo e testes; validar exemplos contra a implementação.
- [Duas chamadas de modelo ainda podem exceder a validade do snapshot] → Revalidar o prazo ao final e retornar `stale_market_snapshot`, sem decisão acionável.

## Migration Plan

1. Alterar a configuração/orquestração para excluir NEWS e manter o fluxo técnico → DECISION.
2. Atualizar documentação e testes junto com a implementação; não é necessária migração de banco.
3. Rodar a suíte offline e os testes ASGI com NEWS legado habilitado, verificando ausência de RSS/pesquisa, envelope 1.1, auditoria, validade e risco.
4. Reversão: restaurar a versão anterior da aplicação se necessário. Nenhuma tabela ou registro será apagado por esta mudança.
