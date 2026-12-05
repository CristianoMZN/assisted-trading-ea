# Tasks

## 1. Contrato e backend

- [x] 1.1 Definir versão incompatível e política explícita para clientes 1.1; atualizar validador e testes para preferências sem os limites financeiros e verificar rejeição de versões não suportadas.
- [x] 1.2 Derivar alvo em `backend/risk.py` a partir de entrada, stop e RR; testar BUY/SELL, 1:2 e 1:3, ticks, stop level, custo, retorno líquido e alvos inválidos.
- [x] 1.3 Alinhar schema do modelo, prompts, respostas e códigos `no_signal`; testar fluxo online e ausência de exigência de limites financeiros.
- [x] 1.4 Atualizar `contracts/backend-v1.md`, `backend/README.md`, `AGENTS.md`, exemplos e documentação principal conforme comportamento implementado; comparar com validador, rota e risco, incluindo erros do framework.
- [x] 1.5 Atualizar `scripts/hopscotch_snapshot.py`, gerador JavaScript e documentação Hoppscotch; verificar que requests novos passam no validador e usam somente `POST /v1/analyze`.

## 2. Boleta e automação

- [ ] 2.1 Atualizar captura e painel para novo contrato, mantendo indisponibilidade de volumes não fornecidos; verificar JSON gerado e validações de entrada sem limites financeiros.
- [ ] 2.2 Implementar cálculo local diário em pontos-contrato para uma posição por ativo, com preço médio das parcelas confirmadas, fechamentos identificáveis e bloqueio para histórico ausente ou intervenção incerta; testar execução parcial, fechamento e bloqueio fora do MT5 quando possível e criar roteiro de conferência no terminal.
- [ ] 2.3 Implementar trava persistente, confirmação manual inicial do histórico, reativação manual com novo marco e virada do dia sem religamento; verificar cenários de reinício, falha de persistência e posições existentes.
- [ ] 2.4 Acrescentar variável de inicialização automática ligada por padrão, aplicar travas de segurança e preservar fixture sem ordem; verificar estados de inicialização ligados, desligados e bloqueados.
- [ ] 2.5 Atualizar `MQL5/Experts/AssistedTradingEA/INSTALL.md`, documentação principal e referências aplicáveis com unidades, riscos, migração e roteiro de teste MT5; conferir que não prometem compilação ou teste não realizados.

## 3. Integração

- [ ] 3.1 Executar testes de contrato, backend e verificações integradas disponíveis; conferir que existem somente `GET /health` e `POST /v1/analyze`.
- [ ] 3.2 Entregar fontes e roteiro para o usuário compilar no MetaEditor e testar no MT5 dele, incluindo conta demo, volumes, reinício e limite diário; registrar validação MT5 como pendente até retorno do usuário.
