# Design

## Context

O EA envia schema 1.2 e usa timeout padrão de 3.000 ms. Logs correlacionados mostram chamadas que falham na boleta após aproximadamente 3 s enquanto o backend termina em 6,9 s, e chamadas de 2,5 s que chegam como HTTP 200. `backend/risk.py` e `DailyRisk.mqh` atualmente calculam pontos dividindo distância de preço por `symbol_properties.point`/`SYMBOL_POINT`, embora o operador configure pontos de mercado. O snapshot observado para WDO tinha `point=0.001` e `tick_size=0.5`.

## Goals / Non-Goals

**Goals:**
- Fazer a preferência de stop e a trava diária usarem pontos de mercado (1,0 de preço por ponto; incremento negociável de 0,5 para o símbolo configurado).
- Aumentar o tempo de espera do EA e tornar falhas de transporte distinguíveis de respostas HTTP.
- Aplicar os defaults acordados e tornar as ações do painel compreensíveis.
- Preservar limites de tick, `stops_level_points`, regras de execução e proteção contra repetição/estado diário inválido.

**Non-Goals:**
- Criar rotas HTTP adicionais, alterar a estratégia dos modelos, prometer resposta em menos de 30 s ou cancelar processamento já iniciado no backend após o cliente desistir.
- Compilar ou validar execução MQL5 fora do MetaEditor/MT5 do usuário.

## Decisions

1. **Contrato incompatível 1.3.** `preferences.max_stop_points` passa a contar pontos de mercado (1 ponto = 1,0 unidade de preço). Requisições 1.2 são rejeitadas com o mecanismo de versão existente; não há interpretação dupla do mesmo campo. A análise continua em `POST /v1/analyze`.
2. **Separar unidades de risco e broker.** O stop máximo compara diretamente a distância entre preços expressa em pontos de mercado. `symbol_properties.point` continua sendo o `SYMBOL_POINT` do terminal; `stops_level_points` continua em pontos técnicos do broker e sua distância em preço é calculada como `stops_level_points * point`. `tick_size` permanece a autoridade para arredondamento/alinhamento de preços. O EA deriva a distância em pontos de mercado da diferença de preço; para WIN/WDO, os incrementos operacionais aceitos seguem o tick de 0,5 ponto informado para o instrumento.
3. **Unidades da trava diária.** A apuração local calcula `direção * (preço_saida - preço_médio) * volume`, pois um ponto de mercado equivale a uma unidade de preço. Prejuízos e ganhos podem resultar em frações de 0,5 ponto por contrato; custos monetários e P&L aberto permanecem fora da trava diária.
4. **Migração do estado persistido.** A nova unidade recebe namespace/versionamento próprio. Um bloqueio diário já ativo não pode ser apagado durante migração. Um marco antigo em pontos `SYMBOL_POINT` só pode ser convertido para pontos de mercado se a propriedade antiga puder ser estabelecida com segurança; caso contrário, o EA falha fechado e solicita conferência, sem liberar a automação nem zerar silenciosamente a proteção.
5. **Timeout e diagnóstico.** `InpHttpTimeoutMs` inicia em 30.000 ms. O cliente registra o retorno bruto de `WebRequest`, `GetLastError` quando aplicável, headers e quantidade de bytes recebidos. Somente status HTTP plausíveis são apresentados como HTTP; valores como 1003 são rotulados como retorno anômalo da chamada até haver evidência suficiente. Não há retry automático: a análise do servidor pode continuar após o timeout do cliente.
6. **Uma consulta por vez.** O botão de análise fica indisponível enquanto uma análise estiver em andamento e o EA mantém o guard já existente. Os logs preservam o `request_id` para explicar chamadas que continuam no backend após uma falha no cliente.
7. **Popover simulado com objetos do gráfico.** A ajuda será um pequeno overlay criado com objetos MQL5 existentes, aberto/fechado por um controle dedicado. Tooltip de hover não substitui esse comportamento; a ajuda nunca reutiliza o evento do botão CONFIRMAR nem altera o estado operacional.
8. **Defaults no mesmo ponto de inicialização.** Configuração e painel partem de timeout 30.000 ms, stop 5 pontos de mercado, custo 6 na moeda da conta por contrato, limite diário 15 pontos-contrato, 1 contrato e polling 2 minutos. A preferência de stop só é habilitada em operação se os níveis resultantes forem válidos para o tick/broker.

## Risks / Trade-offs

- [Contrato 1.3 quebra clientes 1.2] → Atualizar EA, backend, validador, gerador, exemplos e documentação juntos; manter a única rota e rejeitar explicitamente a versão anterior.
- [Conversão do estado diário legado pode ser ambígua] → Versionar namespace; preservar bloqueio ativo; falhar fechado quando o ponto antigo não puder ser reconstruído, e exigir conferência manual sem limpar trava existente.
- [30 s ainda pode não bastar para provedor lento] → Registrar tempo e erro real, não reenviar automaticamente, permitir valor configurável até o limite atual e correlacionar pelo `request_id`.
- [Popovers customizados podem sobrepor controles em gráficos pequenos] → Dimensionar dentro da área do painel, permitir fechamento explícito e validar no terminal.
- [Execução MQL5 não pode ser validada neste ambiente] → Testes automatizados/static checks cobrem lógica local; validação final de compilação e UI fica com o usuário no MetaEditor/MT5 e em conta demo.

## Migration Plan

1. Atualizar o backend para schema 1.3 e suas ferramentas/documentação.
2. Atualizar os fontes MQL5 e defaults no mesmo pacote; não implantar apenas um lado.
3. Na primeira inicialização após migração, preservar bloqueios existentes e converter ou invalidar de modo fail-closed o estado diário antigo.
4. Compilar os fontes copiados para a instalação MetaTrader do usuário e validar em conta demo; só então considerar implantação.
5. Rollback exige restaurar juntos backend e EA compatíveis. Não converter novamente estados 1.3 em 1.2 por interpretação implícita.
