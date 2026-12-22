# Instalação e configuração do EA

> **Migração em andamento: não implante nem opere estes fontes.** O EA, a interface por abas com rolagem e a trava diária ainda não foram validados no MetaEditor/MT5 do usuário.

## Iniciar o backend local

Na raiz do repositório:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edite .env e configure os modelos dos agentes e OPENAI_API_KEY
.venv/bin/alembic upgrade head
.venv/bin/python -m backend
```

O serviço usa `127.0.0.1:9000` por padrão, e `InpBackendUrl` já vem preenchido como `http://127.0.0.1:9000/v1/analyze`. Se o backend estiver em outro endereço, altere esse campo nas propriedades do EA. Libere `http://127.0.0.1:9000` em **Ferramentas → Opções → Expert Advisors** do terminal. `GET /health` informa as versões do serviço e do contrato. A requisição usa schema 1.5; atualize backend e EA em conjunto. O fluxo online produz evidência técnica, sem NEWS ou macro.

Copie `.env.example` para `.env` e informe os modelos dos agentes online e `OPENAI_API_KEY` conforme [backend/README.md](../../../backend/README.md). O backend é agnóstico de provedor: qualquer serviço compatível com a API OpenAI funciona via `OPENAI_API_BASE_URL` (padrão OpenRouter). Esse arquivo permanece local e está excluído do Git. NEWS não participa do fluxo online.

## Instalar na instância correta

1. Abra a instância do MetaTrader 5 em que o EA será usado.
2. No terminal, escolha **Arquivo → Abrir pasta de dados**.
3. Copie a pasta `AssistedTradingEA` inteira para `MQL5/Experts` dentro dessa pasta de dados. Preserve o `.mq5` e a subpasta `Include` com todos os `.mqh`.
4. Confirme que o indicador `Daily_VWAP` está instalado e compilado em `MQL5/Indicators/Daily_VWAP.ex5`; o EA lê seu buffer em M5 e continua a análise com `daily_vwap: null` se o indicador estiver indisponível.
5. Abra `MQL5/Experts/AssistedTradingEA/AssistedTradingEA.mq5` no MetaEditor dessa instância e compile com **F7**.
6. Verifique o painel **Errors** do MetaEditor. Não use o pacote como pronto se a compilação indicar erros.
7. Volte ao MT5, clique com o botão direito em **Expert Advisors** no Navigator e escolha **Atualizar**. Se necessário, reinicie o terminal.

## Configurar o EA

| Campo | O que informar | Observação |
| --- | --- | --- |
| `InpLogicalInstrument` | `WIN` ou `WDO` | Deve corresponder ao contrato do gráfico. |
| `InpBrokerSymbol` | Símbolo exato do broker, como `WDOZ26` | Pode ficar vazio para usar o símbolo do gráfico atual. |
| `InpBackendUrl` | `http://127.0.0.1:9000/v1/analyze` | Use o endereço local do serviço; não um URL de teste como webhook.site. |
| `InpPollingIntervalSeconds` | 30 a 300 segundos inteiros; padrão 60 | Intervalo entre snapshots/análises automáticos, em segundos. Também editável na aba **Configurações** da boleta. Substitui o antigo `InpPollingIntervalMinutes`: renomear input não herda o valor anterior. |
| `InpSnapshotWindowHours` | 24 a 168; padrão 24 | Duração em horas inteiras da janela de candles M5. Fins de semana e fechamentos podem reduzir a quantidade de candles recebidos. |
| `InpHttpTimeoutMs` | 250 a 30000; padrão 30000 (30 s) | Tempo máximo de espera pela resposta, em milissegundos. |
| `InpRiskRewardPreference` | `1:2` ou `1:3` | Razão geométrica entre distância até o stop e até o alvo; editável no campo **RR (1:2 ou 1:3)** da aba **Configurações**. |
| `InpStopDistancePoints` | Distância do stop loss em pontos de mercado; padrão 10 | Precisa ser maior que zero. Aparece na aba **Configurações** com o rótulo **Stop máximo (pontos)** e é enviado ao backend como `preferences.stop_distance_points`. É a distância da entrada até o SL em cada operação; o TP é derivado dela pelo RR. Um ponto de mercado equivale a 1,0 unidade de preço; a distância efetiva é arredondada para baixo ao tick negociável. Ao atualizar o EA, digite o valor de novo: renomear um input não herda o valor anterior. |
| `InpRoundTripCostPerContract` | Custos totais de entrada + saída por contrato; padrão 6 | Moeda da conta; inclua tarifas/comissões aplicáveis. Editável no campo **Custo por contrato (ida e volta)** da aba **Configurações**. |
| `InpDailyLossLimit` | Perda diária máxima tolerada; padrão 15 | Valor positivo em pontos-contrato de mercado. Ao atingir, suspende a automação e preserva posições e proteções. Editável no campo **Perda diária (pontos-contrato)** da aba **Configurações**. |
| `InpInitialContracts` | Quantidade inicial de contratos; padrão 1 | Deve respeitar mínimo, máximo e passo do símbolo; também pode ser ajustada no campo **Contratos** da aba **Configurações**. |
| `InpMagicNumber` | Identificador numérico deste EA | Mantenha o padrão se só houver uma instância; use outro valor para separar instâncias. |
| `InpDeviationPoints` | Desvio máximo de execução em pontos MT5 | Tolerância de preço para a execução/fechamento; também depende de `SYMBOL_POINT`. |
| `InpUseFixture` / `InpFixtureNoSignal` | `false` para uso normal | Fixture é só demonstração e nunca envia ordens reais. |
| `InpLogFileName` | Nome do arquivo JSON Lines | O padrão grava a auditoria em `MQL5/Files`. |

### Pontos de mercado, pontos MT5 e ticks

No MT5, abra a Observação do Mercado, clique com o botão direito em `WDOZ26` e escolha **Especificação**. Confira `Point`, `Tick size` e `Stops level`. `InpStopDistancePoints` usa pontos de mercado: 1 ponto equivale a 1,0 unidade de preço, portanto o padrão 10 define distância de 10,0. A distância efetiva ainda precisa alinhar-se ao `Tick size`; com tick de 0,5, incrementos de stop válidos são 0,5. `SYMBOL_POINT` permanece a unidade técnica usada para converter o `Stops level` do broker, não a unidade do limite configurado.

`InpDailyLossLimit` é apurado em pontos-contrato de mercado (diferença de preço multiplicada pelo volume fechado), permite frações de 0,5 e não inclui custos monetários nem P&L aberto. O limite diário é local e não é enviado ao backend. Os defaults de custo (6 na moeda da conta) e risco são exemplos operacionais acordados; confirme tarifas e regras do seu broker. O retorno líquido precisa ser positivo. A estimativa não inclui slippage.

Nos campos numéricos editáveis da aba **Configurações**, use ponto como separador decimal, sem espaços nem zeros à esquerda desnecessários (por exemplo, `0.5`). Texto inválido não é interpretado como custo zero. O intervalo de polling deve ser um número inteiro de 30 a 300 segundos; valor fora dessa faixa, fracionário ou não numérico é rejeitado e desliga a automação.

O limite diário considera resultado realizado no símbolo e Magic ID em pontos-contrato, sem P&L aberto nem custos monetários. Ao atingir, o EA desliga a automação sem fechar posições. A reativação manual usa um novo marco; a virada do dia não religa automaticamente uma automação bloqueada.

A persistência usa estado versionado em variáveis globais do terminal (`ATEA_MKT1`). Bloqueios ativos do estado anterior são preservados. Um marco de perda legado em pontos `SYMBOL_POINT` que não possa ser convertido com segurança mantém a execução bloqueada para conferência; não apague as variáveis globais antigas manualmente. Erros reportados pelo MT5 bloqueiam a execução. `GlobalVariablesFlush` não retorna status, portanto não há garantia de detecção de uma falha de gravação que o terminal não reporte. Confira o estado após reinícios e não trate o armazenamento como proteção infalível.

No terminal, abra **Ferramentas → Opções → Expert Advisors** e adicione o endereço do backend à lista de URLs permitidas para `WebRequest`. Ative **Negociação algorítmica** no terminal e permita negociação nas propriedades do EA.

## Interface por abas e rolagem

A boleta é dividida em três abas no topo do painel:

| Aba | Conteúdo |
| --- | --- |
| **Início** | Bloco de mercado/estado operacional (status, polling em segundos, posição/ordem ativa, resultado e limite diário), bloco de segurança com **CONFIRMAR**, recomendação (decisão, cenário/motivo, plano executável derivado da cotação viva com drift, confiança e fontes) e os botões **LIGAR AUTOMAÇÃO** / **DESLIGAR AUTOMAÇÃO**, **ANÁLISE MANUAL** e **APLICAR ANÁLISE**. |
| **Configurações** | Os seis campos editáveis em tempo de execução: **RR (1:2 ou 1:3)**, **Stop máximo (pontos)** (`stop_distance_points`), **Custo por contrato (ida e volta)** (`round_trip_cost_per_contract`), **Contratos** (`contracts`), **Polling (segundos)** (30 a 300 s, padrão 60) e **Perda diária (pontos-contrato)**. URL do backend, símbolo do broker, timeout e demais parâmetros fixos permanecem nas propriedades (Entradas) do EA. |
| **Ajuda** | Explicações roláveis de uso e configuração: o que o EA e o backend fazem, efeito e travas de cada botão, significado e unidade de cada campo, propriedades do EA (`InpBackendUrl`, símbolo, Magic ID, timeout, fixture etc.), liberação de `WebRequest` e negociação algorítmica, rolagem e segurança da trava diária. Substitui o antigo popover de ajuda. |

O conteúdo de cada aba fica dentro de uma área rolável cujo topo e altura se ajustam à altura da janela do gráfico (`CHART_HEIGHT_IN_PIXELS`, recalculada também em `CHARTEVENT_CHART_CHANGE` ao redimensionar o gráfico ou abrir subjanelas), de modo que a parte inferior da boleta não fique cortada pela borda inferior do gráfico. É possível rolar de quatro formas:

- girando a **roda do mouse** com o cursor sobre a área de conteúdo da boleta (o EA habilita `CHART_EVENT_MOUSE_WHEEL` durante a execução e restaura a configuração anterior do gráfico ao remover o EA);
- clicando nos botões **^** e **v** nas extremidades da barra lateral;
- clicando no trilho da barra lateral (pagina para cima ou para baixo conforme o lado clicado em relação ao polegar);
- arrastando o **polegar** da barra lateral (o polegar volta a se alinhar ao trilho e acompanha o conteúdo).

Cada aba guarda sua própria posição de rolagem, sempre limitada entre zero e o máximo permitido para o conteúdo. Itens de abas inativas ou fora da faixa visível ficam ocultos no gráfico por `OBJPROP_TIMEFRAMES = OBJ_NO_PERIODS` (não apenas ocultos na lista de objetos) e não recebem cliques. Trocar de aba ou rolar o conteúdo **não** confirma histórico, não muda a automação, não invalida a recomendação, não consulta o backend e não envia ordem.

## Ativação e comportamento

Na primeira instalação, confira o histórico necessário no terminal e use **CONFIRMAR** no bloco de segurança da aba **Início**. O status do painel informa confirmação aceita ou o motivo explícito do bloqueio, como posição/ordem ativa, estado persistido ou histórico indisponível. A aba **Ajuda** explica o marco diário, o uso dos botões e a configuração dos campos; abrir a aba Ajuda ou rolar o texto não confirma histórico, não analisa, não ativa/desativa automação e não envia ordens. A confirmação não prova ausência de lacunas invisíveis. Após confirmação, a variável `AUTO_START_ENABLED`, no código-fonte, habilita a inicialização automática por padrão quando todas as travas permitem. **Isso pode enviar ordens reais**; use conta demo e desligue a negociação algorítmica enquanto estiver conferindo.

Antes de migrar, atualize EA e backend em conjunto para o contrato 1.5; clientes 1.4 e anteriores recebem HTTP 400 porque enviam `max_stop_points` e esperam preços de stop/alvo na resposta. Para voltar à versão anterior, restaure juntos os componentes compatíveis e suas configurações; não interprete silenciosamente o estado diário legado em outra unidade.

Com a automação desligada, clique **ANÁLISE MANUAL** (na aba **Início**) para enviar ao backend os candles M5 da janela configurada (24 horas por padrão). A análise manual exibe processamento, decisão, níveis, confiança e validade, sem enviar ordem. Confira a recomendação e clique **APLICAR ANÁLISE** para solicitar a execução. O botão só fica habilitado para uma recomendação acionável e vigente, com automação desligada, sem posição/ordem aberta, execução pendente ou bloqueio ativo. Esses botões substituem os antigos rótulos "ANALISAR AGORA" e "APLICAR RECOMENDAÇÃO".

A resposta do backend traz apenas a direção (BUY/SELL) e o contexto; entrada, stop loss e take profit são derivados no momento do envio a partir da cotação viva, do Stop Loss configurado (campo **Stop máximo (pontos)**) e do RR: entrada = cotação atual, SL = entrada ∓ distância de stop, TP = entrada ± RR × distância. O EA revalida validade, símbolo, exposição, volume, apuração diária, permissão de negociação, distância mínima do broker (medida do lado de fechamento), alinhamento ao tick e custos antes de enviar. Se uma condição falhar, a interface mostra o motivo e nenhuma ordem é enviada. `no_signal`, erro HTTP, resposta inválida ou expirada não podem ser aplicados. Uma análise nova substitui a anterior; alterar volume ou parâmetros de risco (RR, stop, custo ou perda diária) também invalida a recomendação atual e exige nova análise. A chamada HTTP é síncrona e pode levar até 30 segundos por padrão (máximo configurável também de 30.000 ms); o diagnóstico registra o `request_id`, bytes recebidos e apenas nomes de headers permitidos, sem valores potencialmente sensíveis.

Enquanto a chamada estiver pendente, o EA rejeita novas análises. Após timeout, ele não reenvia automaticamente o mesmo snapshot/request ID; o backend pode continuar processando. O polling automático normal, se ativo, só inicia uma análise posterior no próximo intervalo com snapshot e `request_id` novos. O mesmo identificador correlaciona no log local captura, envio e resultado/erro daquela chamada.

Com automação ativa, os botões **ANÁLISE MANUAL** e **APLICAR ANÁLISE** ficam indisponíveis (o rótulo indica o motivo, como **DESLIGUE AUTOMAÇÃO**); para operar manualmente, desligue a automação em **DESLIGAR AUTOMAÇÃO**. Não há mais botão **POLLING AGORA**: o ciclo automático roda exclusivamente pelo timer com intervalo de **30 a 300 segundos** (padrão 60 s), editável no campo **Polling (segundos)** da aba **Configurações**. Um valor válido nesse campo reposiciona imediatamente o timer para o novo intervalo sem invalidar a recomendação atual. Com automação ligada e estado elegível, uma resposta atual e válida que proponha compra/venda pode gerar ordem real a mercado sem confirmação individual, desde que passe pelas mesmas validações de risco e broker.

O intervalo de polling é um controle local do EA e não é enviado em `preferences` do snapshot. O contrato 1.5 exige `tick_flow` cobrindo de 60 a 300 segundos terminando em `sent_at`: por isso o EA usa `flow_seconds = min(300, max(60, polling_seconds))`. Para polling entre 30 e 59 s, `tick_flow` agrega os 60 segundos anteriores; para polling entre 60 e 300 s, acompanha o intervalo configurado. A idade máxima da cotação exigida no envio da ordem também mantém piso de 60 s. Como o `WebRequest` é síncrono, o tempo efetivo entre consultas nunca é menor que a duração da chamada HTTP ao backend.

No log JSONL, `manual_analysis_requested` e `manual_backend_response`/`manual_backend_error` compartilham o `request_id` do snapshot. A aplicação registra `manual_apply_requested`, seguida de `manual_order_accepted`, `manual_order_rejected`, `manual_order_ambiguous` e/ou `manual_order_confirmed`, conforme o retorno real do terminal. Aceitação do envio não equivale à confirmação da transação.

Depois de cada captura bem-sucedida, antes da chamada HTTP, o evento `request_snapshot` registra o JSON completo como string no campo `detail` do mesmo arquivo `MQL5/Files/AssistedTradingEA.jsonl` (ou o nome configurado em `InpLogFileName`). O último evento desse tipo é o snapshot mais recente, mesmo se a resposta for `no_signal` ou houver erro HTTP. Se a captura falhar antes de montar o corpo, o log anterior permanece; se o registro falhar, a consulta é bloqueada. O arquivo pode conter dados de mercado e configurações operacionais: confira seu conteúdo antes de compartilhá-lo. Como qualquer gravação local, falhas silenciosas de armazenamento não podem ser descartadas.

O polling pausa enquanto houver posição ou ordem ativa no símbolo e retoma após o encerramento. Desligar a automação impede novas consultas e entradas; não remove SL/TP de uma posição já aberta. Se o estado de uma solicitação ficar ambíguo ou o registro local falhar, o EA bloqueia novas operações para evitar repetição automática. Resposta `no_signal`, erro HTTP, versão incompatível ou dados insuficientes nunca geram ordem.

Use primeiro uma conta demo para conferir endpoint permitido, mapeamento, tamanho da posição, proteções SL/TP, pause/resume e logs. O backend FastAPI está no diretório `backend/`; Polymarket não está integrado e aparece como fonte `not_relevant`.

### Verificação da boleta no terminal demo

Após copiar os fontes para `MQL5/Experts/AssistedTradingEA` e compilar a cópia no MetaEditor da mesma instância, valide exclusivamente em conta demo:

1. Confirme os defaults nas propriedades e na boleta: timeout 30.000 ms, RR `1:2`, Stop máximo (pontos) 10 na aba **Configurações**, custo por contrato (ida e volta) 6, perda diária 15 pontos-contrato, 1 contrato e Polling (segundos) 60. Confira no log do snapshot `schema_version=1.5` e `stop_distance_points=10`.
2. Confira no evento `request_snapshot` do JSONL que `terminal_indicators.values` contém até 288 candles fechados recentes, com timestamps iguais aos candles e valores não nulos quando os buffers estiverem disponíveis. Compare uma amostra com a Janela de Dados do gráfico M5. A Daily VWAP usa o indicador instalado `Daily_VWAP`; o código do plugin pode acumular novamente a barra recalculada, então confirme que o valor não deriva ao longo dos ticks antes de confiar nele.
3. Com automação desligada e sem exposição, execute **ANÁLISE MANUAL** na aba **Início**. Confira uma resposta abaixo de 3 s e outra que leve mais de 3 s, mas menos de 30 s: ambas devem aguardar a conclusão sem erro prematuro. Durante cada consulta, tente iniciar outra análise e confirme que não há segundo POST/request ID.
4. Para verificar timeout, em conta demo ajuste temporariamente `InpHttpTimeoutMs` para 3000 ms e use um provedor/configuração que leve mais que 3 s. Confirme erro de comunicação (não um status HTTP 1003), `request_id`, retorno da chamada, bytes e resumo seguro de headers na auditoria. O backend pode terminar depois do timeout; o EA não reenvia o mesmo snapshot. Restaure 30.000 ms após o teste.
5. Com `AGENT_DECISION_ENABLED=false`, consulte e confirme HTTP 200 `no_signal` com motivo, sem preços aplicáveis e sem ordem; depois restaure a configuração. Uma resposta `actionable`, quando ocorrer, deve exibir níveis sem enviar ordem enquanto a automação estiver desligada e permitir **APLICAR ANÁLISE** enquanto vigente.
6. Em símbolo com tick 0,5 e `SYMBOL_POINT` diferente, confira Stop máximo (pontos) 10 como distância de preço até 10,0 (não 10 × `SYMBOL_POINT`) e confira um stop de 0,5 como meio ponto negociável. Confira na aba **Início** que a linha de níveis mostra a entrada pela cotação atual e SL/TP derivados do stop e do RR. Os preços devem continuar alinhados ao tick e respeitar `stops_level`; não clique **APLICAR ANÁLISE** durante esses testes de unidade.
7. Abra a aba **Ajuda**, role até o fim com a roda do mouse, pelos botões ^ / v e arrastando o polegar, e leia as seções de uso e configuração. Verifique que trocar de aba e rolar não confirmam histórico, não mudam a automação, não iniciam análise e não enviam ordens. Teste **CONFIRMAR** na aba **Início** uma vez com histórico/estado elegíveis e uma vez com exposição ou estado bloqueado; o status deve informar aceitação ou motivo explícito.
8. Em um cenário controlado de conta demo, verifique a trava diária em pontos-contrato, inclusive meio ponto, preço médio após execuções parciais e persistência após reiniciar. Ao atingir o limite, confirme que novas operações param sem fechar posição nem remover SL/TP. Confira também que estado legado incompatível mantém execução bloqueada para conferência.
9. Com posição/ordem ativa, automação ligada ou recomendação expirada, confirme que **ANÁLISE MANUAL** e **APLICAR ANÁLISE** ficam indisponíveis. Confira na aba **Configurações** os valores de polling 30, 60 e 300 s (aceitos e aplicados ao timer, com `tick_flow` de 60 s no snapshot quando o polling for 30 s) e os valores 29, 301, `45.5` e texto inválido (rejeitados com mensagem no status e automação desligada). Registre os `request_id` e horários observados; não trate resposta do provedor, retcode de envio nem aparência do painel como validação de execução/compilação.
10. Redimensione a janela do gráfico para uma altura pequena e verifique que a moldura da boleta termina dentro da área visível do gráfico, sem cortar a parte de baixo: cada aba (**Início**, **Configurações**, **Ajuda**) deve permitir rolar até o último controle/texto, sem que botões ou campos fiquem meio fora da área visível nem apareçam itens de outra aba por cima. Volte a aumentar a janela e confirme que o conteúdo se reorganiza e que alterações já feitas nos campos de **Configurações** foram preservadas.

### Roteiro pendente para resultado diário

O roteiro acima permanece pendente até você compilar a cópia no MetaEditor e informar os resultados obtidos no seu terminal MT5:

1. Na primeira instalação, confira o histórico do símbolo e Magic ID no terminal; sem confirmar, verifique que não há operação. Confirme na aba **Início** do painel e confira as demais travas. A ausência de negócios não prova que o histórico do broker está completo.
2. Verifique operação de um e de vários contratos. Compare as parcelas efetivamente executadas, o preço médio e o resultado em pontos-contrato com o histórico; confira encerramento por stop, alvo e manual.
3. Ao atingir o limite, confirme que a automação para e que posição e SL/TP existentes não são fechados ou removidos. Reinicie o EA e confirme a persistência. Reative manualmente e confira o novo marco de perda.
4. Confira virada do dia do servidor sem religamento de automação bloqueada, histórico indisponível/incompleto, falha de gravação e intervenções ambíguas. Devem bloquear novas operações; nenhuma conferência pode ser considerada concluída antes do resultado no seu MT5.

### Exportar snapshot no Strategy Tester

O código inclui um caminho exclusivo do Strategy Tester para produzir um único snapshot histórico, sem consultar backend nem enviar ordens. Esse caminho não testa o painel, a trava diária ou a execução. A compilação e esse recurso ainda não foram validados no MetaEditor/MT5.

1. Após copiar os fontes para a instalação, compile no MetaEditor dessa instância. No testador, selecione `AssistedTradingEA`, o símbolo correto e M5, com teste individual (sem otimização).
2. Escolha um período histórico de negociação e confira que o histórico cobre pelo menos a janela configurada antes do momento da captura. Configure `InpSnapshotWindowHours` entre 24 e 168, `InpPollingIntervalSeconds` entre 30 e 300, `InpStopDistancePoints` positivo, RR, custo e contratos válidos. Preserve `InpUseFixture=false`.
3. Inicie o teste. A cada minuto simulado, enquanto ainda não houver arquivo, o EA tenta capturar os dados. Consulte o diário do testador para mensagens de dados indisponíveis ou gravação. O histórico ou as propriedades do símbolo simuladas podem não satisfazer todas as validações.
4. Após a mensagem de sucesso, procure `AssistedTradingEA_snapshot_<request_id>.json` na pasta `MQL5/Files` do agente do testador, normalmente abaixo de `Tester/Agent-.../MQL5/Files`. Envie o arquivo para conferência. Seu conteúdo usa horário e cotações simulados; não é snapshot atual e não deve ser enviado como análise ao vivo.

## Referências do fluxo de instalação

- O guia oficial do [MetaTrader 5 sobre Expert Advisors](https://www.metatrader5.com/en/terminal/help/algotrading/autotrading) descreve `MQL5/Experts`, **Abrir pasta de dados**, compilação no MetaEditor com **F7** e saída `.ex5`.
- A [estrutura de pastas do MetaEditor](https://www.metatrader5.com/en/metaeditor/help/structure) confirma que `Experts` recebe fontes `.mq5`/`.mqh` e que `Files` é a pasta de dados usada pelos EAs.
- O [Navigator do MetaEditor](https://www.metatrader5.com/en/metaeditor/help/workspace/navigator) descreve como atualizar a árvore de fontes.

O ambiente de desenvolvimento deste pacote não contém MetaEditor/terminal MT5, portanto a compilação e o teste limpo de instalação precisam ser concluídos em uma instância MT5 compatível.

## EA experimental sem LLM: AutomaticPosition

O `MQL5/Experts/AutomaticPosition/AutomaticPosition.mq5` é um EA independente para testar uma estratégia baseada somente nos candles e indicadores locais do MT5. Ele não chama backend nem altera a boleta `AssistedTradingEA`.

O painel é informativo, sem botões para analisar, aplicar uma recomendação ou ativar a automação. A negociação automática começa ativa ao carregar o EA e reavalia o mercado a cada atualização de cotação do gráfico (`OnTick`). Quando houver sinal válido, o EA envia a mercado depois das verificações de posição, volume, stop, risco e broker; há no máximo uma tentativa por candle de sinal. Para interromper novas entradas, remova o EA do gráfico ou desative a negociação algorítmica do terminal.

A estratégia inicial usa cruzamento de preço com EMA curta, filtro de tendência por EMA longa e faixa de confirmação RSI em candle fechado. Os parâmetros base são 1 contrato (`InpVolume=1.0`), stop base editável de 5 unidades de preço (`InpStopPriceUnits=5.0`) e RR 1:2. O RR também aceita 1:1, 1:3 e 2:1, no formato multiplicador do stop:multiplicador do alvo. Com stop base 5, 2:1 significa SL 10 e TP 5. O stop usa unidades de preço do símbolo, não pontos `SYMBOL_POINT`: por exemplo, uma compra em 5587.5 com stop base 5 e RR 1:3 tem SL em 5582.5 e TP em 5602.5. Os níveis são alinhados ao tick negociável para fora da entrada; ambos são calculados pelo stop base efetivo. O EA confere o `StopsLevel` do broker e bloqueia a entrada com motivo visível quando os níveis não forem aceitos. O símbolo/contrato é obtido dinamicamente do gráfico associado (`_Symbol`), sem input de símbolo. Os períodos, limites RSI, timeframe, volume, stop, RR, custo por contrato e limite diário continuam configuráveis. A meta de 66,6% de trades encerrados com lucro líquido deve ser medida no Strategy Tester com custos, em amostras fora do ajuste; não é uma garantia de desempenho. Com RR 2:1, 66,6% fica ligeiramente abaixo do ponto de equilíbrio teórico de 66,7%, antes dos custos. Uma posição aberta no símbolo ou outra posição com o Magic ID do EA pausa a análise automática e bloqueia novas entradas. O limite diário desliga novas operações; stops e alvos continuam no servidor.

Para instalar, copie a pasta `AutomaticPosition` para `MQL5/Experts` da pasta de dados do terminal, compile no MetaEditor dessa instância e carregue no gráfico do instrumento. Comece em Strategy Tester/demo, confira `SYMBOL_POINT`, `SYMBOL_TRADE_TICK_SIZE`, `SYMBOL_TRADE_STOPS_LEVEL`, volume e custos do broker. A compilação e o teste precisam ser feitos no MetaEditor/MT5 do usuário; não foram executados neste ambiente.
