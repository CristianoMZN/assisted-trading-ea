# market-context-analysis Specification

## Purpose

Captura contexto de mercado local no MetaTrader 5 e o envia ao backend Python para análise. Notícias, Polymarket e a decisão de trading são responsabilidade do backend e não são implementados neste pacote MQL5.

## Requirements

### Requirement: EA coleta os dados locais definidos
O EA SHALL coletar candles M5 **fechados** da janela móvel `window_hours` (campo de configuração da janela em horas, inicializado por `InpSnapshotWindowHours` com padrão de 24 horas e intervalo de 24 a 168 horas inteiras, editável em runtime na boleta e guardado em memória de sessão), para o símbolo configurado (`g_symbol`). A janela enviada em `window` SHALL ser `from = sent_at - window_hours h` e `to = sent_at`, com `candles` contendo somente barras M5 cuja abertura está em `window` e cujo fechamento (`time + 300 s`) é `<= sent_at`. O EA SHALL enviar também o bloco separado `forming_candle` para a barra M5 atual **ainda em formação** (abertura `timestamp` mais nova que o último candle de `candles`, com `timestamp + 5 min > sent_at`), contendo OHLC/volumes vivos da barra 0 (`CopyRates` shift 0) e `indicators` instantâneos da barra 0 (`CopyBuffer` shift 0 para `ema_9`, `ema_20`, `ema_50`, `rsi_14`, `atr_14` e `daily_vwap` calculada). `candles` permanece exclusivamente com candles fechados. `current_quote` é **opcional**: o EA SHALL incluí-lo somente quando `SymbolInfoTick` tiver sucesso, `bid > 0`, `ask >= bid` e a idade da cotação estiver em `0..flow_seconds` — garantindo `current_quote.timestamp <= sent_at` (ajustando `to_time` quando quote incluído). Quando `SymbolInfoTick` falhar, BID/ASK forem inválidos/zero ou a cotação tiver idade superior a `flow_seconds` (mercado fechado/fora do pregão), **o EA NÃO SHALL abortar a captura**: continua montando e enviando a request HTTP ao backend, **omitindo a chave `current_quote`** do JSON raiz e adicionando `"current_quote"`, `"current_quote.bid"` e `"current_quote.ask"` a `unavailable_fields` (e omitindo `forming_candle` se a barra 0 já estiver fechada, listando-a em `unavailable_fields`). Quando `current_quote` está presente, todas as regras de validação originais continuam exigidas. O EA SHALL incluir dados de ticks e volume disponíveis (`tick_flow` terminando exatamente em `sent_at` e cobrindo `flow_seconds` de 60 a 300 s — sem ticks classificados usa `classification_available: false` e volumes `null`), identificando campos indisponíveis em `unavailable_fields` sem inventar zeros. Símbolo e timeframe do snapshot são `g_symbol` (de `InpBrokerSymbol` ou `_Symbol`) e `M5` fixos — o agente recebe dados M5 desse símbolo, não um screenshot nem o timeframe/indicadores visuais arbitrários que o usuário tenha desenhado na tela.

#### Scenario: Histórico completo disponível
- **WHEN** o histórico do símbolo cobre a janela configurada
- **THEN** a requisição contém candles M5 fechados em `candles`, timestamps e os campos de tick/volume disponíveis, associados ao símbolo e período M5, `forming_candle` com a barra viva atual, `current_quote` com `timestamp <= sent_at` e `tick_flow.to == sent_at`

#### Scenario: Barra em formação separada de candles fechados
- **WHEN** a captura ocorre no meio de uma barra M5 (por exemplo 10:03:20)
- **THEN** o último candle de `candles` e a última linha de `terminal_indicators` correspondem à última barra fechada (09:55), enquanto `forming_candle.timestamp` é a abertura da barra atual (10:00) com OHLC vivo e `forming_candle.indicators` da barra 0 — sem misturar a barra viva em `candles` nem nas âncoras de `risk.py`

#### Scenario: Mercado fechado ou cotação velha envia snapshot sem `current_quote`
- **WHEN** o terminal não fornece BID/ASK (`bid <= 0`/`ask < bid` ou `SymbolInfoTick` falso) ou a última cotação tem idade superior a `flow_seconds`, mas o histórico fechado está disponível e sincronizado
- **THEN** o EA envia a request HTTP normalmente **sem** a chave `current_quote` na raiz, com `"current_quote"`, `"current_quote.bid"` e `"current_quote.ask"` em `unavailable_fields`, `window.to == sent_at`, `tick_flow.to == sent_at` e recebe HTTP 200 `no_signal` com `reason_code: "quote_unavailable"`, exibindo o aviso de possível mercado fechado e a leitura gráfica sem enviar ordem

#### Scenario: Histórico insuficiente ou inconsistente
- **WHEN** faltam candles fechados na janela, timestamps ou campos essenciais (`symbol_properties` etc.), os dados locais são inconsistentes ou o candle em formação tem OHLC inválido
- **THEN** o EA indica a deficiência e não envia o conjunto como snapshot íntegro

### Requirement: Indicadores do terminal e Daily VWAP calculada pelo EA
O EA SHALL enviar `terminal_indicators` com `source: "MetaTrader5"`, `timeframe: "M5"`, as seis strings fixas em `definitions` e `values` com de **1 a 288** barras M5 fechadas finais de `candles` (alinhadas por `timestamp`, terminando na última linha em `candles[-1]`), contendo `ema_9`, `ema_20`, `ema_50` (`iMA` `MODE_EMA` `PRICE_CLOSE`), `rsi_14` (`iRSI` 14), `atr_14` (`iATR` 14) e `daily_vwap`. A `daily_vwap` SHALL ser calculada deterministicamente pelo próprio EA em M5 sem `iCustom` nem plugin externo: preço típico `(high + low + close) / 3` ponderado por `max(tick_volume, 1)`, acumulado desde 00:00 do dia do servidor do broker com reset ao mudar o dia — para cada linha histórica usando o acumulado do **dia daquela barra** até ela, e para `forming_candle` somando as barras fechadas do dia atual ao preço típico/peso atuais da barra em formação. Indicadores individuais indisponíveis SHALL ir como `null` (nunca zero) com identificação em `unavailable_fields` (`terminal_indicators.<nome>` na linha final ou `forming_candle.indicators.<nome>` na barra viva).

#### Scenario: VWAP histórica de dois dias não se mistura
- **WHEN** a série de `terminal_indicators.values` inclui barras de dois dias distintos do servidor do broker
- **THEN** cada linha de um dia usa apenas o acumulado daquele dia até aquela barra (com reinício no início do novo dia), sem misturar preço/volume de ontem com o de hoje e sem reacumular barra recalculada a cada tick

#### Scenario: Ausência de indicador não é inventada
- **WHEN** `CopyBuffer` de um indicador falha ou `CopyRates` necessário para VWAP falha ou retorna valor inválido
- **THEN** o valor correspondente é serializado como `null` e incluído em `unavailable_fields` (`terminal_indicators.daily_vwap` ou `forming_candle.indicators.*`), sem substituir por zero

### Requirement: Backend é a única camada de análise e decisão
O EA SHALL enviar dados locais ao endpoint configurado e apresentar a resposta sem calcular direção própria. Na entrada, o backend combina indicadores e análise gráfica antes do DECISION. Com Feedback de posição ligado e posição elegível, o EA envia `position_feedback` junto ao histórico M5 para o mesmo `POST /v1/analyze` e recebe `HOLD`/`CLOSE` ou `no_signal`, nunca direção de entrada nova nesse modo.

#### Scenario: Backend devolve uma decisão válida
- **WHEN** o EA recebe uma resposta atual e compatível com o contrato, com `direction` (`BUY`/`SELL`) e `entry_type` (`MARKET`/`LIMIT`/`STOP`) dentro dos tipos enviados em `preferences.allowed_entry_types` pelo EA
- **THEN** apresenta separadamente a evidência técnica, a direção e o `entry_type` decididos pelo backend e o plano executável: para `MARKET`, entrada, stop loss e take profit derivados pelo EA da cotação viva, do stop configurado e do RR; para `LIMIT`/`STOP`, gatilho `decision.entry_price` validado (e posteriormente revalidado no envio contra a cotação viva, sem movê-lo nem converter para mercado) e SL/TP derivados pelo EA desse gatilho, do stop e do RR

#### Scenario: Backend não encontra mercado de previsão pertinente
- **WHEN** o backend não dispõe de mercado de previsão pertinente, que está fora do fluxo desta mudança
- **THEN** o backend não inventa probabilidade nem condiciona a análise técnica à pesquisa macroeconômica

#### Scenario: Serviço indisponível ou resposta inválida
- **WHEN** a consulta falha, excede timeout, ou a resposta está ausente, vencida ou incompatível
- **THEN** o painel informa a falha e fica sem sinal; não reutiliza decisão anterior como atual

### Requirement: Credenciais de provedores ficam fora do terminal
O EA SHALL usar somente o endpoint configurado do backend e SHALL não armazenar chaves secretas de notícias, Polymarket ou modelos no código distribuído nem em parâmetros do EA.

#### Scenario: Endpoint não está liberado
- **WHEN** o MetaTrader bloqueia o endereço por configuração de acesso web
- **THEN** o EA informa que o endpoint deve ser liberado e não substitui a resposta ausente por dados fictícios

### Requirement: Backend avalia o snapshot e as preferências recebidas
O backend SHALL associar cada análise ao snapshot e às preferências de risco/custo enviados pelo EA, SHALL distinguir dados ausentes, desatualizados ou inválidos antes de produzir sinal e SHALL reavaliar a atualidade do snapshot e da cotação ao concluir o processamento antes de qualquer resposta acionável.

#### Scenario: Snapshot íntegro e atual
- **WHEN** o backend recebe snapshot íntegro e atual junto às preferências válidas
- **THEN** usa ambos como entrada da análise técnica e da decisão, associando a resposta à requisição correspondente

#### Scenario: Snapshot inválido ou desatualizado
- **WHEN** os dados estão incompletos, inválidos ou fora da janela de atualidade aceita
- **THEN** o backend retorna `no_signal` ou erro estruturado sem inferir valores ausentes

#### Scenario: Snapshot envelhece durante a análise
- **WHEN** o snapshot ou a cotação ultrapassa o limite de atualidade durante as chamadas dos agentes
- **THEN** o backend não converte a decisão recebida em sinal acionável e registra o motivo de expiração dos dados

### Requirement: Evidências e fontes são apresentadas separadamente da decisão
O backend SHALL apresentar indicadores e interpretação técnica como evidências identificáveis, distintas da decisão final, e SHALL identificar sua origem e horários relevantes.

#### Scenario: Evidência disponível
- **WHEN** a análise técnica retorna indicadores ou interpretação utilizáveis
- **THEN** a resposta associa a evidência técnica à sua origem e a mantém distinta da decisão consolidada

#### Scenario: Etapa sem evidência
- **WHEN** os dados não permitem calcular ou interpretar um ou mais indicadores
- **THEN** a resposta informa essa insuficiência e não cria conteúdo ou evidência substituta
