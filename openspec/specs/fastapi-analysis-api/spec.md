# fastapi-analysis-api Specification

## Purpose
Define a interface HTTP local usada pelo EA para verificar disponibilidade do backend e submeter snapshots de mercado para análise, com respostas compatíveis e explicáveis.

## Requirements

### Requirement: Backend expõe estado de saúde
O serviço SHALL expor uma rota de health que informe se a API está operacional sem incluir credenciais ou dados de usuário.

#### Scenario: Serviço operacional
- **WHEN** o EA ou operador consulta a rota de health
- **THEN** a resposta indica estado operacional, versão do serviço e flags ativos dos agentes

### Requirement: API valida e analisa snapshots do EA
A rota de análise SHALL aceitar apenas snapshots compatíveis com a versão do contrato, validar campos obrigatórios e retornar uma resposta versionada com decisão, evidências e parâmetros da boleta quando aplicável. Um snapshot tecnicamente suficiente SHALL seguir a interpretação técnica e a decisão, sem exigir pesquisa ou contexto macroeconômico. A duração da janela M5 SHALL ser configurável entre 24 horas e 7 dias, inclusive. O fim da janela SHALL ser anterior ou igual a `sent_at`, com atraso máximo de cinco minutos.

#### Scenario: Snapshot válido
- **WHEN** a requisição contém snapshot e preferências válidos para a versão declarada
- **THEN** a API executa o fluxo técnico seguido da decisão e devolve resposta correlacionada compatível com o contrato

#### Scenario: Snapshot inválido ou versão incompatível
- **WHEN** faltam campos obrigatórios ou a versão não é suportada
- **THEN** a API retorna erro estruturado e não produz recomendação acionável

### Requirement: O snapshot de teste usa a rota de análise oficial
O backend SHALL oferecer uma ferramenta de linha de comando que gere um `market_snapshot` sintético atualizado conforme o contrato. O operador SHALL enviar esse JSON a `POST /v1/analyze`, a única rota de análise, que executará o fluxo determinado pela configuração normal dos agentes.

#### Scenario: Snapshot sintético enviado pelo Hoppscotch
- **WHEN** o operador gera um snapshot válido e o envia para `POST /v1/analyze`
- **THEN** a API processa a requisição pelo fluxo normal e correlaciona a resposta pelo `request_id`

### Requirement: Resposta sem operação explica a decisão
Uma resposta `no_signal` SHALL incluir código de motivo estável e explicação curta voltada à operação, sem expor raciocínio privado do modelo.

#### Scenario: Risco inviável
- **WHEN** stop, alvo, relação risco-retorno, custo ou limite configurado impede uma operação válida
- **THEN** a API retorna `no_signal` com código e descrição que identifiquem a condição impeditiva

### Requirement: API não registra segredos
A API SHALL omitir chaves de provedores e demais segredos dos corpos de resposta, logs operacionais e mensagens de erro.

#### Scenario: Falha em provedor
- **WHEN** uma dependência externa retorna erro
- **THEN** a resposta informa indisponibilidade sem reproduzir chave, cabeçalho de autorização ou conteúdo secreto

### Requirement: API depende de contexto macro válido para sinal acionável
A rota `POST /v1/analyze` SHALL usar somente contexto macro persistido, atual e do mesmo instrumento. Se esse contexto não estiver disponível, SHALL devolver erro estruturado `macro_context_unavailable`, sem decisão acionável e sem iniciar pesquisa web durante a requisição.

#### Scenario: Contexto ausente ou vencido
- **WHEN** chega snapshot tecnicamente suficiente e não há contexto macro utilizável para seu instrumento
- **THEN** a API devolve envelope de erro 1.1 com código `macro_context_unavailable`, sem decisão de compra ou venda

#### Scenario: Contexto válido
- **WHEN** existe contexto utilizável para o instrumento e o snapshot é válido
- **THEN** a resposta mantém o contrato 1.1 e inclui a evidência macro com horário de coleta e validade originais do cache

### Requirement: Recomendação acionável exige mercado ainda atual ao terminar
O backend SHALL verificar a idade do snapshot e da cotação antes das chamadas de modelo e novamente antes de devolver uma decisão acionável, usando limites configuráveis. Um resultado que ultrapasse esses limites SHALL não ser acionável, mesmo que o snapshot fosse atual ao chegar.

#### Scenario: Modelo demora além da validade do snapshot
- **WHEN** a interpretação ou decisão termina depois do limite de atualidade do snapshot ou da cotação
- **THEN** a API devolve `no_signal` com motivo estável `stale_market_snapshot` e não envia preços acionáveis

#### Scenario: Análise termina dentro da validade
- **WHEN** contexto macro, snapshot e cotação ainda estão atuais ao término
- **THEN** a API pode devolver `actionable` somente após as validações determinísticas existentes, com `expires_at` posterior à criação e limitado pela validade dos dados usados

### Requirement: Endpoint não depende de contexto macroeconômico
O endpoint `POST /v1/analyze` SHALL concluir a análise sem coletar RSS, fazer pesquisa macroeconômica ou consultar cache macro, independentemente de configurações NEWS legadas.

#### Scenario: Pesquisa macro indisponível
- **WHEN** um snapshot válido é enviado sem pesquisa macro executada ou contexto macro persistido
- **THEN** a API continua o fluxo técnico e de decisão sem retornar erro por falta de pesquisa ou cache macro

#### Scenario: Configuração NEWS legada habilitada
- **WHEN** o processo contém uma configuração legada que habilitaria NEWS
- **THEN** `POST /v1/analyze` não chama RSS nem pesquisa web e a resposta não apresenta evidência macro como se tivesse sido consultada
