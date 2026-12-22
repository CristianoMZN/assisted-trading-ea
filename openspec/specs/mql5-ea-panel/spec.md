# mql5-ea-panel Specification

## Purpose

Apresenta no gráfico do MetaTrader 5, organizado nas abas Início, Configurações e Ajuda com área rolável, o estado da captura e da decisão recebida do backend, os controles operacionais e o estado da automação e da execução.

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
O EA SHALL organizar a interface nas abas fixas **Início**, **Configurações** e **Ajuda**. A aba **Início** SHALL mostrar símbolo, M5, janela (24 a 168 h, padrão 24 h), decisão (compra, venda ou sem sinal), cenário/motivo, horário, confiança, RR, estado operacional e diário, botão de confirmação de histórico e botões principais, destacando os níveis derivados da cotação atual. **Configurações** reúne os campos editáveis; **Ajuda** traz instruções de uso e configuração.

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
- **WHEN** existe posição ou ordem ativa no símbolo configurado
- **THEN** o painel informa que o polling está pausado até cessar a exposição

#### Scenario: Intervalo de polling em segundos válido
- **WHEN** o operador informa um número inteiro de 30 a 300 no campo Polling (segundos) da aba Configurações e conclui a edição
- **THEN** o EA atualiza o intervalo local e reposiciona o timer para esse valor em segundos, sem invalidar uma recomendação vigente

#### Scenario: Intervalo de polling inválido
- **WHEN** o operador informa valor abaixo de 30, acima de 300, fracionário ou não numérico no campo Polling (segundos)
- **THEN** o EA desliga a automação, mostra o motivo no status e não agenda novas consultas com esse valor

### Requirement: Painel configura preferências de risco e custo
Na aba **Configurações**, o painel SHALL permitir configurar RR 1:2 ou 1:3, distância de stop em pontos de mercado (rótulo **Stop máximo (pontos)**, enviada como `preferences.stop_distance_points`), custo ida e volta por contrato (rótulo **Custo por contrato (ida e volta)**), contratos e perda diária local em pontos-contrato, além do polling local em segundos. Não SHALL exigir limites financeiros diários ou por operação; perda diária e polling não são enviados em `preferences`.

#### Scenario: Preferências válidas
- **WHEN** o operador define valores válidos para os parâmetros
- **THEN** o painel apresenta as configurações e o EA envia apenas as preferências de análise ao backend

#### Scenario: Preferência ausente ou inválida
- **WHEN** um valor obrigatório está ausente, fora do intervalo permitido ou não representa configuração válida
- **THEN** o painel identifica o campo e impede a ativação da automação

#### Scenario: Alteração de parâmetro de risco ou volume após análise
- **WHEN** o operador altera RR, stop, custo por contrato, contratos ou perda diária depois de uma análise
- **THEN** o EA invalida a recomendação atual quando houver mudança efetiva de valor e exige nova análise antes de aplicar ordem

### Requirement: Boleta inicia com os valores operacionais definidos
Na ausência de edição pelo operador, o EA SHALL iniciar com timeout HTTP de 30.000 ms, stop loss de 10 pontos de mercado, custo de ida e volta de 6 por contrato, limite diário de 15 pontos-contrato, 1 contrato e polling de 60 segundos.

#### Scenario: Configuração padrão carregada
- **WHEN** o EA inicia sem alterações dos campos pelo operador
- **THEN** o painel apresenta timeout 30 s, stop 10 pontos, custo 6, limite diário 15 pontos-contrato, 1 contrato e polling 60 s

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
O painel SHALL concentrar as ações principais na aba **Início** com rótulos legíveis sem corte e explicar uso, configuração e confirmação inicial na aba **Ajuda**. A confirmação inicial SHALL ter botão **CONFIRMAR** na aba **Início**. Trocar de aba, rolar ou abrir a Ajuda SHALL NOT confirmar histórico, consultar backend, alterar automação, invalidar análise ou enviar ordens.

#### Scenario: Confirmação inicial do histórico
- **WHEN** a confirmação é mostrada ao operador
- **THEN** o botão tem rótulo “CONFIRMAR” no bloco de segurança da aba Início e a aba Ajuda explica o marco diário e que a automação pode ser liberada após as travas

#### Scenario: Abrir a aba Ajuda ou rolar conteúdo
- **WHEN** o operador seleciona a aba Ajuda, alterna entre abas ou rola o conteúdo de qualquer aba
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

#### Scenario: Sem posição disponível para análise manual
- **WHEN** existe posição ou ordem ativa para o símbolo configurado
- **THEN** o EA não envia o snapshot manual e informa que a análise está indisponível enquanto houver exposição ativa

### Requirement: Painel possui rolagem adaptável e isolada por aba
O conteúdo de cada aba SHALL ficar num viewport ajustado a CHART_HEIGHT_IN_PIXELS, recalculado ao iniciar e a cada mudança do gráfico, para não cortar a parte inferior da boleta. SHALL aceitar rolagem por roda do mouse, botões e barra lateral, com offset por aba limitado a [0, max(0, altura_conteúdo - altura_viewport)], e ocultar por OBJPROP_TIMEFRAMES = OBJ_NO_PERIODS itens de abas inativas ou fora do viewport para não receberem cliques.

#### Scenario: Rolagem até o fim do conteúdo em janela pequena
- **WHEN** a janela do gráfico é mais baixa que a altura total do conteúdo de uma aba
- **THEN** a moldura da boleta permanece dentro da altura visível do gráfico e o operador consegue alcançar o último controle ou texto da aba por roda do mouse, botões de rolagem ou barra lateral

#### Scenario: Redimensionamento da janela do gráfico
- **WHEN** o operador redimensiona o gráfico ou abre/fecha subjanelas que alteram a altura do gráfico principal
- **THEN** o painel recalcula a altura do viewport, reposiciona a moldura e os itens, ajusta o offset de rolagem ao novo limite e oculta itens que ficaram fora da área visível

#### Scenario: Controles de abas inativas não são acionáveis
- **WHEN** o operador está em uma aba diferente de **Início** ou **Configurações**
- **THEN** botões de automação/análise/aplicação/confirmação e campos editáveis das abas inativas não estão desenhados no gráfico e não recebem eventos de clique ou edição

#### Scenario: Preservação de estado ao navegar e rolar
- **WHEN** o operador alterna abas ou muda a posição de rolagem após obter uma recomendação ou editar campos
- **THEN** o EA preserva a recomendação atual, os valores válidos já aplicados e o estado da automação, sem disparar consulta ou ordem
