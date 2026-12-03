# AutomaticPosition

EA independente para testar estratégias determinísticas no MetaTrader 5. Não chama LLM, backend ou rede. A boleta `AssistedTradingEA` permanece separada e inalterada.

## Estratégia inicial

Analisa candles fechados no timeframe configurado (M5 por padrão):

- **Compra:** candle cruza a EMA curta para cima, EMA curta fica acima da EMA longa e RSI fecha entre 50 e 70.
- **Venda:** candle cruza a EMA curta para baixo, EMA curta fica abaixo da EMA longa e RSI fecha entre 30 e 50.
- Parâmetros iniciais: EMA 20/50 e RSI 14. Os períodos e faixas do RSI são configuráveis nas entradas do EA.
- Parâmetros base de operação: `InpVolume=1.0` contrato, `InpStopPriceUnits=5.0` unidades de preço e `InpRiskReward=1:2` por padrão; o RR também pode ser `1:3`.
- `InpStopPriceUnits` substitui o antigo `InpStopPoints`; revise ou recrie presets salvos do Strategy Tester para confirmar a distância desejada.
- O stop é medido em unidades de preço do símbolo, não em `SYMBOL_POINT`. Exemplo: para uma compra com entrada em `5587.5`, stop de `5` posiciona o SL em `5582.5`; com RR `1:3`, o TP fica em `5602.5`. Se a distância não cair em um tick negociável, os preços são arredondados para fora da entrada e o TP usa o RR sobre a distância efetiva do SL.
- O símbolo/contrato é sempre obtido do gráfico associado (`_Symbol`); não há entrada para informar outro símbolo.
- Uma entrada no máximo por símbolo; se já existe posição no símbolo, um novo sinal é ignorado.
- O painel é informativo e não tem botões de análise, aplicação ou ativação. A negociação automática começa ativa quando o EA é carregado; a cada atualização de cotação (`OnTick`), ele analisa o último candle fechado e envia uma entrada a mercado quando houver sinal válido e todas as verificações passarem.
- A análise acompanha as atualizações do gráfico, sem intervalo de polling configurável. Há no máximo uma tentativa de entrada por candle de sinal.
- O EA pausa a avaliação automática e não abre outra posição enquanto houver uma posição no símbolo ou outra posição gerenciada pelo mesmo Magic ID.
- Entrada a mercado após a confirmação do candle. O stop é uma distância fixa em unidades de preço, alinhada ao tick e validada contra o `StopsLevel` do broker; o alvo é a distância efetiva do stop multiplicada pelo RR 1:2 ou 1:3. Se o broker não aceitar os níveis calculados, o EA bloqueia a entrada e informa o motivo.
- O custo de ida e volta é usado para estimar perda total e retorno líquido na moeda da conta. Não altera os preços SL/TP enviados ao broker.
- Limite diário de perda opcional. Ao ser alcançado, o EA desliga novas entradas; ele não fecha a posição automaticamente, pois a posição já possui SL/TP no servidor.

## Como instalar

Copie `AutomaticPosition.mq5` para `MQL5/Experts/AutomaticPosition/` da pasta de dados do MT5, abra no MetaEditor, compile no ambiente MT5 do usuário e arraste para o gráfico do instrumento a testar. A estratégia usa o símbolo e os dados locais do gráfico/timeframe configurado. Ao carregar o EA, a negociação automática fica ativa; remova o EA do gráfico ou desative a negociação algorítmica do terminal para interromper novas entradas.

Confirme símbolo, volume permitido, valor de `SYMBOL_POINT`, distância mínima de stop do broker, custo por contrato e moeda da conta. O arquivo `AutomaticPosition.log` é salvo em `MQL5/Files`.

O código deve ser compilado no MetaEditor e testado primeiro no Strategy Tester ou em conta demo. Não foi compilado nesta revisão. Mudanças de spread, slippage, comissão e qualidade dos dados influenciam o resultado.

## Comparação com o EA baseado em LLM

Para uma comparação útil, use o mesmo ativo, timeframe, período histórico, volume, comissão, spread e modelo de execução. Registre número de operações, resultado líquido, drawdown máximo, taxa de acerto, lucro médio, perda média e expectativa por operação. Evite escolher a vencedora por uma única janela; use períodos separados para ajuste e validação.
