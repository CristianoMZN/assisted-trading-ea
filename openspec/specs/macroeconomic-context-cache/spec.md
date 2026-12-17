# macroeconomic-context-cache Specification

## Purpose
Permitir que o backend mantenha análises macroeconômicas verificadas e recentes por instrumento, prontas para uso em decisões de mercado sem pesquisa web durante a requisição HTTP.

## Requirements

### Requirement: Contexto macroeconômico é atualizado por comando separado
O backend SHALL oferecer um comando de linha que execute a pesquisa macroeconômica para `WIN` ou `WDO` antes das requisições de análise e informe sucesso ou falha sem expor credenciais. O comando SHALL exigir habilitação explícita do recurso e SHALL ser executado manualmente, sem agendamento próprio.

#### Scenario: Atualização bem-sucedida
- **WHEN** o operador executa o comando para um instrumento suportado e a pesquisa retorna dados válidos
- **THEN** o comando persiste o resultado e informa instrumento, estado, identificador do registro, validade, idade e versão do prompt

#### Scenario: Atualização falha
- **WHEN** o provedor, a pesquisa web ou a validação do resultado falha
- **THEN** o comando sai com falha identificável, não grava contexto parcial e não prolonga a validade do resultado anterior

#### Scenario: Recurso não habilitado
- **WHEN** o comando é executado sem a habilitação explícita do contexto macro
- **THEN** o comando não pesquisa, não grava nada e orienta como habilitar o recurso

### Requirement: O relatório macro é estruturado e validado de forma fechada
O relatório persistido SHALL conter um resumo executivo, uma avaliação agregada (viés, confiança, horizonte, atenção, justificativa e o que invalidaria a leitura), os fatores macro com seus canais de transmissão, o calendário econômico relevante e as fontes verificadas. O backend SHALL rejeitar relatórios que não correspondam ao esquema, que usem valores fora das enumerações, que apontem fonte fora da lista permitida ou que violem as regras de consistência da avaliação.

#### Scenario: Avaliação coerente
- **WHEN** o relatório declara confiança alta
- **THEN** ele declara um viés direcional, apresenta pelo menos dois fatores de relevância alta e nenhum fator na direção oposta

#### Scenario: Viés incerto
- **WHEN** o relatório declara viés incerto
- **THEN** a confiança declarada é baixa

#### Scenario: Fonte não permitida
- **WHEN** o relatório cita uma URL fora da lista de fontes permitidas
- **THEN** o relatório inteiro é rejeitado e nada é persistido

### Requirement: Contexto persistido é separado por instrumento e rastreável
Cada resultado macroeconômico válido SHALL conservar instrumento lógico, estado, resumo, relatório estruturado, fontes verificadas, horário de coleta, validade, modelo e versão do prompt, sem segredos. A atualização de um instrumento SHALL ser atômica e não modificar o contexto de outro.

#### Scenario: Leitura do instrumento correspondente
- **WHEN** existe contexto válido para `WDO` e a análise solicitada é para `WIN`
- **THEN** o contexto de `WDO` não é tratado como evidência de `WIN`

#### Scenario: Pesquisa sem notícia pertinente
- **WHEN** a pesquisa foi concluída e validada com `no_relevant_news` e lista vazia
- **THEN** esse resultado pode ser armazenado como contexto válido até expirar, distinguindo ausência de notícia de falha de pesquisa

### Requirement: Somente contexto utilizável alimenta decisões
O contexto macroeconômico SHALL ter validade configurável, inicialmente de 90 minutos contados da conclusão da pesquisa; resultados ausentes, incompletos ou `unavailable` SHALL ser identificados como indisponíveis para recomendação acionável. Um contexto vencido SHALL continuar armazenado para auditoria e PODER ser reutilizado pela decisão, desde que seja marcado como vencido e acompanhado da idade em minutos.

#### Scenario: Contexto vence
- **WHEN** o horário atual alcança `valid_until` do contexto
- **THEN** o backend deixa de tratá-lo como contexto atual e o marca como vencido, informs a idade em minutos e orienta o agente de decisão a pesá-lo como histórico

#### Scenario: Pesquisa posterior falha
- **WHEN** a última atualização falha e existe um resultado anterior
- **THEN** o resultado anterior continua auditável e utilizável apenas com sua validade original registrada

### Requirement: A decisão recebe o contexto macro sem definir a operação
Quando o contexto macro estiver habilitado, o backend SHALL entregar ao agente de decisão o relatório armazenado do mesmo instrumento, com sua avaliação, seus fatores, seu calendário e suas fontes, e SHALL registrar no resultado da análise o identificador do relatório utilizado. O contexto macro SHALL informar viés e confiança e SHALL NOT estabelecer entrada, stop ou alvo, nem substituir as validações determinísticas de risco.

#### Scenario: Decisão com contexto disponível
- **WHEN** existe relatório do instrumento e o contexto macro está habilitado
- **THEN** a resposta inclui a evidência macroeconômica correspondente e o registro da análise referencia o relatório utilizado

#### Scenario: Contexto indisponível
- **WHEN** não existe relatório do instrumento ou o contexto macro está desabilitado
- **THEN** a decisão recebe apenas as evidências técnicas e nenhuma evidência macroeconômica é emitida
