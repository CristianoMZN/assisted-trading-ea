# Spec Delta

## MODIFIED Requirements

### Requirement: Decisão de modelo usa OpenRouter configurado pelo operador
A etapa de decisão SHALL usar a chave OpenRouter fornecida pelo próprio operador e um modelo configurado, produzindo apenas uma decisão estruturada, confiança calibrada e justificativa curta a partir do snapshot, dos indicadores determinísticos e das evidências técnicas disponíveis. Os agentes de interpretação técnica e decisão SHALL aceitar configurações de modelo independentes. Quando a interpretação técnica estiver habilitada, ela SHALL ser executada antes da decisão e fornecida como evidência contextual, sem substituir os indicadores ou as validações determinísticas.

NEWS SHALL permanecer desativado no fluxo online, independentemente do valor de configurações legadas. O backend SHALL ignorar `AGENT_NEWS_ANALYSIS_ENABLED` para orquestração, não SHALL chamar RSS nem pesquisa web, e SHALL reportar `news_analysis: false` em `/health`. Uma configuração legada não SHALL ser representada como análise executada.

DECISION SHALL ser o agente principal e receber a lista e saídas dos agentes ativos. Se a interpretação técnica estiver desabilitada, DECISION SHALL receber o snapshot e os indicadores determinísticos sem saída de interpretação de modelo. DECISION SHALL receber o rigor de entrada efetivo de `preferences.entry_strictness` (inteiro 0–100) ou, se omitido, de `AGENT_DECISION_ENTRY_STRICTNESS` (padrão 50). O rigor SHALL orientar o limiar de evidências; validações determinísticas de risco aplicam-se em todos os níveis.

#### Scenario: Decision reviews enabled subagents
- **WHEN** há dados técnicos suficientes, DECISION e interpretação técnica estão habilitados e os modelos respondem validamente
- **THEN** a interpretação técnica é chamada primeiro e DECISION recebe o snapshot, os indicadores e sua interpretação para propor `BUY`, `SELL` ou `NO_SIGNAL`

#### Scenario: NEWS is disabled
- **WHEN** uma requisição é processada e `AGENT_NEWS_ANALYSIS_ENABLED` está ausente, falso ou verdadeiro
- **THEN** o backend não coleta RSS, não faz pesquisa web, não consulta cache macro e não inclui NEWS como agente ativo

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

## REMOVED Requirements

### Requirement: Evidências de notícias são rastreáveis
**Reason**: A análise macroeconômica e jornalística foi descontinuada no fluxo online atual.
**Migration**: `POST /v1/analyze` usa evidências técnicas e decisão sem notícias. A refatoração futura de agentes macroeconômicos deverá ser especificada em uma mudança própria.
