# Spec Delta

## MODIFIED Requirements

### Requirement: API valida e analisa snapshots do EA
A rota de análise SHALL aceitar apenas snapshots compatíveis com a versão do contrato, validar campos obrigatórios e retornar uma resposta versionada com decisão, evidências e parâmetros da boleta quando aplicável. Um snapshot tecnicamente suficiente SHALL seguir a interpretação técnica e a decisão, sem exigir pesquisa ou contexto macroeconômico. A duração da janela M5 SHALL ser configurável entre 24 horas e 7 dias, inclusive. O fim da janela SHALL ser anterior ou igual a `sent_at`, com atraso máximo de cinco minutos.

#### Scenario: Snapshot válido
- **WHEN** a requisição contém snapshot e preferências válidos para a versão declarada
- **THEN** a API executa o fluxo técnico seguido da decisão e devolve resposta correlacionada compatível com o contrato

#### Scenario: Snapshot inválido ou versão incompatível
- **WHEN** faltam campos obrigatórios ou a versão não é suportada
- **THEN** a API retorna erro estruturado e não produz recomendação acionável

## ADDED Requirements

### Requirement: Endpoint não depende de contexto macroeconômico
O endpoint `POST /v1/analyze` SHALL concluir a análise sem coletar RSS, fazer pesquisa macroeconômica ou consultar cache macro, independentemente de configurações NEWS legadas.

#### Scenario: Pesquisa macro indisponível
- **WHEN** um snapshot válido é enviado sem pesquisa macro executada ou contexto macro persistido
- **THEN** a API continua o fluxo técnico e de decisão sem retornar erro por falta de pesquisa ou cache macro

#### Scenario: Configuração NEWS legada habilitada
- **WHEN** o processo contém uma configuração legada que habilitaria NEWS
- **THEN** `POST /v1/analyze` não chama RSS nem pesquisa web e a resposta não apresenta evidência macro como se tivesse sido consultada
