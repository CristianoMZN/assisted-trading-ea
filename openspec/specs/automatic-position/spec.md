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

### Requirement: Entrada e proteção de risco
Uma entrada SHALL usar ordem a mercado, stop de distância fixa em pontos MT5 e take profit calculado pela distância do stop vezes 2 ou 3. O EA SHALL validar volume e distância mínima de stop do broker, estimar perda e retorno, considerar custo informado e respeitar limite diário opcional.

#### Scenario: RR selecionado
- **WHEN** a ordem é preparada com stop configurado e RR 1:2 ou 1:3
- **THEN** o take profit usa duas ou três vezes a distância do stop, respectivamente

#### Scenario: Uma posição já está aberta
- **WHEN** há posição no símbolo atual ou posição gerenciada com o Magic ID do EA
- **THEN** a avaliação automática é pausada e nenhuma nova posição é aberta

#### Scenario: Limite diário atingido
- **WHEN** P&L diário realizado mais flutuante das operações com o Magic ID alcança a perda máxima configurada
- **THEN** o EA desliga a automação e bloqueia novas entradas; stops e alvos da posição existente permanecem ativos

### Requirement: Log e separação da boleta existente
O EA SHALL registrar avaliações, sinais, bloqueios e solicitações de ordem localmente. Ele SHALL permanecer em fonte/pasta independente e não SHALL modificar o funcionamento de `AssistedTradingEA`.
