# multi-agent-market-analysis Specification

## Purpose
Define the conditional execution of news and technical subagents and the consolidation of their available outputs into an operational decision validated before reaching the EA.

## Requirements

### Requirement: Análise técnica usa somente dados recebidos
A análise técnica SHALL derivar indicadores e condições do snapshot recebido, identificar dados insuficientes e manter cálculos observáveis reproduzíveis fora da geração de texto do modelo.

Com cinco a 19 candles M5 válidos, SHALL calcular somente os indicadores possíveis e identificar os demais como indisponíveis; a interpretação técnica e a decisão SHALL receber essa limitação e nenhuma decisão SHALL ser acionável. Com menos de cinco candles, SHALL retornar dados insuficientes sem chamar os modelos.

#### Scenario: Snapshot contém dados suficientes
- **WHEN** o snapshot contém candles e campos necessários para os indicadores configurados
- **THEN** a análise técnica retorna valores, período utilizado e interpretação associada aos dados

#### Scenario: Snapshot insuficiente
- **WHEN** os candles ou campos não permitem calcular a análise configurada
- **THEN** o resultado identifica os dados ausentes e não inventa indicadores

### Requirement: Decisão de modelo usa provedor compatível com a API OpenAI
A etapa de decisão SHALL usar a chave do provedor compatível com a API OpenAI fornecida pelo próprio operador, apontada pela base configurada em `OPENAI_API_BASE_URL`, e um modelo configurado, produzindo apenas uma decisão estruturada, confiança calibrada e justificativa curta a partir do snapshot, dos indicadores determinísticos e das evidências técnicas disponíveis. Os agentes de interpretação técnica e decisão SHALL aceitar configurações de modelo independentes. Quando a interpretação técnica estiver habilitada, ela SHALL ser executada antes da decisão e fornecida como evidência contextual, sem substituir os indicadores ou as validações determinísticas.

O agente que pesquisa notícias SHALL permanecer desativado no fluxo online, independentemente do valor de configurações legadas. O backend não SHALL chamar RSS nem pesquisa web durante a requisição e SHALL reportar `news_analysis: false` em `/health`. Uma configuração legada não SHALL ser representada como análise executada. `AGENT_NEWS_ANALYSIS_ENABLED` SHALL controlar exclusivamente o contexto macro persistido: quando habilitada, a rota reutiliza o relatório armazenado do mesmo instrumento, sem pesquisar, e o entrega ao agente de decisão; quando ausente ou desabilitada, a rota não lê o contexto macro e o agente de decisão decide apenas com as evidências técnicas.

DECISION SHALL ser o agente principal e receber a lista e saídas dos agentes ativos. Se a interpretação técnica estiver desabilitada, DECISION SHALL receber o snapshot e os indicadores determinísticos sem saída de interpretação de modelo. DECISION SHALL receber o rigor de entrada efetivo de `preferences.entry_strictness` (inteiro 0–100) ou, se omitido, de `AGENT_DECISION_ENTRY_STRICTNESS` (padrão 50). O rigor SHALL orientar o limiar de evidências; validações determinísticas de risco aplicam-se em todos os níveis.

#### Scenario: Decision reviews enabled subagents
- **WHEN** há dados técnicos suficientes, DECISION e interpretação técnica estão habilitados e os modelos respondem validamente
- **THEN** a interpretação técnica é chamada primeiro e DECISION recebe o snapshot, os indicadores e sua interpretação para propor `BUY`, `SELL` ou `NO_SIGNAL`

#### Scenario: News agent is disabled
- **WHEN** uma requisição é processada
- **THEN** o backend não coleta RSS, não faz pesquisa web e não inclui o agente de notícias como agente ativo

#### Scenario: Contexto macro desabilitado
- **WHEN** `AGENT_NEWS_ANALYSIS_ENABLED` está ausente ou é falso
- **THEN** o backend não consulta o contexto macro armazenado, não emite evidência macroeconômica e o agente de decisão recebe somente as evidências técnicas

#### Scenario: Technical interpretation is disabled
- **WHEN** `AGENT_TECHNICAL_INTERPRETATION_ENABLED` é falso
- **THEN** o backend não chama esse modelo e DECISION recebe o snapshot e os indicadores determinísticos sem saída de interpretação técnica

#### Scenario: Decisão recebida do modelo
- **WHEN** o provedor retorna uma resposta que corresponde ao formato de decisão
- **THEN** o backend valida e associa a resposta às versões do modelo e dos prompts usados

#### Scenario: Cada agente tem um modelo configurado
- **WHEN** o operador define modelos para interpretação técnica e decisão
- **THEN** cada chamada usa o modelo do respectivo agente e registra seus identificadores no resultado persistido

#### Scenario: Chave ausente ou provedor indisponível
- **WHEN** não há chave configurada ou a chamada de um agente ativo não pode ser concluída
- **THEN** o backend retorna indisponibilidade sem criar recomendação de compra ou venda

#### Scenario: Provedor alternativo compatível com a API OpenAI
- **WHEN** o operador aponta `OPENAI_API_BASE_URL` para a base de um provedor diferente do padrão
- **THEN** o backend envia a mesma chamada de chat completions para a base configurada, sem campos exclusivos de outro provedor, e mantém a validação fail-closed da saída

#### Scenario: Provedor recusa a saída estruturada
- **WHEN** o provedor recusa `response_format` ou as ferramentas exigidas
- **THEN** o backend classifica a falha como `model_parameters_unsupported` e não reaproveita uma saída não validada

### Requirement: Mensagens do modelo separadas em system e user
O backend SHALL enviar a cada agente um system prompt definido em arquivo versionado em `backend/prompts/` e um user prompt montado em código, contendo o cabeçalho de execução (data/hora UTC e de Brasília, fuso e `request_id` quando disponível) e o payload JSON íntegro do snapshot, dos indicadores e das evidências.

#### Scenario: Montagem da requisição
- **WHEN** o backend chama um agente habilitado
- **THEN** a mensagem system vem do arquivo versionado correspondente e a mensagem user traz os dados de execução seguidos do JSON, sem perder campos do contexto

#### Scenario: Alteração do texto de instruções
- **WHEN** o texto de instruções de um agente é alterado
- **THEN** o arquivo versionado e `PROMPT_VERSIONS` são atualizados juntos e a versão persistida na análise identifica o prompt usado

### Requirement: Decisão final é validada deterministicamente
Antes de responder ao EA, o backend SHALL derivar o plano de execução a partir de `preferences.stop_distance_points` e `preferences.risk_reward` na cotação de referência, e validar direção, tick size, distância mínima do broker, custo e retorno líquido esperado. Um ponto de mercado equivale a 1,0 unidade de preço; a distância de stop é comparada em pontos de mercado, enquanto `stops_level_points` é convertido usando `symbol_properties.point`. SHALL arredondar a distância efetiva para baixo ao tick (mínimo 1 tick), calcular o alvo como múltiplo inteiro da relação 1:2 ou 1:3 e validar os limites do instrumento. Custos SHALL compor a perda estimada e o retorno líquido esperado SHALL permanecer positivo.

#### Scenario: Sinal passa pelas regras operacionais
- **WHEN** a direção proposta e a distância de stop configurada respeitam as regras de tick/stops level do instrumento
- **THEN** o backend retorna uma boleta coerente com a direção, a relação, a perda estimada e o retorno líquido do plano derivado

#### Scenario: Sinal falha em regra operacional
- **WHEN** qualquer limite ou validação impede a operação
- **THEN** o backend substitui a recomendação por `no_signal` com código de motivo e explicação curta

#### Scenario: Modelo não fornece preços
- **WHEN** o modelo devolve apenas direção, confiança e cenário
- **THEN** o backend deriva entrada, stop e alvo do plano configurado sem depender de preços propostos pelo modelo

#### Scenario: Distância de stop em pontos de mercado com ponto MT5 diferente
- **WHEN** `point=0.001`, `tick_size=0.5` e a distância de stop é 5 pontos de mercado
- **THEN** uma distância de preço de 5,0 é respeitada, desde que entrada, stop e alvo derivados respeitem o tick e o stops level do broker

### Requirement: Prompts e versões da análise são auditáveis
Cada análise SHALL identificar as versões dos prompts e configurações de modelo utilizadas e associá-las ao resultado registrado sem armazenar segredo do provedor.

#### Scenario: Resultado persistido
- **WHEN** uma análise é concluída ou falha após iniciar
- **THEN** o registro contém identificadores de versão, resultado operacional e estado das etapas sem conter chaves secretas

### Requirement: Pesquisa macroeconômica fica fora do caminho da decisão online
Para snapshots com dados técnicos suficientes, o backend SHALL obter o contexto macroeconômico persistido do mesmo instrumento quando o recurso estiver habilitado, SHALL executar a interpretação técnica sobre o snapshot recebido e SHALL fornecer ambos ao agente de decisão nessa ordem. A requisição HTTP SHALL não executar pesquisa web macroeconômica nem atualizar o cache. O contexto macro SHALL ser produzido por uma pesquisa web executada pelo backend, e um relatório sem pesquisa executada SHALL NOT ser reutilizado como contexto da decisão. O contexto macro SHALL ser apresentado ao agente de decisão com sua avaliação, idade e estado de validade, para que o agente o pese como viés e confiança e nunca como origem de entrada, stop ou alvo. O subagente de interpretação técnica SHALL interpretar somente o snapshot recebido. O contexto entregue ao agente de decisão SHALL distinguir o que é fato verificado, o que é publicação de tier `rumor` e o que é leitura de mercado, de modo que a decisão pese cada um pelo seu próprio valor.

#### Scenario: Contexto atual e snapshot suficiente
- **WHEN** a requisição contém dados técnicos suficientes e existe contexto macro válido para o instrumento
- **THEN** o agente técnico interpreta os dados recebidos e o agente de decisão recebe essa interpretação e a evidência macro persistida com seus horários, versões, avaliação e idade

#### Scenario: Publicação de tier rumor no contexto
- **WHEN** o relatório entregue ao agente de decisão tem fonte de tier `rumor`
- **THEN** a decisão a pesa como comentário sem direção e ela não define o viés agregado sozinha

#### Scenario: Leitura de mercado no contexto
- **WHEN** o relatório entregado ao agente de decisão usa cotações de corroboração
- **THEN** elas chegam como contexto de mercado e não como fonte verificada nem como fator de direção

#### Scenario: Contexto macro vencido
- **WHEN** o último relatório persistido do instrumento já passou da sua validade
- **THEN** o relatório continua sendo entregue ao agente de decisão marcado como vencido e com a idade em minutos, sem bloquear a análise por si só

#### Scenario: Requisições sucessivas
- **WHEN** duas requisições do mesmo instrumento chegam enquanto o contexto macro permanece válido
- **THEN** ambas podem reutilizar o contexto salvo, mas cada uma recebe interpretação técnica e decisão específicas para seu próprio snapshot

#### Scenario: Dados técnicos insuficientes
- **WHEN** o snapshot não permite calcular os indicadores exigidos
- **THEN** o backend retorna `no_signal` sem acionar os modelos técnico e de decisão e sem exigir uma nova pesquisa macroeconômica
