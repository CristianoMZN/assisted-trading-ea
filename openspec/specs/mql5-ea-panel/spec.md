# mql5-ea-panel Specification

## Purpose

Apresenta no MetaTrader 5, organizado nas abas fixas sem rolagem Início, Configurações e Ajuda e opcionalmente em uma janela interna própria da boleta dentro do MT5 (independente do gráfico de candles), o estado da captura e da decisão recebida do backend, os controles operacionais e o estado da automação e da execução.

## Requirements

### Requirement: Exportação isolada de snapshot no Strategy Tester
No Strategy Tester, o EA SHALL tentar gravar um snapshot histórico usando a mesma montagem do contrato, sem consultar o backend ou enviar ordens; o arquivo SHALL ser identificado como saída de teste e permanecer na pasta do agente. Otimizações SHALL ser recusadas.

#### Scenario: Snapshot histórico disponível
- **WHEN** o testador fornece histórico e propriedades válidas para a captura
- **THEN** o EA grava um arquivo JSON identificado por request_id e informa seu nome no diário

#### Scenario: Dados indisponíveis
- **WHEN** os dados ou a gravação não estão disponíveis
- **THEN** o EA informa a falha e não envia solicitação HTTP nem ordem

### Requirement: EA apresenta painel de análise e boleta
O EA SHALL organizar a interface nas abas fixas **Início**, **Configurações** e **Ajuda**. A aba **Início** SHALL mostrar símbolo, M5, a janela vigente em horas (`g_snapshot_window_hours`, inicializada por `InpSnapshotWindowHours` de 24 a 168 h, padrão 24 h), decisão (compra, venda ou sem sinal), cenário/motivo, horário, confiança, RR, estado operacional e diário, botão de confirmação de histórico e botões principais, destacando os níveis derivados da cotação atual. **Configurações** reúne os campos editáveis (incluindo **Janela de candles (horas)** `WINDOW_HOURS`); **Ajuda** traz instruções de uso e configuração.

#### Scenario: Análise disponível
- **WHEN** uma resposta válida é recebida para o símbolo configurado
- **THEN** a aba Início apresenta a decisão e o plano executável (entrada pela cotação atual, stop loss e take profit derivados do stop e do RR configurados) com os campos de evidência e horário retornados, em uma área de recomendação claramente identificada

#### Scenario: Nenhuma análise válida
- **WHEN** ainda não existe análise válida para a configuração atual
- **THEN** o painel mostra sem sinal e não reaproveita direção ou boleta anterior como atual

#### Scenario: Resposta sem sinal ou falha operacional
- **WHEN** o backend retorna `no_signal` ou a consulta falha
- **THEN** o painel exibe o motivo da ausência de oportunidade ou o erro de serviço em estado distinto, sem apresentá-lo como recomendação

#### Scenario: Seleção da aba Ajuda
- **WHEN** o operador seleciona a aba Ajuda
- **THEN** o painel exibe textos explicativos de uso e configuração da ferramenta sem iniciar análise, alterar automação, confirmar histórico nem enviar ordem

### Requirement: EA respeita símbolo configurado
O EA SHALL permitir mapear WIN ou WDO ao nome negociável usado pelo servidor do broker e SHALL indicar qual símbolo é capturado e negociado.

#### Scenario: Símbolo com sufixo do broker
- **WHEN** o operador configura o nome negociável correspondente a WIN ou WDO
- **THEN** captura, requisição, resposta e boleta usam esse símbolo mapeado

#### Scenario: Mapeamento ausente ou inválido
- **WHEN** WIN ou WDO não pode ser mapeado a um símbolo disponível no terminal
- **THEN** o EA não envia captura nem apresenta recomendação acionável para outro símbolo e informa o problema

### Requirement: EA informa limitações e falhas operacionais
O EA SHALL comunicar indisponibilidade de dados, serviço, resposta vencida e bloqueio de negociação sem apresentá-los como recomendação.

#### Scenario: Serviço externo indisponível
- **WHEN** consulta ao backend falha ou excede o timeout
- **THEN** painel identifica indisponibilidade e mantém o estado sem sinal até obter resposta válida

#### Scenario: Terminal ou símbolo sem dados locais
- **WHEN** não há candles suficientes para a janela solicitada ou dados essenciais de ticks/volume
- **THEN** painel informa os dados ausentes e não envia uma captura declarada como completa

### Requirement: Automação e polling são controláveis pelo cliente
O painel SHALL refletir o estado inicial configurado no código-fonte (ligado por padrão) e permitir ligar/desligar a automação na aba **Início** por botão que alterna os rótulos **LIGAR AUTOMAÇÃO** e **DESLIGAR AUTOMAÇÃO**. SHALL expor na aba **Configurações** o polling em segundos (inteiro de 30 a 300 s, padrão 60 s, input `InpPollingIntervalSeconds`) e mostrar exposição/pausa na aba **Início**. Não SHALL oferecer botão de polling manual imediato.

#### Scenario: Automação ativada
- **WHEN** a automação é iniciada com configurações válidas
- **THEN** o painel identifica automação ativa (botão em estado ligado com rótulo "DESLIGAR AUTOMAÇÃO" e status ativo) e mostra o intervalo em segundos

#### Scenario: Automação desativada pelo botão da aba Início
- **WHEN** o operador aciona o botão com automação ligada
- **THEN** o EA desliga a automação, impede novas ordens automáticas, preserva posições e SL/TP existentes e passa a permitir as ações manuais elegíveis

#### Scenario: Posição aberta
- **WHEN** existe posição ou ordem ativa no símbolo configurado e o Feedback de posição está desligado ou há ordem ativa
- **THEN** o painel informa que o polling está pausado até cessar a exposição/ordem

#### Scenario: Posição aberta com Feedback de posição ligado
- **WHEN** existe posição aberta no símbolo e o Feedback de posição está ligado
- **THEN** o painel informa o modo de feedback ativo (revisão automática a cada intervalo quando a automação está ligada, ou revisão manual quando desligada) e deixa explícito que nenhuma entrada nova será aberta

#### Scenario: Intervalo de polling em segundos válido
- **WHEN** o operador informa um número inteiro de 30 a 300 no campo Polling (segundos) da aba Configurações e conclui a edição
- **THEN** o EA atualiza o intervalo local e reposiciona o timer para esse valor em segundos, sem invalidar uma recomendação vigente

#### Scenario: Intervalo de polling inválido
- **WHEN** o operador informa valor abaixo de 30, acima de 300, fracionário ou não numérico no campo Polling (segundos)
- **THEN** o EA desliga a automação, mostra o motivo no status e não agenda novas consultas com esse valor

### Requirement: Painel configura preferências de risco e custo
Na aba **Configurações**, o painel SHALL configurar RR, stop, custo, contratos, perda diária local, polling local, janela de candles local (`WINDOW_HOURS`), tipos permitidos (`ENTRY_MARKET`/`ENTRY_LIMIT`/`ENTRY_STOP` em `CONFIG_SECTION`) e feedback (`POSITION_FEEDBACK` em `CONFIG_INFO_SECTION`), com 7 cartões e tudo visível em `CHART_HEIGHT_IN_PIXELS` ≥ 614 px. Perda diária, polling, janela (`window_hours` local usada em `window.from`/`window.to`, nunca em `preferences`) e feedback não vão em `preferences`; tipos permitidos vão em `preferences.allowed_entry_types` na ordem `MARKET`, `LIMIT`, `STOP`.

#### Scenario: Geometria interna de Configurações sem sobreposição
- **WHEN** `PanelBuildContent` monta o cartão `CONFIG_SECTION` e `CONFIG_INFO_SECTION`
- **THEN** `CONFIG_SECTION` fica em `cy=4, natural_h=392` e `CONFIG_INFO_SECTION` em `cy=400, natural_h=116`, e os 7 campos (`RR`, `STOP_LOSS`, `ROUND_TRIP_COST`, `VOLUME`, `INTERVAL`, `DAILY_LOSS`, `WINDOW_HOURS`) usam `base_cy = 26 + i * 44` para `i=0..6` (label em `base_cy`, edit de 24 px em `base_cy-3`, nota de 13 px em `base_cy+22`; `WINDOW_HOURS` tem `base_cy=290` e última nota terminando em `cy=325`), `ENTRY_TYPE_LABEL` fica em `cy=330`, os botões em `cy=348, h=24` com `x=26/180/334` e `w=148` (`MERCADO: SIM/NÃO`, `LIMIT: SIM/NÃO`, `STOP: SIM/NÃO`) e `ENTRY_TYPE_NOTE` em `cy=376` (terminando em 389), tudo dentro de `cy=4..396` e `x` até 492 sem sobreposição; dentro de `CONFIG_INFO_SECTION` (`cy=400..516`) `CONFIG_INFO_1..3` ficam em `cy=406/424/442` e `POSITION_FEEDBACK` em `cy=464, h=26` sem sobrepor os textos

#### Scenario: Preferências válidas
- **WHEN** o operador define valores válidos para os parâmetros
- **THEN** o painel apresenta as configurações e o EA envia apenas as preferências de análise ao backend

#### Scenario: Preferência ausente ou inválida
- **WHEN** um valor obrigatório está ausente, fora do intervalo permitido ou não representa configuração válida
- **THEN** o painel identifica o campo e impede a ativação da automação

#### Scenario: Alteração de parâmetro de risco, janela ou volume após análise
- **WHEN** o operador altera RR, stop, custo por contrato, contratos, perda diária ou janela (`WINDOW_HOURS`) depois de uma análise
- **THEN** o EA invalida a recomendação atual quando houver mudança efetiva de valor e exige nova análise antes de aplicar ordem (mudança válida de janela não desliga automação nem altera timer)

### Requirement: Janela de candles editável em tempo de execução (`WINDOW_HOURS`)
O campo `WINDOW_HOURS` (rótulo `Janela de candles (horas):`) na aba **Configurações** SHALL ser o sétimo campo numérico, inicializado por `InpSnapshotWindowHours` (padrão 24, faixa 24–168 horas inteiras) em `g_snapshot_window_hours`, mantido apenas em memória durante a sessão e restaurado a `InpSnapshotWindowHours` ao reanexar/reiniciar o EA. A janela usada em `BuildMarketSnapshot` (em `RunAnalysis` e `ExportTesterSnapshot`), nos logs de captura e no texto `SYMBOL` de Início SHALL ser `g_snapshot_window_hours`. A leitura da edição (`PanelReadWindowHours`) SHALL aceitar somente inteiros de 24 a 168.

#### Scenario: Edição válida da janela invalida análise e preserva automação
- **WHEN** o operador informa novo inteiro de 24 a 168 horas (ex.: 24, 36, 48, 72) diferente de `g_snapshot_window_hours` e conclui a edição de `WINDOW_HOURS`
- **THEN** `g_snapshot_window_hours` passa ao novo valor, `InvalidateAnalysisForChangedSettings()` invalida a recomendação exibida, o evento `window_hours_changed` é gravado e o próximo snapshot usa essa duração em `window` — sem ligar/desligar automação, reposicionar timer, confirmar histórico, chamar backend ou enviar/cancelar ordens (valor igual ao atual apenas confirma no status sem invalidar)

#### Scenario: Edição inválida da janela mantém último valor válido e desliga automação
- **WHEN** o operador informa valor menor que 24, maior que 168, fracionário ou não numérico em `WINDOW_HOURS`
- **THEN** `g_snapshot_window_hours` permanece no último valor válido, o texto da caixa de edição é restaurado para esse valor (`PanelSetText`), a análise exibida é invalidada, a automação é desligada (`g_automation_enabled = false` e `PanelSetAutomation(false)`), o evento `window_hours_change_rejected` é gravado e o status mostra a mensagem de faixa (preservada sem sobrescrita pelo bloco final de transição de automação)

#### Scenario: Alternar tipo permitido altera apenas cardápio e invalida recomendação
- **WHEN** o operador clica em um botão `ENTRY_MARKET`/`ENTRY_LIMIT`/`ENTRY_STOP` resultando em máscara diferente e não nula
- **THEN** `g_allowed_entry_types_mask` muda para a nova máscara, `PanelSetEntryTypes` atualiza textos `SIM`/`NÃO` e cores sem redesenhar layout (`PanelApplyChrome`/`OBJPROP_TIMEFRAMES`/`OBJPROP_YDISTANCE` não são tocados), `InvalidateAnalysisForChangedSettings()` invalida a recomendação e o evento `entry_types_changed` é registrado, sem ligar/desligar automação, confirmar histórico, chamar backend, enviar ou cancelar ordens

#### Scenario: Desligar o último tipo permitido é recusado
- **WHEN** apenas um tipo está `SIM` e o operador clica nesse último botão para desligá-lo
- **THEN** `PanelHandleChartEvent` sinaliza `entry_types_min_blocked` e restaura o visual da máscara sem alterar `entry_types_mask`; `OnChartEvent` grava `entry_types_change_rejected`, mostra `Pelo menos um tipo de ordem deve permanecer habilitado` no status e retorna sem invalidar análise nem alterar automação

### Requirement: Boleta inicia com os valores operacionais definidos
Na ausência de edição, o EA SHALL iniciar com timeout 30.000 ms, stop 10 pontos de mercado, custo 6, limite diário 15 pontos-contrato, 1 contrato, polling 60 s, janela de candles 24 h (`InpSnapshotWindowHours = 24`), `InpAllowedEntryTypes = "MARKET"` e `InpPendingOrderExpirationMinutes = 15` (faixa 1–240). `InpAllowedEntryTypes` inválido (máscara 0) ou expiração fora de 1–240 informa o motivo no status e impede automação, sem cair silenciosamente em `MARKET`.

#### Scenario: Configuração padrão carregada
- **WHEN** o EA inicia sem alterações dos campos pelo operador
- **THEN** o painel apresenta timeout 30 s, stop 10 pontos, custo 6, limite diário 15 pontos-contrato, 1 contrato, polling 60 s e botões `MERCADO: SIM`, `LIMIT: NÃO`, `STOP: NÃO`

#### Scenario: Operador altera configuração
- **WHEN** o operador define valores válidos nas propriedades ou na aba Configurações
- **THEN** os valores efetivos substituem os padrões e são usados na captura, validação de risco e polling correspondentes

### Requirement: Consulta HTTP distingue resposta e falha de transporte
O EA SHALL aguardar até o timeout configurado pela resposta, SHALL manter um único pedido de análise em andamento e SHALL distinguir status HTTP de falhas reportadas pela plataforma. O registro de erro SHALL incluir `request_id` e evidência diagnóstica disponível sem credenciais.

#### Scenario: Análise demora mas termina dentro do timeout
- **WHEN** o backend conclui a análise antes do limite de 30 segundos
- **THEN** a boleta aguarda e apresenta a resposta correlacionada, inclusive `no_signal` HTTP 200

#### Scenario: Timeout ou falha de transporte
- **WHEN** a resposta não chega antes do timeout ou o transporte falha
- **THEN** a boleta mostra falha de comunicação, registra o `request_id` e dados diagnósticos disponíveis, sem classificar erro da plataforma como status HTTP

#### Scenario: Consulta já está em andamento
- **WHEN** o operador tenta iniciar outra análise antes de terminar a consulta atual
- **THEN** o painel desabilita ou rejeita a ação e não envia uma segunda requisição

#### Scenario: Backend termina após timeout do cliente
- **WHEN** o cliente deixa de aguardar e o backend continua a análise
- **THEN** o EA não repete automaticamente a requisição e mantém identificadores que permitam correlacionar o resultado tardio

### Requirement: Ações do painel explicam seus efeitos
O painel SHALL concentrar as ações principais na aba **Início** com rótulos legíveis sem corte e explicar uso, configuração e confirmação inicial na aba **Ajuda**. A confirmação inicial SHALL ter botão **CONFIRMAR** na aba **Início**. Trocar de aba, ajustar o layout, reacoplar a janela ao MT5 ou abrir a Ajuda SHALL NOT confirmar histórico, consultar backend, alterar automação, invalidar análise ou enviar ordens.

#### Scenario: Confirmação inicial do histórico
- **WHEN** a confirmação é mostrada ao operador
- **THEN** o botão tem rótulo “CONFIRMAR” no bloco de segurança da aba Início e a aba Ajuda explica o marco diário e que a automação pode ser liberada após as travas

#### Scenario: Abrir a aba Ajuda ou alternar abas
- **WHEN** o operador seleciona a aba Ajuda ou alterna entre abas
- **THEN** apenas a visualização da interface muda, sem confirmar histórico, consultar backend, habilitar/desabilitar automação, invalidar análise ou enviar ordem

#### Scenario: Confirmação aceita ou bloqueada
- **WHEN** o operador confirma o histórico
- **THEN** o painel informa sucesso ou apresenta o motivo explícito de bloqueio, sem deixar o clique parecer inerte

### Requirement: Painel apresenta motivo de não operar
Quando o backend retorna `no_signal`, o painel SHALL apresentar o código e a explicação operacional retornados sem tratar a resposta como boleta executável.

#### Scenario: Backend retorna motivo de não operação
- **WHEN** a resposta atual é `no_signal` com motivo estruturado
- **THEN** o painel exibe esse motivo e não prepara uma ordem

### Requirement: Painel apresenta bloqueio de perda diária
O painel SHALL mostrar na aba **Início** o resultado realizado diário em pontos-contrato, o limite configurado e o estado de automação após o limite ser atingido.

#### Scenario: EA alcança o limite diário
- **WHEN** o resultado das operações fechadas gerenciadas atinge o limite diário
- **THEN** o painel informa que a automação foi desligada, sem afirmar que posições foram fechadas

#### Scenario: Novo dia de operação
- **WHEN** inicia um novo dia do servidor
- **THEN** o painel atualiza o resultado e permite ao cliente reativar a automação manualmente

### Requirement: Painel permite solicitar análise manual
Na aba **Início**, o painel SHALL permitir que o operador solicite uma análise sob demanda pelo botão **ANÁLISE MANUAL** e SHALL identificar o estado da consulta e apresentar seu resultado quando a chamada terminar.

#### Scenario: Solicitar análise com automação desligada
- **WHEN** não há posição ou ordem ativa no símbolo, nenhuma consulta está em andamento e o operador aciona o botão Análise manual na aba Início
- **THEN** o EA captura e envia um snapshot pelo contrato de backend configurado, exibe o estado de processamento e aguarda a resposta sem enviar uma ordem automaticamente

#### Scenario: Consulta manual em andamento ou automação ligada
- **WHEN** uma consulta manual já está em andamento ou a automação está ligada
- **THEN** o painel impede uma nova consulta manual e informa o estado que impede a ação

#### Scenario: Posição ativa com feedback desligado ou ordem ativa impede análise manual
- **WHEN** existe posição para o símbolo configurado com Feedback de posição desligado, ou existe ordem ativa/pendente no símbolo
- **THEN** o EA não envia o snapshot manual e informa que a análise está indisponível enquanto houver exposição ou ordem ativa; sem posição aberta e com pendente ativa, o painel mostra os dois botões manuais desabilitados com rótulo `ORDEM PENDENTE ATIVA` e `POSITION`/`POLL` exibem o resumo da ordem pendente (`active_order_summary`)

#### Scenario: Painel apresenta recomendação pendente Limit ou Stop
- **WHEN** chega resposta `actionable` com `entry_type` `LIMIT` ou `STOP` e `entry_price` alinhado ao tick
- **THEN** o painel mostra `Decisão: <BUY LIMIT|SELL LIMIT|BUY STOP|SELL STOP> · RR ...`, `Gatilho ... | SL ... | TP ...` calculados por `PanelPendingLevelsPreview` a partir de `analysis.entry_price` (fixo, não recalculado da cotação viva), distância da referência viva por `PanelPendingDistancePreview` e botão habilitado com rótulo `COLOCAR ORDEM PENDENTE` (nos demais requisitos de habilitação iguais a `APLICAR ANÁLISE`)

#### Scenario: Revisão manual de posição com feedback ligado
- **WHEN** há exatamente uma posição no símbolo, nenhuma ordem ativa, Feedback de posição ligado e automação desligada
- **THEN** o botão de análise mostra **REVISAR POSIÇÃO** e solicita revisão manual sem fechar automaticamente; uma recomendação `CLOSE` vigente habilita o botão **FECHAR POSIÇÃO**, enquanto `HOLD` mantém o segundo botão desabilitado (`MANTER POSIÇÃO · SEM ORDEM`) e ausência de `CLOSE` vigente o mantém desabilitado

#### Scenario: Painel apresenta resultado de Feedback de posição
- **WHEN** chega resposta válida `status: "position_feedback"`
- **THEN** o painel mostra `Feedback: MANTER posição (HOLD)` ou `Feedback: SAIR da posição (CLOSE)` com cenário, confiança e validade no cartão de recomendação e textos de níveis específicos de manutenção/saída (sem níveis de entrada nova), nunca enviando ordem de entrada a partir desse estado

### Requirement: Painel em abas fixas sem rolagem
O conteúdo de cada aba SHALL ser organizado em cartões fixos compactos (7 cartões no total: 4 em Início, 2 em Configurações e 1 em Ajuda), visíveis integralmente em janela interna com `CHART_HEIGHT_IN_PIXELS` de pelo menos 614 px sem nenhuma forma de rolagem (sem barra lateral, polegar, botões de rolagem, offset de rolagem ou tratamento de roda do mouse pelo EA). A altura e o espaçamento interno de cada cartão SHALL permanecer fixos (cada item guarda `offset_y` relativo ao seu cartão, sem sobreposição); apenas a posição vertical dos cartões SHALL ser recalculada pela distribuição por altura disponível (`PanelComputeGroupPositions` via `PanelApplyChrome`), distribuindo vãos entre cartões (piso 2 px; bônus limitado a 28 px por vão) e centralizando o excedente quando houver altura sobrando. `PanelUpdate` SHALL NOT executar layout, chamar `PanelApplyChrome`/`PanelComputeGroupPositions`, escrever `OBJPROP_YDISTANCE`/`OBJPROP_XDISTANCE` nem alterar `OBJPROP_TIMEFRAMES`, atualizando apenas textos, cores e estados alterados com um único redraw. Posições de itens (`OBJPROP_YDISTANCE` com cache `applied_y`), visibilidade (`OBJPROP_TIMEFRAMES = OBJ_NO_PERIODS` em itens de abas inativas ou fora da altura visível, escrita só em mudança) e altura da moldura `BG` SHALL ser aplicadas apenas na criação, na troca de aba, em `CHARTEVENT_CHART_CHANGE` ou no clique de ajuste (`PanelApplyChrome`). O EA SHALL NOT habilitar, desabilitar ou restaurar `CHART_EVENT_MOUSE_WHEEL` e SHALL NOT tratar `CHARTEVENT_MOUSE_WHEEL`. Eventos de navegação tratados por `PanelHandleNavigationEvent` SHALL retornar imediatamente de `OnChartEvent` sem executar lógica operacional, permitindo apenas a gravação de `g_status` a partir de `g_panel_action_message` (com limpeza da mensagem e um único `UpdatePanel()`) quando o botão de janela gerar feedback. Na inicialização (`PanelCreate`), `PanelDeleteAllObjects()` SHALL apagar todos os objetos do gráfico com prefixo `ATEA_` **antes** de `PanelBuildContent` (e também ser usado por `PanelRemove`), removendo resíduos como objetos `ATEA_SCROLL_*` de versões anteriores restaurados do perfil/template ou deixados por encerramento sem `OnDeinit`. Em `OnInit` fora do Strategy Tester, o EA SHALL registrar `Print` indicando interface por abas sem rolagem e a data/hora da compilação via `TimeToString(__DATETIME__, TIME_DATE|TIME_MINUTES|TIME_SECONDS)` (sem usar `__TIME__`, inexistente no MQL5). A aba **Ajuda** SHALL apresentar um resumo em uma única tela sem rolagem, com o texto detalhado mantido em `INSTALL.md`.

#### Scenario: Limpeza de objetos órfãos ao iniciar a boleta
- **WHEN** o gráfico contém objetos `ATEA_*` antigos (incluindo `ATEA_SCROLL_*` de perfil/template salvo) e o EA inicia
- **THEN** `PanelCreate` executa `PanelDeleteAllObjects()` antes de criar os objetos novos, deixando no gráfico apenas os objetos da interface atual

#### Scenario: Conteúdo completo sem rolagem em janela adequada
- **WHEN** a janela interna tem `CHART_HEIGHT_IN_PIXELS` igual ou superior a 614 px e qualquer uma das abas é selecionada
- **THEN** todos os controles da aba Início, os sete campos numéricos de Configurações (incluindo `WINDOW_HOURS`), os três botões de tipos de ordem permitidos e o botão de Feedback de posição, ou o resumo completo da Ajuda ficam visíveis sem rolar, sem sobreposição e sem objetos de barra de rolagem

#### Scenario: Janela abaixo de 614 px oculta apenas itens inferiores sem sobreposição
- **WHEN** a janela interna tem altura entre a necessária para Início/Ajuda e abaixo de 614 px com a aba Configurações selecionada
- **THEN** apenas os itens de Configurações cuja base ultrapassa `chart_height - 14` (primeiro `POSITION_FEEDBACK` e, conforme a altura, itens acima dele) ficam com `OBJ_NO_PERIODS` e reaparecem ao ampliar, sem sobreposição, sem rolagem e sem chamar `PanelApplyChrome` em `PanelUpdate`

#### Scenario: Redimensionamento independente redistribui espaço sem sobreposição
- **WHEN** a janela interna onde está a boleta tem sua altura alterada para cima ou para baixo
- **THEN** os vãos entre os cartões são ajustados (e o bloco centralizado quando sobra altura) mantendo alturas e deslocamentos internos de cada cartão inalterados, reexibindo itens que antes estavam fora da altura visível e atualizando `OBJPROP_YDISTANCE` apenas onde o alvo mudou

#### Scenario: Roda do mouse não movimenta nem aciona a boleta
- **WHEN** o operador gira a roda do mouse com o cursor sobre a boleta
- **THEN** o conteúdo não se desloca, nenhuma rolagem ocorre e nenhuma ação operacional, análise ou ordem é disparada

#### Scenario: Janela muito baixa sem rolagem
- **WHEN** a janela é redimensionada para altura visível menor que o conteúdo compacto da aba ativa
- **THEN** a moldura acompanha a altura visível e apenas itens fora da área visível ficam ocultos por `OBJ_NO_PERIODS`, sem oferecer rolagem e sem executar layout em `PanelUpdate` posterior

#### Scenario: Controles de abas inativas não são acionáveis
- **WHEN** o operador está em uma aba diferente de **Início** ou **Configurações**
- **THEN** botões de automação/análise/aplicação/confirmação e campos editáveis das abas inativas não estão desenhados no gráfico e não recebem eventos de clique ou edição

#### Scenario: Preservação de estado e economia ao alternar abas
- **WHEN** o operador alterna abas após obter uma recomendação ou editar campos
- **THEN** o EA preserva a recomendação atual, os textos em edição e aplicados e o estado da automação, sem disparar consulta nem ordem no evento de navegação

### Requirement: Botão DESACOPLAR/ACOPLAR separa e reúne boleta e candles dentro do MT5
O cabeçalho fixo SHALL oferecer em todas as abas o botão `DOCK`, rotulado **DESACOPLAR** quando `g_separation_active` for falso e `CHART_IS_DOCKED` verdadeiro, e **ACOPLAR** nos demais casos (sincronizado por `PanelSyncDockButton`). Ao clicar em **DESACOPLAR**, o EA SHALL abrir um novo gráfico de candles M5 do símbolo configurado dentro do MT5 via `ChartOpen(ConfiguredSymbol(), PERIOD_M5)` (sem EA anexado nesse gráfico novo), salvar `CHART_SHOW`, `CHART_COLOR_BACKGROUND` e `CHART_FOREGROUND` originais do hospedeiro (se ainda não salvos em `g_host_props_saved`) e isolar a janela hospedeira como boleta pura (`CHART_SHOW = false`, fundo `C'24,30,38'`, `CHART_FOREGROUND = false` via `PanelSaveAndIsolateHostChart`), definindo `g_separation_active = true`, guardando `g_separated_candles_chart_id` apenas em memória, trazendo a janela da boleta ao topo interno (`CHART_BRING_TO_TOP`) e mostrando feedback imediato na linha de status via `g_panel_action_message`. Se `ChartOpen` retornar `0`, o EA SHALL NOT ocultar candles do hospedeiro e SHALL mostrar erro com `GetLastError()` no status. Ao clicar em **ACOPLAR**, o EA SHALL garantir `CHART_IS_DOCKED = true` (se estiver falso), restaurar os parâmetros originais do hospedeiro com `PanelRestoreHostChart` e chamar `ChartClose(g_separated_candles_chart_id)` **somente** quando o ID for `> 0`, diferente de `ChartID()` e com `ChartSymbol(id) != ""`, resetando o ID para `0` e `g_separation_active` para falso. O EA SHALL NOT desacoplar janelas para fora do MT5 (`CHART_IS_DOCKED` nunca recebe `false`), SHALL NOT escrever `CHART_FLOAT_*`, SHALL NOT usar `GlobalVariableSet` em `Panel.mqh`, SHALL NOT mover/duplicar a instância do EA nem criar segunda instância, e SHALL zerar `g_separated_candles_chart_id` em `PanelCreate` e `PanelRemove` de modo que desinicialização nunca feche gráficos (apenas restaura propriedades do hospedeiro e remove objetos `ATEA_`). O arranjo inicial em lado a lado dentro do MT5 e os ajustes subsequentes de posição/tamanho são feitos pelo operador com o menu Janela e divisores internos do próprio MT5, sem que o EA redimensione janelas MDI internas. Com `InpDedicatedBoletaWindow = true` (padrão `false`), a inicialização já isola o hospedeiro (`g_separation_active` inicia verdadeiro e o botão mostra **ACOPLAR**). Nenhuma dessas ações SHALL alterar automação, histórico confirmado, recomendação ou risco, consultar backend ou enviar ordens.

#### Scenario: Desacoplar em um clique abre candles separados dentro do MT5
- **WHEN** a boleta está sobre o gráfico dentro do MT5 com botão **DESACOPLAR** e o operador clica nele
- **THEN** o EA abre um novo gráfico M5 do símbolo dentro do MT5 sem EA, deixa a própria janela hospedeira somente com a interface da boleta, muda o botão para **ACOPLAR** e informa no status como organizar lado a lado, sem mover nem duplicar o EA

#### Scenario: Falha ao abrir gráfico separado preserva o gráfico hospedeiro
- **WHEN** o operador clica em **DESACOPLAR** e `ChartOpen` retorna `0`
- **THEN** o gráfico hospedeiro mantém seus candles e escalas visíveis, o botão continua **DESACOPLAR** e o status mostra a falha com o código de erro

#### Scenario: Acoplar restaura candles e fecha somente o gráfico criado pelo botão
- **WHEN** o botão mostra **ACOPLAR** e o operador clica nele havendo gráfico extra aberto pelo botão
- **THEN** o EA restaura `CHART_SHOW`/cores originais do hospedeiro, fecha apenas `g_separated_candles_chart_id` com as guardas de ID positivo, diferente de `ChartID()` e símbolo não vazio, e volta o botão para **DESACOPLAR** dentro do MT5

#### Scenario: Acoplar sem gráfico extra existente não gera erro nem fecha outras janelas
- **WHEN** o botão mostra **ACOPLAR** mas o gráfico extra já foi fechado manualmente pelo operador
- **THEN** o EA apenas restaura os candles do hospedeiro (e reacopla ao MT5 se estivesse fora) sem chamar `ChartClose` com ID inexistente, `0` ou ID do próprio hospedeiro

#### Scenario: Remover o EA restaura o hospedeiro sem fechar janelas de candles
- **WHEN** o EA é removido ou desinicializado enquanto estava no modo desacoplado
- **THEN** `PanelRemove` restaura `CHART_SHOW`/cores do hospedeiro e remove objetos `ATEA_`, zerando o ID guardado e **sem** chamar `ChartClose` (o gráfico extra permanece aberto sem EA)

#### Scenario: Modo dedicado no input inicia isolado e pode acoplar
- **WHEN** o EA inicia com `InpDedicatedBoletaWindow = true`
- **THEN** o hospedeiro inicia com `CHART_SHOW=false` e fundo liso escuro mostrando só a boleta, com botão inicial **ACOPLAR**, e clicar em **ACOPLAR** restaura as propriedades originais salvas do hospedeiro
