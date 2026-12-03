# AutomaticPosition

EA independente para testar estratégias determinísticas no MetaTrader 5. Não chama LLM, backend ou rede. A boleta `AssistedTradingEA` permanece separada e inalterada.

## Estratégia inicial

Analisa candles fechados no timeframe configurado (M5 por padrão):

- **Compra:** candle cruza a EMA curta para cima, EMA curta fica acima da EMA longa e RSI fecha entre 50 e 70.
- **Venda:** candle cruza a EMA curta para baixo, EMA curta fica abaixo da EMA longa e RSI fecha entre 30 e 50.
- Parâmetros iniciais: EMA 20/50 e RSI 14. Os períodos e faixas do RSI são configuráveis nas entradas do EA.
- Parâmetros base de operação: `InpVolume=1.0` contrato, `InpStopPriceUnits=5.0` unidades de preço e `InpRiskReward=1:2` por padrão. `InpStopPriceUnits` é um input editável nas propriedades do EA; o RR também pode ser `1:1`, `1:3` ou `2:1`.
- `InpStopPriceUnits` substitui o antigo `InpStopPoints`; revise ou recrie presets salvos do Strategy Tester para confirmar a distância desejada.
- O RR representa `multiplicador do stop : multiplicador do alvo`, ambos sobre o stop base. Para stop base 5: `1:1` resulta em SL 5/TP 5; `1:2` em SL 5/TP 10; `1:3` em SL 5/TP 15; `2:1` em SL 10/TP 5.
- O stop é medido em unidades de preço do símbolo, não em `SYMBOL_POINT`. Exemplo: para uma compra com entrada em `5587.5`, stop base de `5` posiciona o SL em `5582.5`; com RR `1:3`, o TP fica em `5602.5`. Se a distância não cair em um tick negociável, os preços são arredondados para fora da entrada e os dois níveis usam o mesmo stop base efetivo.
- O símbolo/contrato é sempre obtido do gráfico associado (`_Symbol`); não há entrada para informar outro símbolo.
- Uma entrada no máximo por símbolo; se já existe posição no símbolo, um novo sinal é ignorado.
- O painel é informativo e não tem botões de análise, aplicação ou ativação. A negociação automática começa ativa quando o EA é carregado; a cada atualização de cotação (`OnTick`), ele analisa o último candle fechado e envia uma entrada a mercado quando houver sinal válido e todas as verificações passarem.
- A análise acompanha as atualizações do gráfico, sem intervalo de polling configurável. Há no máximo uma tentativa de entrada por candle de sinal.
- O EA pausa a avaliação automática e não abre outra posição enquanto houver uma posição no símbolo ou outra posição gerenciada pelo mesmo Magic ID.
- Entrada a mercado após a confirmação do candle. O stop base é escalado pelo primeiro número do RR e o alvo pelo segundo, ambos alinhados ao tick e validados contra o `StopsLevel` do broker. Se o broker não aceitar os níveis calculados, o EA bloqueia a entrada e informa o motivo.
- O custo de ida e volta é usado para estimar perda total e retorno líquido na moeda da conta. Não altera os preços SL/TP enviados ao broker.
- Limite diário de perda opcional. Ao ser alcançado, o EA desliga novas entradas; ele não fecha a posição automaticamente, pois a posição já possui SL/TP no servidor.

## Como instalar

Copie `AutomaticPosition.mq5` para `MQL5/Experts/AutomaticPosition/` da pasta de dados do MT5, abra no MetaEditor, compile no ambiente MT5 do usuário e arraste para o gráfico do instrumento a testar. A estratégia usa o símbolo e os dados locais do gráfico/timeframe configurado. Ao carregar o EA, a negociação automática fica ativa; remova o EA do gráfico ou desative a negociação algorítmica do terminal para interromper novas entradas.

Confirme símbolo, volume permitido, valor de `SYMBOL_POINT`, distância mínima de stop do broker, custo por contrato e moeda da conta. O arquivo `AutomaticPosition.log` é salvo em `MQL5/Files`.

O código deve ser compilado no MetaEditor e testado primeiro no Strategy Tester ou em conta demo. Não foi compilado nesta revisão. Mudanças de spread, slippage, comissão e qualidade dos dados influenciam o resultado.

A meta de 66,6% de operações vencedoras é um objetivo de avaliação, não uma garantia do algoritmo. Meça a proporção de operações encerradas com resultado líquido positivo no Strategy Tester, incluindo custos, e valide em períodos fora da amostra usada para ajustar os parâmetros. Acerto não é sinônimo de lucro: sem custos, o ponto de equilíbrio para `A:B` é `A/(A+B)`. Assim, 2:1 exige 66,7% apenas para empatar; 66,6% fica abaixo desse ponto antes de comissões e slippage. Para 1:1, 1:2 e 1:3, os pontos de equilíbrio sem custos são 50%, 33,3% e 25%, respectivamente.

## Comparação com o EA baseado em LLM

Para uma comparação útil, use o mesmo ativo, timeframe, período histórico, volume, comissão, spread e modelo de execução. Registre número de operações, resultado líquido, drawdown máximo, taxa de acerto, lucro médio, perda média e expectativa por operação. Evite escolher a vencedora por uma única janela; use períodos separados para ajuste e validação.
