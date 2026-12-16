# Spec Delta

## ADDED Requirements

### Requirement: Boleta inicia com os valores operacionais definidos
Na ausência de edição pelo operador, o EA SHALL iniciar com timeout HTTP de 30.000 ms, stop máximo de 5 pontos de mercado, custo de ida e volta de 6 por contrato, limite diário de 15 pontos-contrato, 1 contrato e polling de 2 minutos.

#### Scenario: Configuração padrão carregada
- **WHEN** o EA inicia sem alterações dos campos pelo operador
- **THEN** o painel apresenta timeout 30 s, stop 5 pontos, custo 6, limite diário 15 pontos-contrato, 1 contrato e polling 2 min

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
