# AutomaticPosition EA

## Purpose

Define o comportamento do EA experimental de estratégia técnica local, separado da boleta assistida por backend/LLM.

## Requirements

### Requirement: Estratégia determinística sem chamadas externas
O EA SHALL decidir compra, venda ou sem sinal usando somente candles e indicadores calculados no terminal MT5. A estratégia inicial SHALL detectar cruzamento do fechamento com EMA curta, confirmar tendência por EMA longa e aplicar faixa de RSI, sempre com candles fechados.

#### Scenario: Cruzamento de alta confirmado
- **WHEN** o candle fechado cruza acima da EMA curta, EMA curta está acima da EMA longa e RSI está dentro da faixa de compra configurada
- **THEN** o EA produz recomendação de compra

#### Scenario: Cruzamento de baixa confirmado
- **WHEN** o candle fechado cruza abaixo da EMA curta, EMA curta está abaixo da EMA longa e RSI está dentro da faixa de venda configurada
- **THEN** o EA produz recomendação de venda

#### Scenario: Gatilho não confirmado
- **WHEN** não há cruzamento ou falha qualquer filtro configurado
- **THEN** o EA informa sem sinal e não envia ordem

### Requirement: Negociação automática por padrão sem botões de ação
O painel SHALL exibir o estado, o sinal e os níveis calculados sem botões de análise, aplicação ou ativação. Ao ser carregado, o EA SHALL iniciar com a negociação automática ativa e processar cada atualização de cotação recebida pelo gráfico via `OnTick`. Quando existir sinal válido, SHALL enviar uma entrada a mercado após as validações de posição, volume, stop, risco e broker, com no máximo uma tentativa por candle de sinal.

#### Scenario: Inicialização com automação ativa
- **WHEN** o EA é carregado com parâmetros válidos e o terminal permite negociação algorítmica
- **THEN** o painel informa que a automação está ativa e o EA avalia as cotações recebidas sem exigir clique

#### Scenario: Sinal automático válido
- **WHEN** uma atualização de cotação confirma compra ou venda e todas as verificações permitem a entrada
- **THEN** o EA envia uma ordem a mercado sem pedir confirmação por operação

#### Scenario: Atualização automática sem sinal
- **WHEN** uma atualização de cotação chega e os filtros não confirmam uma entrada
- **THEN** o EA mantém-se sem posição

### Requirement: Parâmetros base e símbolo do gráfico
O EA SHALL iniciar com um contrato (`InpVolume=1.0`), stop base editável de 5.0 unidades de preço (`InpStopPriceUnits=5.0`) e RR 1:2 (`InpRiskReward=AP_RR_1_2`). O input de RR SHALL aceitar as opções 1:1, 1:2, 1:3 e 2:1 no formato multiplicador do stop:multiplicador do alvo. O símbolo negociado SHALL ser sempre o símbolo do gráfico associado (`_Symbol`), sem input de símbolo alternativo.

#### Scenario: Parâmetros padrão
- **WHEN** o EA é carregado sem preset que sobrescreva as entradas
- **THEN** usa 1 contrato, stop base de 5.0 unidades de preço e RR 1:2; o usuário pode editar o stop e escolher qualquer uma das quatro opções de RR

#### Scenario: Símbolo do gráfico
- **WHEN** o EA é carregado em um gráfico de um contrato negociável
- **THEN** indicadores, cotações e ordens usam o nome do contrato daquele gráfico

### Requirement: Entrada e proteção de risco
Uma entrada SHALL usar ordem a mercado e um stop base em unidades de preço do símbolo (não `SYMBOL_POINT`). Para o RR `A:B`, o stop SHALL usar `A × stop base` e o take profit SHALL usar `B × stop base`; ambos SHALL ser alinhados para fora da entrada ao tick negociável, preservando os multiplicadores sobre o mesmo stop base efetivo. O EA SHALL validar os preços finais contra `SYMBOL_TRADE_STOPS_LEVEL`, estimar perda e retorno, considerar custo informado e respeitar limite diário opcional. Se os níveis não respeitarem as regras do broker, SHALL bloquear a entrada com o motivo.

#### Scenario: RR selecionado
- **WHEN** a ordem é preparada com stop base configurado e qualquer RR permitido
- **THEN** o multiplicador esquerdo define a distância do SL e o multiplicador direito define a distância do TP

#### Scenario: RR 2:1
- **WHEN** o stop base é 5 unidades de preço e o RR selecionado é 2:1
- **THEN** o SL fica a 10 unidades e o TP a 5 unidades do preço de entrada

#### Scenario: Distância de stop não coincide com tick
- **WHEN** a distância configurada não é múltipla do tick do símbolo
- **THEN** o SL é arredondado para fora da entrada e o TP preserva o RR sobre a distância efetiva do SL

#### Scenario: Stops do broker impedem a entrada
- **WHEN** os níveis alinhados ao tick não respeitam o `StopsLevel` do broker
- **THEN** o EA não envia a ordem e informa a validação que bloqueou a entrada

#### Scenario: Uma posição já está aberta
- **WHEN** há posição no símbolo atual ou posição gerenciada com o Magic ID do EA
- **THEN** a avaliação automática é pausada e nenhuma nova posição é aberta

#### Scenario: Limite diário atingido
- **WHEN** P&L diário realizado mais flutuante das operações com o Magic ID alcança a perda máxima configurada
- **THEN** o EA desliga a automação e bloqueia novas entradas; stops e alvos da posição existente permanecem ativos

### Requirement: Meta de acerto para avaliação
A estratégia SHALL tratar 66,6% de operações encerradas com resultado líquido positivo como meta de avaliação, não como resultado garantido. O desempenho SHALL ser medido no Strategy Tester com custos e validado em períodos fora da amostra usada para ajustar os parâmetros. A taxa de equilíbrio sem custos para RR `A:B` é `A/(A+B)`; portanto, 2:1 requer 66,7% para empatar e 66,6% fica abaixo desse ponto antes de custos.

### Requirement: Log e separação da boleta existente
O EA SHALL registrar avaliações, sinais, bloqueios e solicitações de ordem localmente. Ele SHALL permanecer em fonte/pasta independente e não SHALL modificar o funcionamento de `AssistedTradingEA`.
