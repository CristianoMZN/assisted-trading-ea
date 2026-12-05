# Proposal

## Why

O contexto macroeconômico foi descontinuado no fluxo de análise, mas a implementação ainda pode coletar RSS e executar pesquisa web durante `POST /v1/analyze`, enquanto as especificações e testes descrevem dependências macro distintas. A API precisa convergir para um fluxo previsível de análise técnica do snapshot seguida da decisão, sem bloquear uma análise por falta de cache macro nem produzir sinal com dados vencidos ou risco inválido.

## What Changes

- Desativar o agente macroeconômico no fluxo online: `POST /v1/analyze` não coleta RSS, não faz pesquisa web e não depende de cache macro, mesmo se existir configuração legada habilitando NEWS.
- Estabelecer a sequência de análise técnica dos indicadores e do gráfico, seguida pelo agente DECISION, que propõe `BUY`, `SELL` ou `NO_SIGNAL`.
- Manter as validações determinísticas de preço, tick, stop, risco-retorno, perda e retorno líquido, além da revalidação de atualidade do snapshot e da cotação ao final.
- Preservar o contrato HTTP 1.1 e a superfície de exatamente duas rotas. O backend continua sem executar ordens; o EA/MetaTrader mantém essa responsabilidade.
- Remover das especificações e tarefas desta mudança o requisito de contexto macro pré-calculado e os testes exclusivos do cache. A refatoração futura do agente macro, inclusive eventual divisão em agentes distintos, fica fora do escopo.
- Alinhar documentação e testes para que descrevam e verifiquem o fluxo técnico → decisão sem RSS, pesquisa macro ou cache.

## Capabilities

### New Capabilities

Nenhuma.

### Modified Capabilities

- `fastapi-analysis-api`: análise online sem pesquisa/cache macro, preservando contrato e respostas existentes.
- `market-context-analysis`: evidências técnicas e decisão sobre o snapshot, com atualidade validada ao fim.
- `multi-agent-market-analysis`: orquestração somente da interpretação técnica seguida de DECISION; NEWS permanece inativo no fluxo atual.

## Impact

Afeta a orquestração e a configuração em `backend/main.py` e `backend/config.py`, os testes do backend, `.env.example`, `backend/README.md` e a documentação normativa `contracts/backend-v1.md` caso as descrições de agentes, evidências ou erros precisem ser corrigidas. Não altera o formato do request nem a versão 1.1. A tabela, migrações e comando de atualização macro já existentes não serão removidos por esta mudança; não poderão ser dependências do endpoint online. Não altera fontes MQL5 nem adiciona rotas HTTP.
