# Instalação e configuração do EA

## Iniciar o backend local

Na raiz do repositório:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edite .env e configure os modelos dos agentes e OPENROUTER_API_KEY
.venv/bin/alembic upgrade head
.venv/bin/python -m backend
```

O serviço usa `127.0.0.1:9000` por padrão, e `InpBackendUrl` já vem preenchido como `http://127.0.0.1:9000/v1/analyze`. Se o backend estiver em outro endereço, altere esse campo nas propriedades do EA. Libere `http://127.0.0.1:9000` em **Ferramentas → Opções → Expert Advisors** do terminal. `GET /health` informa as versões do serviço e do contrato. A requisição segue o schema 1.1; a resposta aceita os blocos de evidência `technical`, `news` e `macroeconomic_news` atualmente emitidos pelo backend. NEWS pode estar desligado, portanto os blocos de notícias são opcionais. Em HTTP não-200, o painel e a auditoria exibem o detalhe devolvido pelo backend quando disponível.

Copie `.env.example` para `.env` e informe nele `OPENROUTER_MODEL_NEWS_ANALYSIS`, `OPENROUTER_MODEL_TECHNICAL_INTERPRETATION`, `OPENROUTER_MODEL_DECISION` e `OPENROUTER_API_KEY`; os três agentes podem usar modelos iguais ou diferentes, desde que aceitem as capacidades exigidas pelo backend. Esse arquivo é carregado automaticamente pelo backend e migrations, e está excluído do Git. Os feeds HTTPS opcionais também são configurados em `NEWS_RSS_URLS`. Instruções de instalação, configuração, banco, retenção e estados de erro estão em [backend/README.md](../../../backend/README.md).

## Instalar na instância correta

1. Abra a instância do MetaTrader 5 em que o EA será usado.
2. No terminal, escolha **Arquivo → Abrir pasta de dados**.
3. Copie a pasta `AssistedTradingEA` inteira para `MQL5/Experts` dentro dessa pasta de dados. Preserve o `.mq5` e a subpasta `Include` com todos os `.mqh`.
4. Abra `MQL5/Experts/AssistedTradingEA/AssistedTradingEA.mq5` no MetaEditor dessa instância e compile com **F7**.
5. Verifique o painel **Errors** do MetaEditor. Não use o pacote como pronto se a compilação indicar erros.
6. Volte ao MT5, clique com o botão direito em **Expert Advisors** no Navigator e escolha **Atualizar**. Se necessário, reinicie o terminal.

## Configurar o EA

| Campo | O que informar | Observação |
| --- | --- | --- |
| `InpLogicalInstrument` | `WIN` ou `WDO` | Deve corresponder ao contrato do gráfico. |
| `InpBrokerSymbol` | Símbolo exato do broker, como `WDOZ26` | Pode ficar vazio para usar o símbolo do gráfico atual. |
| `InpBackendUrl` | `http://127.0.0.1:9000/v1/analyze` | Use o endereço local do serviço; não um URL de teste como webhook.site. |
| `InpPollingIntervalMinutes` | 1 a 5 | Intervalo entre snapshots/análises, em minutos. |
| `InpSnapshotWindowHours` | 24 a 168; padrão 24 | Duração em horas inteiras da janela de candles M5. Fins de semana e fechamentos podem reduzir a quantidade de candles recebidos. |
| `InpHttpTimeoutMs` | 250 a 30000 | Tempo máximo de espera pela resposta, em milissegundos. |
| `InpMaxLossPerTrade` | Perda máxima tolerada por operação | Moeda da conta; inclui o custo de ida e volta configurado. Precisa ser maior que zero para enviar uma análise. |
| `InpRiskRewardPreference` | `1:2` ou `1:3` | Razão geométrica entre distância até o stop e até o alvo. |
| `InpMaxStopPoints` | Distância máxima do stop em pontos MT5 | Precisa ser maior que zero para enviar uma análise. É medido em `SYMBOL_POINT`, não em ticks. Consulte a conversão abaixo antes de definir. |
| `InpRoundTripCostPerContract` | Custos totais de entrada + saída por contrato | Moeda da conta; inclua tarifas/comissões aplicáveis. Zero significa que o EA assume custo zero. |
| `InpDailyLossLimit` | Perda diária máxima tolerada | Precisa ser maior que zero para enviar uma análise. Ao atingir, suspende a automação e fecha posições deste Magic ID. |
| `InpInitialContracts` | Quantidade inicial de contratos | Deve respeitar mínimo, máximo e passo do símbolo; também pode ser ajustada no painel. |
| `InpMagicNumber` | Identificador numérico deste EA | Mantenha o padrão se só houver uma instância; use outro valor para separar instâncias. |
| `InpDeviationPoints` | Desvio máximo de execução em pontos MT5 | Tolerância de preço para a execução/fechamento; também depende de `SYMBOL_POINT`. |
| `InpUseFixture` / `InpFixtureNoSignal` | `false` para uso normal | Fixture é só demonstração e nunca envia ordens reais. |
| `InpLogFileName` | Nome do arquivo JSON Lines | O padrão grava a auditoria em `MQL5/Files`. |

### Converter pontos e ticks

No MT5, abra a Observação do Mercado, clique com o botão direito em `WDOZ26` e escolha **Especificação**. Confira `Point`, `Tick size` e `Stops level`. O limite em pontos corresponde a `InpMaxStopPoints × Point` de variação de preço. Por exemplo, se `Point=0.001` e `Tick size=0.5`, um tick equivale a 500 pontos; nesse caso, `InpMaxStopPoints=5` permite só 0.005 de preço, menos que um tick, e bloqueará stops válidos. A distância também precisa respeitar o `Stops level` do broker.

Defina `InpMaxStopPoints`, `InpMaxLossPerTrade` e `InpDailyLossLimit` com valores positivos antes de analisar. O contrato do backend exige esses limites; com valor zero o EA interrompe a captura localmente e explica qual configuração falta, sem enviar um request que seria rejeitado com HTTP 422. Informe os custos conforme sua conta; não use valores de exemplo sem conferir o valor do tick e as tarifas do broker. O backend e o EA incluem o custo de ida e volta na perda e exigem retorno líquido positivo. A estimativa não inclui slippage.

O limite diário agrega P&L realizado e flutuante do Magic ID deste EA, incluindo comissão, taxas e swap. Quando o limite é atingido, o EA desliga a automação, fecha apenas posições gerenciadas e mantém o bloqueio até o próximo dia do servidor. A automação requer ativação manual novamente.

No terminal, abra **Ferramentas → Opções → Expert Advisors** e adicione o endereço do backend à lista de URLs permitidas para `WebRequest`. Ative **Negociação algorítmica** no terminal e permita negociação nas propriedades do EA.

## Ativação e comportamento

O EA começa com automação desligada. O painel separa **Mercado e estado**, **Recomendação e risco** e **Ações**. Ajuste quantidade, intervalo e limites de risco nos campos da boleta.

Com a automação desligada, clique **ANALISAR AGORA** para enviar ao backend os candles M5 da janela configurada (24 horas por padrão). A análise manual exibe processamento, decisão, níveis, confiança e validade, sem enviar ordem. Confira a recomendação e clique **APLICAR RECOMENDAÇÃO** para solicitar a execução. O botão só fica habilitado para uma recomendação acionável e vigente, sem posição/ordem aberta, execução pendente ou bloqueio ativo.

O EA revalida validade e símbolo e repete as verificações de exposição, volume, preço, stop, relação risco-retorno, perda máxima, permissão de negociação, distância mínima do broker e custos antes de enviar. Se uma condição falhar, a boleta mostra o motivo e nenhuma ordem é enviada. `no_signal`, erro HTTP, resposta inválida ou expirada não podem ser aplicados. Uma análise nova substitui a anterior; alterar volume ou parâmetros de risco também invalida a recomendação atual e exige nova análise.

Com automação ativa, o botão manual fica indisponível. O polling automático preserva o comportamento existente: uma resposta atual e válida que proponha compra/venda pode gerar ordem real a mercado sem confirmação individual, desde que passe pelas mesmas validações.

No log JSONL, `manual_analysis_requested` e `manual_backend_response`/`manual_backend_error` compartilham o `request_id` do snapshot. A aplicação registra `manual_apply_requested`, seguida de `manual_order_accepted`, `manual_order_rejected`, `manual_order_ambiguous` e/ou `manual_order_confirmed`, conforme o retorno real do terminal. Aceitação do envio não equivale à confirmação da transação.

Depois de cada captura bem-sucedida, antes da chamada HTTP, o evento `request_snapshot` registra o JSON completo como string no campo `detail` do mesmo arquivo `MQL5/Files/AssistedTradingEA.jsonl` (ou o nome configurado em `InpLogFileName`). O último evento desse tipo é o snapshot mais recente, mesmo se a resposta for `no_signal` ou houver erro HTTP. Se a captura falhar antes de montar o corpo, o log anterior permanece; se o registro falhar, a consulta é bloqueada. O arquivo pode conter dados de mercado e configurações operacionais: confira seu conteúdo antes de compartilhá-lo. Como qualquer gravação local, falhas silenciosas de armazenamento não podem ser descartadas.

O polling pausa enquanto houver posição ou ordem ativa no símbolo e retoma após o encerramento. Desligar a automação impede novas consultas e entradas; não remove SL/TP de uma posição já aberta. Se o estado de uma solicitação ficar ambíguo ou o registro local falhar, o EA bloqueia novas operações para evitar repetição automática. Resposta `no_signal`, erro HTTP, versão incompatível ou dados insuficientes nunca geram ordem.

Use primeiro uma conta demo para conferir endpoint permitido, mapeamento, tamanho da posição, proteções SL/TP, pause/resume e logs. O backend FastAPI está no diretório `backend/`; Polymarket não está integrado e aparece como fonte `not_relevant`.

### Verificação da boleta no terminal demo

Após copiar e compilar esta revisão no MetaEditor da mesma instância, confira no gráfico:

1. Com automação desligada e sem exposição, **ANALISAR AGORA** fica disponível. Durante a consulta, o painel mostra análise pendente e impede outra consulta e a aplicação. Uma resposta `actionable` exibe direção e níveis sem enviar ordem; `no_signal` mostra o motivo e deixa **APLICAR RECOMENDAÇÃO** indisponível.
2. Com o backend parado ou inacessível, a consulta mostra erro de serviço, limpa a boleta anterior e não oferece aplicação. Após uma resposta acionável expirar, a direção e os níveis deixam de aparecer como atuais.
3. Alterar volume ou limites de risco após uma análise limpa a recomendação atual e pede nova análise. Em um cenário com stop ou perda acima dos limites configurados, confira que o bloqueio mostra o motivo e não registra execução confirmada.
4. Com posição ou ordem ativa no símbolo, ou automação ligada, a análise manual e a aplicação ficam indisponíveis. Ao ligar a automação em conta demo, confirme que o polling continua usando o backend e que nenhuma entrada ocorre se houver bloqueio.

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
