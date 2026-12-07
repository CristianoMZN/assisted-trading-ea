# Tasks

## 1. Contrato 1.3 e backend

- [ ] 1.1 Atualizar versão do contrato, validador e rota para aceitar schema 1.3 e rejeitar 1.2 com `unsupported_schema_version`; alterar `backend/risk.py` para comparar o stop máximo em pontos de mercado sem alterar a conversão de `stops_level_points`; verificar `tests/test_backend_contract.py`, `tests/test_risk.py` e que existem apenas as duas rotas permitidas.
- [ ] 1.2 Atualizar geradores de snapshot, exemplos, `contracts/backend-v1.md` e `backend/README.md` com schema 1.3, unidades distintas e migração; validar exemplos e requests gerados pelo validador antes de prosseguir.

## 2. EA, pontos de mercado e trava diária

- [ ] 2.1 Atualizar captura MQL5 e validação da resposta para schema 1.3, converter stop máximo em pontos de mercado e preservar alinhamento de preço por tick e `stops_level_points`; verificar os campos serializados e os testes estáticos de request/response.
- [ ] 2.2 Atualizar o cálculo diário para pontos-contrato de mercado, incluindo frações de 0,5, preço médio e fechamentos parciais; versionar estado persistido, preservar bloqueio ativo e falhar fechado se o marco antigo não puder ser convertido; verificar testes aritméticos isolados e gates estáticos.
- [ ] 2.3 Definir defaults do EA como stop 5 pontos de mercado, custo 6 por contrato, perda diária 15 pontos-contrato, volume 1 e polling 2 minutos; atualizar README e INSTALL com unidades e migração; verificar defaults do código, painel e testes.

## 3. Timeout, diagnóstico e consultas concorrentes

- [ ] 3.1 Definir timeout padrão e máximo documentado em 30.000 ms; distinguir status HTTP, retorno anômalo e erro da plataforma no cliente MQL5, registrando `request_id`, bytes e headers seguros/redigidos; verificar testes de classificação e ausência de segredos nos logs.
- [ ] 3.2 Impedir novas análises enquanto uma consulta estiver pendente e não repetir automaticamente após timeout; documentar que o backend pode continuar processando; verificar que uma ação pendente não gera outro POST e que request IDs correlacionam auditoria.

## 4. Botões e ajuda contextual

- [ ] 4.1 Reorganizar as ações do painel, mover a confirmação inicial para AÇÕES e reduzir seu rótulo a `CONFIRMAR`; adicionar legenda e popover simulado com fechamento explícito e sem efeitos operacionais; verificar roteamento dos objetos e testes estáticos de UI.
- [ ] 4.2 Exibir resultado da confirmação ou motivo de bloqueio e garantir que abrir/fechar o popover não confirma histórico, analisa, ativa automação ou envia ordens; atualizar INSTALL e verificar cenários de confirmação aceita/rejeitada nos testes.

## 5. Verificação integrada e entrega

- [ ] 5.1 Executar suíte Python completa, validação estrita do OpenSpec, `git diff --check`, geradores/validadores do contrato e verificação das duas rotas; registrar resultados sem declarar compilação MT5.
- [ ] 5.2 Entregar fontes e roteiro de conta demo para MetaEditor/MT5, cobrindo resposta abaixo/acima de 3 s, timeout, `no_signal`, unidades de 0,5/5 pontos, trava diária, defaults, botões e popover; manter validação MT5 pendente até retorno do usuário.

## Workflow follow-up

- Arquivar esta mudança OpenSpec depois da revisão e da validação de compilação/testes no MT5 pelo usuário.
