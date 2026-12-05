# Design

## Context

Hoje `backend/__main__.py` inicia apenas o Uvicorn. Em `backend/main.py`, a rota calcula indicadores, consulta RSS, executa `analyze_news` com ferramentas web, chama `interpret_technical` e depois `decide`. O resultado macro não tem tabela própria: cada análise persiste somente sua cópia de evidências. `created_at` e `expires_at` são definidos antes das chamadas remotas e a validação final usa o horário inicial. O prompt macro e o campo `usdbrl_effect` são específicos de WDO, embora a API aceite WIN e WDO. O contrato HTTP atual é 1.1 e o EA não deve ser alterado nesta etapa.

## Goals / Non-Goals

**Goals:**

- Permitir atualizar contexto macro sem servidor HTTP ativo, usando a mesma configuração de banco, credencial e modelo do backend.
- Fazer a requisição online depender apenas de leitura local, indicadores, agente técnico, agente de decisão e validações determinísticas.
- Preservar a separação entre ausência de notícia confirmada, indisponibilidade de pesquisa e cache vencido, com rastreabilidade de fontes e versões.
- Impedir resposta acionável baseada em mercado vencido ao fim do processamento e medir a latência por etapa.
- Verificar os requisitos por testes automatizados determinísticos, sem depender de validações manuais, credenciais ou provedores externos.

**Non-Goals:**

- Agendar automaticamente a atualização macro, mudar o envelope HTTP 1.1 ou implementar o agente no EA.
- Garantir redução determinada de latência ou aumento de taxa de acerto sem medições e backtest.
- Validar o painel MQL5 ou enviar ordens nesta etapa.

## Decisions

1. **Adicionar subcomando `refresh-macro` ao módulo `backend`.** `python -m backend` continua iniciando a API; `python -m backend refresh-macro --instrument WDO` executa a coleta RSS, pesquisa web, validação e gravação, e sai com código não zero em falha. `--instrument WIN` usa contexto e prompt adequados ao índice, sem tratar pressão sobre USD/BRL como direção de WIN. Exigir o instrumento evita preencher o cache errado. A alternativa de atualizar no startup ou sob demanda manteria pesquisa lenta no caminho operacional.

2. **Guardar execuções imutáveis em tabela versionada.** Uma migração Alembic adiciona registros por instrumento, com estado, resumo, itens/fonte, evidências RSS, `as_of`, `completed_at`, `valid_until`, modelo, prompt e erro operacional sem segredo. A gravação do resultado completo ocorre numa transação; uma falha pode ser auditada, mas não altera nem prorroga a última execução válida. A leitura escolhe a execução válida mais recente do mesmo instrumento ainda dentro dos 15 minutos padrão. `no_relevant_news` é sucesso utilizável; `unavailable`, saída inválida e ausência de dados não são. A validade é configurável e começa na conclusão da pesquisa, não no início. Uma única linha mutável simplificaria consultas, mas perderia o histórico necessário para auditoria e diagnóstico.

3. **Simplificar a saída estruturada macro sem inventar evidências.** O agente continua obrigado a pesquisar e abrir fontes permitidas. Prompts e validação distinguem WDO e WIN, mas convergem em um formato interno comum de efeito relativo ao instrumento. Reduzir campos exigidos do modelo para os fatos/fonte necessários, derivar apenas metadados determinísticos e rejeitar URL ou fato não verificável. Erros `invalid_model_output` ficam no comando de atualização com diagnóstico de campos e fonte, sem derrubar uma chamada HTTP enquanto o cache anterior ainda for válido. Um único retry limitado no comando pode recuperar desvio de formato, sem aceitar conteúdo não validado.

4. **Ler cache antes dos modelos no endpoint.** Para snapshot tecnicamente suficiente, a rota consulta o cache do instrumento e retorna HTTP 503 `macro_context_unavailable` se não houver resultado utilizável. Não executa RSS nem `analyze_news`; inclui no contexto de interpretação/decisão a cópia macro e RSS com horários e versões originais. Depois chama o agente técnico e o de decisão em sequência e mantém a validação de risco. Um snapshot insuficiente ainda retorna `no_signal` sem chamada a modelo. A resposta persiste a referência ao registro macro e as evidências usadas.

5. **Reavaliar atualidade no fim.** Limites configuráveis para `sent_at` e `current_quote.timestamp`, inicialmente 30 segundos, são checados no início e antes de devolver `actionable`. Definir `created_at` ao concluir e limitar `expires_at` pela menor validade entre snapshot, cotação, macro e a janela de resposta; se não restar prazo, retornar `no_signal` com `stale_market_snapshot`. Testes usam timestamps e relógio controlados para cobrir dados atuais e vencidos sem depender de fixtures antigas ou do horário real.

6. **Separar testes unitários, testes HTTP e smoke test real.** A suíte padrão é determinística e sem rede: cada módulo/classe de cálculo ou transformação é testado isoladamente; `OpenRouterClient` usa `httpx.MockTransport` para verificar URL, headers, modelo, schema JSON, serialização do contexto, parsing, erros, timeout e redação de segredos. Cálculos técnicos, validação de risco, contrato, cache e persistência usam entradas e relógio controlados.

7. **Exercitar os endpoints pela fronteira HTTP.** Usar o cliente de teste ASGI do FastAPI para enviar requests HTTP reais à aplicação em processo, sem abrir porta ou iniciar um Uvicorn externo. Banco temporário e cliente OpenRouter falso tornam os resultados reproduzíveis. Respostas pré-programadas do provedor permitem verificar BUY, SELL e NO_SIGNAL sem depender de o modelo escolher uma direção específica; também cobrir request inválido, cache ausente/vencido, snapshot vencido, falha do provedor, envelope HTTP, correlação por `request_id`, evidências e auditoria. Isso é teste de integração HTTP, não teste unitário estrito.

8. **Manter inferência real como smoke test opt-in.** Um teste separado pode chamar OpenRouter com a credencial local e um modelo configurado com sufixo `:free`, mas fica desativado na suíte padrão e nunca imprime a chave. O critério é obter uma resposta de inferência que passe pela validação estruturada; não se espera BUY/SELL/NO_SIGNAL específico nem se mede assertividade. Limites do plano gratuito, disponibilidade do modelo e suporte a parâmetros estruturados podem variar; falha por esses fatores deve ser reportada como incompatibilidade/disponibilidade do provedor, não mascarada como falha determinística da suíte.

9. **Não criar harness MQL5 nesta mudança.** Verificações estáticas de fonte que já existem podem continuar na suíte geral, mas o escopo desta mudança é o backend. Não compilar nem alegar teste MT5 em Linux; compilação e validação comportamental do EA continuam no MetaEditor/terminal do usuário.

## Risks / Trade-offs

- [A análise macro pode vencer durante uma requisição] → Conferir `valid_until` também no fim; não emitir sinal acionável quando o prazo acabou.
- [Duas atualizações simultâneas podem chegar fora de ordem] → Selecionar por conclusão válida mais recente e usar transações independentes por instrumento.
- [SQLite pode ficar ocupado por um escritor] → Manter transações curtas, configurar espera de lock e testar leitura enquanto o comando grava; não manter transação aberta durante chamadas web.
- [WIN exige interpretação macro diferente de WDO] → Usar prompt/efeito por instrumento e testar separação do cache; não converter automaticamente `usdbrl_effect` em direção de índice.
- [Duas chamadas online ainda podem exceder o limite de atualidade] → Registrar durações separadas e devolver `no_signal` vencido; testar o registro das durações e a revalidação com relógio controlado, sem exigir benchmark de rede como critério de conclusão.

## Migration Plan

1. Aplicar a migração do cache sem apagar análises existentes; manter o esquema de resposta 1.1.
2. Executar a suíte offline do backend com banco temporário, clientes/agentes simulados e transporte HTTP mockado; ela não deve exigir credencial nem rede.
3. Executar os testes HTTP ASGI para `/health` e `POST /v1/analyze`, conferindo requests e respostas no limite HTTP e a matriz de decisões/erros.
4. Executar o smoke test real somente quando explicitamente habilitado e configurado; registrar modelo/resultado sem credenciais e sem tratar a direção gerada como prova de assertividade.
5. Após a validação automatizada do backend, retomar a mudança `redesign-ea-trading-ticket-manual-analysis` para compilação e testes no MetaTrader do usuário.
6. Reversão: restaurar a versão anterior da aplicação; a migração nova pode permanecer sem afetar tabelas anteriores. Para voltar a usar a versão anterior, ela seguirá pesquisando macro dentro da requisição.
