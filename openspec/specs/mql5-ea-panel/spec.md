# mql5-ea-panel Specification

## Purpose

Apresenta no gráfico do MetaTrader 5 o estado da captura e a decisão recebida do backend, além do estado da automação e da execução.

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
O EA SHALL apresentar símbolo negociável, timeframe M5, duração configurada da janela de dados (24 a 168 horas inteiras, com padrão de 24 horas), direção recebida (compra, venda ou sem sinal), cenário, horário, confiança, relação risco-retorno e estado da conexão/resposta. O painel SHALL organizar recomendação, estado operacional e configurações em áreas visualmente distintas e SHALL destacar a decisão e os níveis de preço.

#### Scenario: Análise disponível
- **WHEN** uma resposta válida é recebida para o símbolo configurado
- **THEN** o painel apresenta a decisão e o plano executável (entrada pela cotação atual, stop loss e take profit derivados do stop e do RR configurados) com os campos de evidência e horário retornados, em uma área de recomendação claramente identificada

#### Scenario: Nenhuma análise válida
- **WHEN** ainda não existe análise válida para a configuração atual
- **THEN** o painel mostra sem sinal e não reaproveita direção ou boleta anterior como atual

#### Scenario: Resposta sem sinal ou falha operacional
- **WHEN** o backend retorna `no_signal` ou a consulta falha
- **THEN** o painel exibe o motivo da ausência de oportunidade ou o erro de serviço em estado distinto, sem apresentá-lo como recomendação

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
O painel SHALL refletir o estado inicial configurado no código-fonte, ligado por padrão, permitir ativar e desativar a automação, expor intervalo de polling de 1 a 5 minutos e oferecer polling manual imediato enquanto a automação estiver ativa. O estado de exposição e pausa SHALL ficar visível.

#### Scenario: Automação ativada
- **WHEN** a automação é iniciada com configurações válidas
- **THEN** o painel identifica automação ativa e mostra o intervalo selecionado

#### Scenario: Posição aberta
- **WHEN** existe posição ou ordem ativa no símbolo configurado
- **THEN** o painel informa que o polling está pausado até cessar a exposição

#### Scenario: Polling manual com automação ativa
- **WHEN** a automação está ligada, o backend está configurado, não há consulta em andamento, execução pendente ou bloqueada, limite diário atingido nem posição/ordem ativa, e o operador aciona o botão de polling ao lado do intervalo
- **THEN** o EA dispara imediatamente o mesmo ciclo do polling automático e reposiciona o próximo intervalo a partir dessa consulta

#### Scenario: Polling manual indisponível
- **WHEN** a automação está desligada ou o estado operacional impede nova consulta
- **THEN** o painel mantém o botão de polling desabilitado e informa o estado que impede a ação, sem iniciar consulta nem enviar ordem

### Requirement: Painel configura preferências de risco e custo
O painel SHALL permitir configurar relação risco-retorno 1:2 ou 1:3, distância do stop loss em pontos, custo estimado de ida e volta por contrato, contratos e limite de perda diária local em pontos. Não SHALL exigir limites financeiros diários ou por operação.

#### Scenario: Preferências válidas
- **WHEN** o operador define valores válidos para os parâmetros
- **THEN** o painel apresenta as configurações e o EA envia apenas as preferências de análise ao backend

#### Scenario: Preferência ausente ou inválida
- **WHEN** um valor obrigatório está ausente, fora do intervalo permitido ou não representa configuração válida
- **THEN** o painel identifica o campo e impede a ativação da automação

### Requirement: Boleta inicia com os valores operacionais definidos
Na ausência de edição pelo operador, o EA SHALL iniciar com timeout HTTP de 30.000 ms, stop loss de 10 pontos de mercado, custo de ida e volta de 6 por contrato, limite diário de 15 pontos-contrato, 1 contrato e polling de 2 minutos.

#### Scenario: Configuração padrão carregada
- **WHEN** o EA inicia sem alterações dos campos pelo operador
- **THEN** o painel apresenta timeout 30 s, stop 10 pontos, custo 6, limite diário 15 pontos-contrato, 1 contrato e polling 2 min

#### Scenario: Operador altera configuração
- **WHEN** o operador define valores válidos nas propriedades ou no painel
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
O painel SHALL agrupar suas ações na seção AÇÕES, usar rótulos legíveis sem corte e oferecer explicação acessível para a confirmação inicial do histórico. Abrir ou fechar a ajuda SHALL não executar ações operacionais.

#### Scenario: Confirmação inicial do histórico
- **WHEN** a confirmação é mostrada ao operador
- **THEN** o botão tem rótulo de uma palavra “CONFIRMAR” na área AÇÕES e uma ajuda explica o marco diário e que a automação pode ser liberada após as travas

#### Scenario: Abrir ou fechar a ajuda
- **WHEN** o operador abre ou fecha o popover explicativo
- **THEN** apenas o conteúdo de ajuda muda, sem confirmar histórico, consultar backend, habilitar automação ou enviar ordem

#### Scenario: Confirmação aceita ou bloqueada
- **WHEN** o operador confirma o histórico
- **THEN** o painel informa sucesso ou apresenta o motivo explícito de bloqueio, sem deixar o clique parecer inerte

### Requirement: Painel apresenta motivo de não operar
Quando o backend retorna `no_signal`, o painel SHALL apresentar o código e a explicação operacional retornados sem tratar a resposta como boleta executável.

#### Scenario: Backend retorna motivo de não operação
- **WHEN** a resposta atual é `no_signal` com motivo estruturado
- **THEN** o painel exibe esse motivo e não prepara uma ordem

### Requirement: Painel apresenta bloqueio de perda diária
O painel SHALL mostrar o resultado realizado diário em pontos, o limite configurado e o estado de automação após o limite ser atingido.

#### Scenario: EA alcança o limite diário
- **WHEN** o resultado das operações fechadas gerenciadas atinge o limite diário
- **THEN** o painel informa que a automação foi desligada, sem afirmar que posições foram fechadas

#### Scenario: Novo dia de operação
- **WHEN** inicia um novo dia do servidor
- **THEN** o painel atualiza o resultado e permite ao cliente reativar a automação manualmente

### Requirement: Painel permite solicitar análise manual
O painel SHALL permitir que o operador solicite uma análise sob demanda e SHALL identificar o estado da consulta e apresentar seu resultado quando a chamada terminar.

#### Scenario: Solicitar análise com automação desligada
- **WHEN** não há posição ou ordem ativa no símbolo, nenhuma consulta está em andamento e o operador aciona a análise manual
- **THEN** o EA captura e envia um snapshot pelo contrato de backend configurado, exibe o estado de processamento e aguarda a resposta sem enviar uma ordem automaticamente

#### Scenario: Consulta manual em andamento ou automação ligada
- **WHEN** uma consulta manual já está em andamento ou a automação está ligada
- **THEN** o painel impede uma nova consulta manual e informa o estado que impede a ação

#### Scenario: Sem posição disponível para análise manual
- **WHEN** existe posição ou ordem ativa para o símbolo configurado
- **THEN** o EA não envia o snapshot manual e informa que a análise está indisponível enquanto houver exposição ativa
