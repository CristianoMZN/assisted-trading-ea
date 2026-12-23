# Boleta assistida para WIN e WDO

> **Migração em andamento:** os fontes do frontend estão incompletos e não foram validados no MT5. Não implante nem opere esta revisão parcial.

Expert Advisor para MetaTrader 5 e backend local Python/FastAPI. O EA captura dados do gráfico, envia snapshots por polling HTTP `POST` e apresenta a resposta. O backend calcula indicadores, consulta os agentes técnicos e de decisão no provedor LLM configurado (compatível com a API OpenAI) e valida deterministicamente o plano de risco configurado antes de retornar a direção; entrada, stop loss e take profit são derivados pelo EA no momento da execução, a partir da cotação viva, do stop configurado e do RR. A análise online não coleta notícias nem pesquisa na web; quando o contexto macro está habilitado, ela reutiliza o último relatório macroeconômico armazenado do mesmo instrumento.

## Objetivo do MVP

- Capturar candles M5 fechados do símbolo configurado (janela padrão de 24 horas, ajustável pelo operador em tempo de execução na aba **Configurações** entre 24 e 168 horas inteiras) mais o candle atual em formação (`forming_candle`), além dos dados de ticks, volume e indicadores disponíveis no terminal.
- Enviar os dados ao endpoint Python configurado pelo operador, sem chaves de provedores no terminal.
- Apresentar separadamente a resposta do backend, incluindo direção (compra, venda ou sem sinal), cenário, horário, confiança e evidências/fontes retornadas.
- Receber do backend a direção (compra ou venda); entrada, stop loss e take profit são derivados pelo EA da cotação viva, do stop loss configurado e da relação risco-retorno geométrica de 1:2 ou 1:3. O EA envia a preferência e a distância de stop; a quantidade de contratos fica ajustável pelo cliente e deve respeitar os limites do símbolo.
- Executar automaticamente uma ordem real quando a automação estiver ligada e o backend retornar decisão válida; não pedir confirmação por operação. A primeira instalação exige conferência manual do histórico; o código prevê inicialização automática após as travas.
- Deixar a quantidade de contratos configurável pelo cliente antes de ligar a automação.
- Registrar snapshot associado, resposta, decisão automática e resultado efetivo da execução sem credenciais.

## Arquitetura inicial

```text
MetaTrader 5 (EA/painel)
  ├─ candles M5 fechados da janela configurada (24 h por padrão, editável em Configurações), candle atual vivo (`forming_candle`), indicadores do terminal e ticks/volume
  ├─ polling HTTP POST configurável (30 a 300 segundos, padrão 60 s) → backend FastAPI local
  ├─ boleta por abas sem rolagem, com opção de janela interna própria dentro do MT5
  └─ decisão válida com automação ligada e gráfico sem posição/ordem → ordem a mercado ou pendente (Limit/Stop) com SL/TP
                              ├─ indicadores técnicos determinísticos
                              └─ provedor LLM compatível com a API OpenAI (padrão OpenRouter) com chave BYOK local
```

O EA coleta do MetaTrader, junto ao snapshot, os candles M5 fechados da janela (`candles`), o candle M5 atual ainda em formação num bloco separado (`forming_candle`, com OHLC vivo e `indicators` da barra 0), a cotação viva (`current_quote`, garantida com `timestamp <= sent_at`), o fluxo de ticks e a série de indicadores do terminal (`terminal_indicators`, até as últimas 288 barras fechadas): **EMA9/20/50, RSI14, ATR14 e Daily VWAP** — todos fixos por parâmetro (`iMA`/`iRSI`/`iATR`), com a **Daily VWAP calculada pelo próprio EA** (preço típico ponderado por `tick_volume` mínimo 1, reset no dia do servidor do broker, sem indicador externo `Daily_VWAP.ex5`), e não necessariamente os indicadores que o usuário desenhou visualmente na tela. A disponibilidade dos valores depende do histórico, do terminal e do broker (ausências vão como `null` em `unavailable_fields`, nunca zero inventado). Nesta versão, o conjunto de indicadores recebido pela API é fixo; incluir outros indicadores exigirá ampliar o contrato e a coleta no EA. O backend também calcula SMA5/SMA20/RSI14/ATR14 sobre os candles fechados de `candles` quando há candles suficientes (a partir de 5; completo a partir de 20, sem contar `forming_candle` nesse mínimo) e registra evidências e versões. O agente de análise gráfica usa o prompt `technical-interpretation-v8` e recebe tanto os candles fechados e indicadores quanto `forming_candle` (contexto vivo e mutável), sem confundir barra em formação com candle fechado confirmado. Os agentes interpretam os indicadores disponíveis pelas definições e valores recebidos, sem exigir que todos estejam presentes nem usar um indicador isolado como veto automático. O decisor (prompt `market-decision-v12`) propõe a direção (`BUY`/`SELL`/`NO_SIGNAL`) e o tipo de entrada (`MARKET`/`LIMIT`/`STOP`) **dentre os tipos permitidos** em `preferences.allowed_entry_types` (escolhidos na boleta), sujeito à validação determinística do plano no backend (`risk.py`). Para `LIMIT`/`STOP`, o backend calcula deterministicamente o preço-gatilho `entry_price` (Limit ancorada em suporte/resistência observados com fallback na mínima/máxima recente M5; Stop acima da máxima/abaixo da mínima recente M5), e o EA deriva SL/TP a partir dele. Se dados essenciais, provedor, armazenamento ou evidência não estiverem disponíveis, pode retornar sem sinal — nunca trocando silenciosamente o tipo escolhido. O EA envia snapshots de entrada enquanto a automação estiver ligada e não houver posição aberta nem ordem ativa/pendente no símbolo. Como opção desligada por padrão, o **Feedback de posição** (input `InpPositionFeedbackEnabled` e botão na aba **Configurações**) permite que, havendo exatamente uma posição aberta no símbolo configurado e nenhuma ordem ativa nele, a boleta continue enviando snapshots com o contexto dessa posição (`position_feedback`) para o mesmo `POST /v1/analyze`: o backend roda a análise gráfica e uma revisão cética de posição (`HOLD` manter ou `CLOSE` sair), sem pesquisa macro online e sem abrir ou aumentar posição. Com automação ligada, `CLOSE` pode fechar a posição revisada a mercado; com automação desligada, o fechamento só ocorre por clique manual em **FECHAR POSIÇÃO**. A disponibilidade de negócios/ticks e volume agressor depende do broker; campos indisponíveis são identificados como ausentes, nunca inventados.

## Limites e salvaguardas do MVP

- A automação pode iniciar automaticamente após confirmação inicial do histórico e validação das travas; cada decisão válida é executada sem confirmação por operação. Isso pode enviar ordens reais.
- Não há martingale, aumento automático de posição ou reversão. Por padrão (Feedback de posição desligado) também não há nova consulta enquanto existir posição aberta no símbolo. Com o Feedback de posição ligado, as consultas com posição aberta servem apenas para revisar a posição existente (`HOLD`/`CLOSE`): o feedback nunca abre nem adiciona contratos e nunca fecha posição em `no_signal`, erro, timeout, snapshot vencido ou dados insuficientes/parciais.
- Tipos de entrada aceitos: **à mercado** (`BUY`/`SELL`), **Limit** (`Buy Limit`/`Sell Limit`) e **Stop** (`Buy Stop`/`Sell Stop`), selecionáveis em qualquer combinação (mínimo 1) na aba **Configurações** (botões `MERCADO`/`LIMIT`/`STOP`) ou em `InpAllowedEntryTypes` (padrão `"MARKET"`). Ordens Stop Limit não são suportadas. O backend nunca substitui silenciosamente o tipo escolhido por mercado e a boleta nunca converte pendente rejeitada em ordem a mercado nem move o preço-gatilho para caber no mercado vivo.
- Bloquear envio se a resposta do backend estiver vencida, inválida, de tipo não habilitado na boleta ou incompatível, ou se preço/gatilho, volume, stop ou alvo violarem as propriedades do símbolo (tick, lado correto e distância mínima do broker contra a cotação viva no envio).
- Exigir RR geométrico 1:2 ou 1:3, distância de stop, custo de ida e volta por contrato e limite diário local em pontos-contrato. Não há limite financeiro por operação. O backend deriva o plano com a distância configurada e verifica retorno líquido, distância mínima do broker e tick; o EA deriva os níveis da cotação viva para mercado ou do `entry_price` do gatilho para ordens pendentes. A estimativa não inclui slippage.
- Ao atingir o limite diário negativo, o EA suspende automação e bloqueia novas operações, preservando posições e proteções (SL/TP) e **cancelando as ordens pendentes do próprio EA** naquele símbolo e Magic ID (para que não abram posição após a trava; pendentes manuais ou de outro Magic não são tocadas). Desligar a automação ou remover o EA não cancela pendentes já colocadas, que seguem no broker com SL/TP até expirar (prazo configurável `InpPendingOrderExpirationMinutes`, padrão 15 min, se o símbolo permitir expiração específica), disparar ou ser canceladas manualmente no MT5. A reativação manual estabelece novo marco; a virada do dia não liga automação bloqueada.
- No Strategy Tester, o EA tem um caminho isolado para exportar um snapshot histórico em JSON; ele não consulta o backend nem envia ordens. Essa saída usa dados simulados e não substitui a captura ao vivo.
- A quantidade é ajustável pelo cliente dentro do mínimo, máximo e passo de volume do símbolo.
- WIN e WDO podem aparecer com sufixos diferentes conforme o broker e o vencimento. A configuração deve mapear o nome exibido para o símbolo negociável correto.
- Verificar o retcode e o resultado da transação do servidor; retorno positivo de `OrderSend` sozinho não significa execução concluída.
- Exibir que decisões do backend, notícias, análise técnica e probabilidades de mercados de previsão não garantem resultado.
- A faixa de 50% a 70% de acerto é uma meta aspiracional de avaliação em uma amostra de operações, não uma taxa medida ou garantida nem uma probabilidade que o agente consiga afirmar para cada entrada. A estratégia deve ser avaliada com dados representativos e custos reais antes de qualquer conclusão sobre desempenho.

## Configuração inicial

- Período de coleta: sempre M5. O contrato HTTP aceita janela móvel de 24 horas a 7 dias; no EA a janela padrão inicial é 24 horas (`InpSnapshotWindowHours`) e pode ser editada em runtime na aba **Configurações** no campo **Janela de candles (horas)** (`WINDOW_HOURS`) para qualquer inteiro de **24 a 168 horas** (24, 36, 48, 72 etc.), mantido em memória na sessão (reanexar volta ao input). Alterar a janela para um valor válido invalida a recomendação atual sem desligar a automação nem mudar o timer; valor inválido mantém a última janela válida, desliga a automação e informa o motivo. Fins de semana/feriados reduzem candles fechados na janela (com menos de 20 candles fechados o backend devolve `no_signal` `insufficient_market_data` — em segunda cedo, ampliar para 72 h inclui sexta-feira).
- Estratégias de risco-retorno geométricas aceitas: 1:2 ou 1:3, selecionadas no painel e preservadas dentro de um tick.
- A API v1.5 recebe indicadores capturados pelo MT5 junto ao snapshot e retorna evidências técnicas (incluindo a leitura do agente de análise gráfica); não há pesquisa macro nem coleta RSS dentro do fluxo online. O relatório do agente de análise macroeconômica é produzido por um comando manual separado (`make macro-analysis INSTRUMENT=WDO` ou `INSTRUMENT=WIN`): o backend busca no SearXNG (`make searxng`), abre as páginas permitidas e entrega os dados brutos ao modelo macro, que sintetiza o relatório em uma única chamada sem ferramentas. Quando habilitado, esse relatório é reutilizado pela rota sem nova pesquisa.
- Mercado fechado / ausência de BID/ASK não aborta mais a captura no EA: quando o terminal não fornece BID/ASK utilizável ou a última cotação tem idade maior que a janela de polling (`flow_seconds`), o EA envia o snapshot ao backend mesmo assim, omitindo `current_quote` (e `forming_candle` se a barra já fechou) e marcando `unavailable_fields`. O backend roda a análise gráfica nos candles fechados quando habilitada, não chama o DECISION nem o revisor de posição, e devolve `no_signal` com `reason_code: "quote_unavailable"` — a boleta mostra o aviso "Sem BID/ASK (possivelmente mercado fechado; referência WDO: 9h às 19h)" e a leitura gráfica em `Fontes`, sem enviar ordem e preservando posição e SL/TP. Nunca envie ou reutilize corpo com `current_quote` antigo: se `current_quote` está presente, suas regras originais de validade continuam valendo. Nota: como a análise gráfica usa LLM, deixar a automação ligada durante a noite fora do pregão consome tokens a cada polling; para leitura sob demanda com mercado fechado, prefira automação desligada e **ANÁLISE MANUAL**.
- O backend escuta em `127.0.0.1:9000` por padrão. O timeout HTTP padrão e máximo são 30.000 ms; polling padrão de 60 segundos (intervalo editável de 30 a 300 segundos inteiros).
- Boleta por abas **sem rolagem** com botão **DESACOPLAR/ACOPLAR** no cabeçalho para trabalhar com a boleta numa janela interna própria e o gráfico de candles em outra, **ambas dentro do MT5**. Ao clicar em **DESACOPLAR**, o EA abre um novo gráfico M5 do símbolo dentro do MT5 (sem EA) e deixa a janela da boleta exibindo **somente a interface da boleta** (`CHART_SHOW=false`), sem mover nem duplicar a instância do EA; basta usar **Janela → Lado a lado vertical** uma vez para ajustar tamanho e posição das duas de forma independente dentro do MT5. Clicar em **ACOPLAR** devolve os candles à janela da boleta e fecha só o gráfico extra que o botão abriu (o EA nunca desacopla janela para fora do MT5). O input `InpDedicatedBoletaWindow` (padrão `false`) também permite já iniciar uma janela dedicada só à boleta: **Início** (botões de ligar/desligar automação, análise manual e aplicar análise, além de status e confirmação inicial do histórico), **Configurações** (RR, Stop máximo em pontos enviado como `stop_distance_points`, custo por contrato ida e volta, contratos, polling em segundos, perda diária, **Janela de candles (horas)** em `WINDOW_HOURS`, os três botões independentes de **tipos de ordem permitidos** `MERCADO`/`LIMIT`/`STOP` — `allowed_entry_types` — e o botão **Feedback de posição**; continuam 7 cartões sem rolagem, com tudo visível em `CHART_HEIGHT_IN_PIXELS` ≥ 614 px) e **Ajuda** (resumo de uso e configuração numa única tela; detalhes completos no `INSTALL.md`). Entrada conforme o tipo escolhido pelo backend dentre os permitidos: a mercado (SL/TP da cotação viva) ou pendente Limit/Stop (gatilho `entry_price` calculado deterministicamente pelo backend, revalidado contra a cotação viva, com SL/TP derivados do gatilho).
- Limites: propriedades de volume/preço e tick do broker, stop de 10 pontos de mercado (1 ponto = 1,0 unidade de preço), custo padrão de 6 por contrato, 1 contrato inicial e perda diária padrão de 15 pontos-contrato. Não existe limite financeiro por operação.

## Iniciar o backend local

Na primeira execução, prepare o ambiente, instale as dependências e configure o arquivo local `.env`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edite .env, configure AGENT_*_ENABLED, os modelos dos agentes e OPENAI_API_KEY
```

Depois, na raiz do repositório, aplique as migrações e inicie o servidor:

```bash
make migrate
make backend  # primeiro plano; Ctrl+C encerra
```

Consulte `GET /health`; `InpBackendUrl` já vem preenchido com `http://127.0.0.1:9000/v1/analyze` e pode ser alterado nas propriedades do EA se necessário. Para debug, o backend grava automaticamente no SQLite uma tabela de logs HTTP (`http_request_logs`) com timestamp de recebimento, endpoint, método/tipo, headers (omitindo autenticação/cookies), corpo da request, status, headers e corpo da response — inclusive para respostas 422/400/404/503 — sem criar rotas novas e sem alterar as respostas. Rode `make migrate` para criar essa tabela e consulte as queries prontas em [`backend/README.md`](backend/README.md#logs-http-locais-de-debug-http_request_logs). Retenção padrão de `HTTP_REQUEST_LOG_RETENTION_DAYS` = **31 dias** (aceita de 1 a 3650 dias). O terminal MT5 precisa permitir `http://127.0.0.1:9000` em **Ferramentas → Opções → Expert Advisors**. Configure no `.env` local as flags `AGENT_DECISION_ENABLED` e `AGENT_TECHNICAL_INTERPRETATION_ENABLED` (agentes online, compartilhadas pela revisão de Feedback de posição), `AGENT_MACRO_CONTEXT_ENABLED` (habilita o relatório do agente macro persistido), os modelos `OPENAI_MODEL_DECISION` (também usado pelo feedback, salvo override opcional em `OPENAI_MODEL_POSITION_FEEDBACK`), `OPENAI_MODEL_TECHNICAL_INTERPRETATION` e `OPENAI_MODEL_MACRO_ANALYSIS`, e a chave do provedor (`OPENAI_API_KEY`); para usar outro provedor compatível com a API OpenAI, aponte `OPENAI_API_BASE_URL` para a base dele. Esse arquivo é ignorado pelo Git. Nenhuma pesquisa macro roda dentro de `POST /v1/analyze`. Veja [backend/README.md](backend/README.md) para variáveis, erros e detalhes da persistência.

## Comandos úteis

Execute os comandos na raiz do repositório, após criar `.venv` e instalar `requirements.txt`:

| Comando | Função |
| --- | --- |
| `make help` | Lista os alvos disponíveis. |
| `make backend` | Inicia o backend local em primeiro plano; encerre com `Ctrl+C`. |
| `make migrate` | Aplica as migrações pendentes ao banco configurado. |
| `make test` | Executa a suíte Python completa com `unittest`. |
| `make deploy-mt5` | Faz backup e substitui o conteúdo de `MQL5/Experts` da instalação configurada pelos fontes do projeto. |

**Atenção:** `make deploy-mt5` substitui a pasta `MQL5/Experts` inteira após criar um backup; confira o destino antes de executá-lo. Os fontes `.mq5` ainda precisam ser compilados no MetaEditor.

## Instalar e importar no MetaTrader 5

1. No MetaTrader 5 desktop, selecione **Arquivo → Abrir pasta de dados**. Essa é a pasta da instância em que o EA precisa aparecer.
2. Abra `MQL5/Experts` dentro dessa pasta e copie para lá a pasta `AssistedTradingEA` deste repositório, mantendo juntos `AssistedTradingEA.mq5`, `AssistedTradingEA.ex5` (quando já compilado) e a subpasta `Include` com os arquivos `.mqh`.
3. Abra o MetaEditor a partir dessa instância do terminal com **F4**. Abra `MQL5/Experts/AssistedTradingEA/AssistedTradingEA.mq5` da pasta de dados do terminal.
4. No seletor de arquitetura ao lado do botão **Compilar**, escolha **X64 Regular** e compile com **F7**. Essa opção prioriza compatibilidade com diferentes processadores. Confira a aba **Erros**: a compilação precisa terminar sem erros e criar `AssistedTradingEA.ex5` na mesma pasta do `.mq5`.
5. Volte ao MetaTrader. No **Navegador**, clique com o botão direito em **Consultor expert** e escolha **Atualizar**. Expanda `Consultor expert → AssistedTradingEA`; o EA deve aparecer como um item abaixo dessa pasta.
6. Abra um gráfico do instrumento pretendido, por exemplo, dando dois cliques em `WDOF27` na Observação do Mercado, e selecione o período **M5**.
7. Arraste o item `AssistedTradingEA` do Navegador para o gráfico. Nas entradas, configure `InpLogicalInstrument` (WIN/WDO), `InpBrokerSymbol` com o nome exato do broker, a URL completa da API, `InpPollingIntervalSeconds` (30 a 300 s), quantidade e limite de perda. Na boleta em execução, os parâmetros de análise, risco e polling ficam na aba **Configurações**.
8. Os defaults são stop de 10 pontos de mercado (`stop_distance_points`, exibido como "Stop máximo (pontos)"), RR 1:2, custo 6 por contrato na ida e volta, limite diário 15 pontos-contrato, volume 1, polling de 60 segundos e tipo de entrada inicial `MARKET` (`InpAllowedEntryTypes="MARKET"`, editável na aba Configurações), com expiração de pendentes de 15 minutos (`InpPendingOrderExpirationMinutes`). Confira tarifas e limites do broker antes de usar. Para testar somente a interface, configure `InpUseFixture=true` e `InpFixtureNoSignal=true`. A fixture mostra um estado de teste, não chama o backend e não envia ordens. Depois, volte `InpUseFixture=false`.

O terminal precisa ter a URL do backend liberada em **Ferramentas → Opções → Experts → Relacione no quadro abaixo as URL que deseja permitir a função WebRequest**. O checkbox de DLL não é necessário. A primeira instalação requer conferência e confirmação do histórico (botão **CONFIRMAR** na aba **Início**); após essa etapa, a automação pode iniciar automaticamente se as travas permitirem.

**Importante:** compilar o arquivo na pasta do repositório não instala o EA na instância do MetaTrader. Copie a pasta para a pasta de dados do terminal e compile a cópia dali; isso garante que o MetaEditor e o Navegador estejam usando a mesma instância. A migração do EA para 1.5, a interface por abas sem rolagem com janela interna dedicada opcional (`InpDedicatedBoletaWindow`), o Feedback de posição e os tipos de entrada Limit/Stop (ordens pendentes) ainda não foram validados no MetaEditor/MT5 do usuário. O backend incluído roda localmente e expõe o contrato v1.5 em `POST /v1/analyze`.

## Referências técnicas

- MQL5 `WebRequest`: requer liberar os endereços nas opções do terminal, é síncrono e não funciona no Strategy Tester. [Documentação](https://www.mql5.com/en/docs/network/webrequest)
- MetaEditor: **X64 Regular** usa o conjunto básico de instruções e oferece compatibilidade ampla; AVX/AVX2/AVX512 exigem suporte do processador. [Documentação de compilação](https://www.metatrader5.com/en/metaeditor/help/development/compile)
- MQL5 `OrderSend`: retorno `true` não confirma execução; é necessário verificar o código de retorno e a transação. [Documentação](https://www.mql5.com/en/docs/trading/ordersend)
- MetaTrader 5: use os dados disponíveis da instância e do broker para validar símbolo, volume, tick size e distância mínima de stops.

Guia de instalação, configuração e ativação: [`MQL5/Experts/AssistedTradingEA/INSTALL.md`](MQL5/Experts/AssistedTradingEA/INSTALL.md).

EA experimental sem LLM para comparação de estratégias locais: [`MQL5/Experts/AutomaticPosition/README.md`](MQL5/Experts/AutomaticPosition/README.md).
