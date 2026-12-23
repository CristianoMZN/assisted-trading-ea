# local-backend-storage Specification

## Purpose
Define como o backend local conserva configurações e registros necessários ao funcionamento e à auditoria, mantendo os dados no ambiente do operador.

## Requirements

### Requirement: Persistência local é configurável
O backend SHALL iniciar com persistência SQLite local e SHALL obter a conexão por configuração substituível, preservando o comportamento da aplicação quando outro banco relacional compatível for configurado.

#### Scenario: Configuração padrão
- **WHEN** o operador inicia o serviço sem configurar outro banco
- **THEN** o backend usa o banco SQLite local e cria ou atualiza o esquema suportado

#### Scenario: Outra URL de banco configurada
- **WHEN** o operador fornece uma URL válida de banco compatível e aplica as migrações disponíveis
- **THEN** o backend usa a conexão configurada sem alterar o contrato HTTP

### Requirement: Registros operacionais ficam disponíveis localmente
O backend SHALL persistir análises, versões de configuração, respostas e estados necessários para auditoria e apuração dos limites operacionais.

#### Scenario: Análise concluída
- **WHEN** uma requisição de análise chega ao estado concluído ou `no_signal`
- **THEN** o registro local conserva correlação, decisão, motivo, evidências e versões relevantes sem credenciais

#### Scenario: Análise com contexto macro
- **WHEN** uma análise reutiliza um relatório macroeconômico armazenado
- **THEN** o registro local referencia o relatório utilizado e guarda a versão do prompt e do modelo que o produziram

### Requirement: Credencial do provedor pertence ao operador
O backend SHALL permitir que cada instalação use a própria chave de um provedor compatível com a API OpenAI, protegê-la no armazenamento local conforme os recursos disponíveis no sistema operacional e nunca incluí-la em registros, exportações ou respostas.

#### Scenario: Operador configura a chave
- **WHEN** o operador fornece sua chave para a instalação local
- **THEN** somente o backend pode utilizá-la na comunicação com o provedor configurado (`OPENAI_API_BASE_URL`) e a chave não é enviada ao EA

#### Scenario: Exportação ou registro de diagnóstico
- **WHEN** dados operacionais são registrados ou exportados
- **THEN** a chave e os cabeçalhos de autenticação permanecem omitidos

### Requirement: Mudanças de esquema são versionadas
As alterações no esquema de persistência SHALL ser aplicáveis de forma versionada para que a instalação possa evoluir o banco sem recriar manualmente os dados existentes.

#### Scenario: Atualização do esquema
- **WHEN** uma nova versão do backend requer mudança de esquema
- **THEN** a instalação pode aplicar uma migração identificável sobre os dados existentes

### Requirement: Logs HTTP de debug são persistidos localmente sem rotas novas
Por padrão (`HTTP_REQUEST_LOG_ENABLED=true`), o backend SHALL gravar no banco local configurado a tabela `http_request_logs` cada requisição HTTP recebida e sua resposta por meio de um middleware ASGI, sem adicionar rotas HTTP, sem alterar corpos, headers ou status de tráfego e sem alterar `GET /health`. Cada linha SHALL guardar `received_at` (timestamp de recebimento em UTC, indexado), `endpoint` (path, indexado), `method`, `request_type` (`message_type` do JSON quando presente, senão `Content-Type` base), `request_headers`, `request_body` (texto bruto UTF-8 preservado mesmo quando JSON inválido), `response_status`, `response_headers`, `response_body` (texto bruto), `completed_at` e `duration_ms`. Os logs HTTP SHALL ser criados por migração Alembic versionada (`0008_http_request_logs`, aplicável via `make migrate`) e distinguem-se de `analyses`, que só guarda resultados que chegaram ao estágio de persistência de domínio. Chamadas Python diretas às funções de rota em testes unitários não passam pelo middleware HTTP.

#### Scenario: Troca HTTP completa gravada para sucesso e rejeições
- **WHEN** chegam por HTTP requisições válidas, requisições com 400/422 (inclusive contrato `invalid_request` e `detail` do FastAPI para JSON malformado), 503, 404 de URL inexistente, 405, `GET /health` ou exceções internas 500
- **THEN** `http_request_logs` guarda uma linha por requisição com status HTTP, headers e corpos de ida e volta e duração em ms, mesmo quando nenhuma linha correspondente existe em `analyses`
- **AND** exceções internas não tratadas são registradas com status 500 e tipo/mensagem da exceção e relançadas para o framework responder normalmente

#### Scenario: Cabeçalhos de autenticação omitidos nos logs HTTP
- **WHEN** uma requisição ou resposta contém `authorization`, `proxy-authorization`, `x-api-key`, `api-key`, `cookie` ou `set-cookie`
- **THEN** esses cabeçalhos são omitidos dos mapas `request_headers`/`response_headers` persistidos, enquanto os demais cabeçalhos (como `content-type`) e os corpos permanecem íntegros

#### Scenario: Falha ao gravar log HTTP nunca altera a resposta
- **WHEN** a tabela `http_request_logs` ainda não foi migrada ou ocorre erro de escrita/prune no banco
- **THEN** o middleware registra apenas um aviso (`WARNING`) no log do servidor e devolve a resposta HTTP normal da análise ou do health check

### Requirement: Retenção configurável dos logs HTTP com janela maior permitida
O backend SHALL oferecer `HTTP_REQUEST_LOG_RETENTION_DAYS` com **padrão de 31 dias** e faixa aceita de inteiros de **1 a 3650 dias** (incluindo janelas maiores que 31, como 45, 60 ou 90 dias), e `HTTP_REQUEST_LOG_ENABLED` (padrão `true`, mesmo parser booleano das flags do backend). Valores fora da faixa ou não inteiros em `HTTP_REQUEST_LOG_RETENTION_DAYS` SHALL ser rejeitados com `ValueError` na leitura da configuração. A remoção de linhas antigas por `received_at` SHALL ocorrer de forma best-effort com intervalo máximo de uma vez por hora por processo, sem bloquear nem alterar respostas em caso de falha.

#### Scenario: Padrão de 31 dias e janela maior configurada
- **WHEN** `HTTP_REQUEST_LOG_RETENTION_DAYS` está ausente ou definida como `31` ou como valor maior permitido (ex.: `60`)
- **THEN** a configuração efetiva usa 31 no padrão ou o valor informado, mantendo registros mais recentes que esse limite e removendo apenas os mais antigos no prune

#### Scenario: Retenção inválida ou log desligado
- **WHEN** `HTTP_REQUEST_LOG_RETENTION_DAYS` recebe `0`, valor negativo, fracionário, texto não numérico ou valor acima de 3650, ou `HTTP_REQUEST_LOG_ENABLED` está desligada
- **THEN** a leitura da retenção inválida falha com `ValueError` e, com o log desligado, nenhuma linha é gravada em `http_request_logs`
