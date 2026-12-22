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

### Requirement: A pesquisa web é executada pelo backend
O backend SHALL executar a pesquisa web do relatório em nome do agente macro, declarando as ferramentas de busca, de leitura de página e de leitura de publicações, consultando uma fonte de busca local sem chave e abrindo as páginas da lista de fontes permitidas antes de citá-las. A busca SHALL aceitar, por consulta, um idioma opcional (`pt-BR` ou `en`) e uma janela de recência opcional (`day` ou `week`), validados de forma fechada, e SHALL separar a execução em duas fases na mesma conversa: uma fase de coleta guiada pelas ferramentas e uma fase de consolidação sem ferramentas, executada no modelo de pesquisa ou em um modelo dedicado configurável, que produz o relatório final a partir do material coletado. Uma execução que não realizou nenhuma busca web com resultado SHALL falhar e SHALL NOT gravar relatório utilizável, e a evidência da pesquisa SHALL ser conservada com o registro, incluindo o que cada chamada pediu, o idioma e a janela usados, o que respondeu e quanto texto a página entregou. O backend SHALL oferecer uma verificação prévia que confirme a fonte de busca e a capacidade do modelo de pedir a execução das ferramentas antes de uma execução completa.

#### Scenario: Pesquisa executada
- **WHEN** o agente macro pede a busca e o backend a executa
- **THEN** o relatório é gravado com a evidência da pesquisa e pode alimentar a decisão

#### Scenario: Consolidação separada da coleta
- **WHEN** a fase de coleta termina
- **THEN** o backend abre uma fase de consolidação sem ferramentas, no modelo dedicado quando configurado, e o relatório é validado na saída dessa fase

#### Scenario: Consulta com idioma ou janela inválidos
- **WHEN** o agente macro pede uma busca com idioma ou janela fora das enumerações aceitas
- **THEN** a chamada é recusada sem consumir orçamento e o motivo volta ao modelo

#### Scenario: Pesquisa que não aconteceu
- **WHEN** o agente macro responde sem executar nenhuma busca
- **THEN** a execução falha, nenhum relatório utilizável é gravado e a rota não reutiliza o registro anterior como pesquisa atual

#### Scenario: Busca sem resultado
- **WHEN** toda consulta da execução falha ou não devolve resultado
- **THEN** a execução é tratada como pesquisa que não aconteceu e não grava relatório vazio

#### Scenario: Verificação prévia
- **WHEN** o operador executa a verificação antes da execução completa
- **THEN** ela informa se a fonte de busca responde, se o modelo emite as chamadas de ferramenta e qual modelo faz a consolidação, sem produzir relatório

### Requirement: A pesquisa confirma fato somente por página lida
Uma página que responde sem texto legível, por ser renderizada por JavaScript, SHALL NOT confirmar fato algum. O backend SHALL reportar essa página como ilegível ao agente macro e SHALL NOT consumir o orçamento de download com ela. A busca SHALL manter uma janela de resultados mais larga que a ordem do motor entrega e ordená-la, trouxendo primeiro as fontes citáveis, depois as páginas de cotação e por último as páginas educacionais e de glossário, que não carregam fato atual.

#### Scenario: Página sem texto legível
- **WHEN** o agente macro abre uma página que responde apenas com o esqueleto do site
- **THEN** a página é reportada como ilegível, não confirma o fato e o orçamento de download permanece disponível

#### Scenario: Página educacional ou de glossário
- **WHEN** a busca devolve uma página educacional ou de glossário (por exemplo, "o que é PTAX" ou "como operar WDO")
- **THEN** a página é posicionada no fim do ranking e só chega ao modelo quando a lista é curta, porque não carrega fato atual

#### Scenario: Fontes permitidas respondem com texto
- **WHEN** a pesquisa abre uma fonte da lista permitida
- **THEN** o texto legível da página é entregue ao agente macro e a fonte pode ser citada

### Requirement: Redes sociais não são fonte do relatório
O relatório SHALL NOT usar redes sociais como fonte. O backend SHALL NOT declarar ferramenta que leia publicações do X (ou de outra rede social), e o validador SHALL rejeitar qualquer fonte de domínio `x.com`/`twitter.com`, descartando o relatório inteiro. Um fato que circule em rede social só entra no relatório quando uma página da lista permitida o confirmar.

#### Scenario: Fonte de domínio social
- **WHEN** o relatório cita uma fonte de domínio `x.com` ou `twitter.com`
- **THEN** o relatório inteiro é rejeitado e nada é persistido

#### Scenario: Pesquisa sem leitura de redes
- **WHEN** a execução pesquisa a web
- **THEN** somente as ferramentas de busca e de abertura de página participam, sem leitura de contas de rede social

### Requirement: O relatório macro é estruturado e validado de forma fechada
O relatório persistido SHALL conter um resumo executivo, uma avaliação agregada (viés, confiança, horizonte, atenção, justificativa e o que invalidaria a leitura), os fatores macro com seus canais de transmissão, o calendário econômico relevante e as fontes verificadas, cada uma com a sua leitura individual: direção do efeito no preço do instrumento, força do impacto e canal de transmissão. O backend SHALL rejeitar relatórios que não correspondam ao esquema, que usem valores fora das enumerações, que apontem fonte fora da lista permitida ou que violem as regras de consistência da avaliação. O viés SHALL distinguir estagnação (`neutral`: leitura convergente de ausência de pressão direcional) de conflito de sinais (`unclear`: leituras opostas de peso comparável), e SHALL NOT ser direcional quando fatores de relevância alta apontarem em direções opostas.

#### Scenario: Avaliação coerente
- **WHEN** o relatório declara confiança alta
- **THEN** ele declara um viés direcional, apresenta pelo menos dois fatores de relevância alta e nenhum fator na direção oposta

#### Scenario: Viés incerto
- **WHEN** o relatório declara viés incerto
- **THEN** a confiança declarada é baixa

#### Scenario: Fatores de relevância alta em direções opostas
- **WHEN** o relatório declara fatores de relevância alta apontando em direções opostas
- **THEN** o viés não pode ser direcional: o relatório é rejeitado ou declara `neutral` (estagnação) ou `unclear` (conflito de sinais)

#### Scenario: Leitura individual por fonte
- **WHEN** o relatório cita uma fonte
- **THEN** a fonte carrega direção, força de impacto e canal de transmissão próprios, que podem divergir do viés agregado

#### Scenario: Fonte não permitida
- **WHEN** o relatório cita uma URL fora da lista de fontes permitidas
- **THEN** o relatório inteiro é rejeitado e nada é persistido

#### Scenario: Fonte de rede social
- **WHEN** o relatório cita uma fonte de rede social
- **THEN** o relatório inteiro é rejeitado, porque redes sociais não são fontes do relatório

### Requirement: O calendário e o contexto de mercado apoiam o relatório sem virar fonte
O backend SHALL entregar ao agente macro, na pesquisa, o calendário econômico (horário de Brasília, impacto, projeção e anterior) e as cotações de corroboração em `market_correlations`, lidas pela cadeia `MACRO_CORRELATION_PROVIDERS` com cache curto por configuração. Um evento só é divulgado quando o valor atual é confirmado em página aberta. As cotações nunca entram em `sources` nem viram fator isolado, e sua falha nunca aborta a pesquisa.

#### Scenario: Evento com valor confirmado
- **WHEN** o agente macro confirmou o valor atual de um evento em uma página aberta
- **THEN** o evento pode receber o estado de divulgado e a comparação entre anterior, projeção e atual

#### Scenario: Formato e destino das cotações de contexto
- **WHEN** as leituras de mercado estão disponíveis
- **THEN** cada item de `market_correlations` traz `symbol` lógico, `name`, `price`, `currency` e `observed_at` em UTC no contexto da pesquisa, e o agente de decisão recebe apenas o relatório persistido resultante, não `market_correlations` separadamente

#### Scenario: Ordem padrão CNBC e Yahoo
- **WHEN** `MACRO_CORRELATION_PROVIDERS` não foi configurada ou usa o padrão `cnbc,yahoo`
- **THEN** a CNBC é consultada em uma única chamada em lote e o Yahoo Finance só é consultado para os instrumentos que a CNBC não entregou

#### Scenario: Cotação no relatório
- **WHEN** o agente macro usa uma leitura de mercado em `rationale` ou `channel`
- **THEN** o relatório entregue ao agente de decisão traz essa menção como contexto textual, e a cotação nunca é listada em `sources` nem vira um driver isolado

#### Scenario: Fallback entre provedores de cotação
- **WHEN** o provedor principal não devolve cotação válida para um ou mais instrumentos e há outro provedor configurado depois dele em `MACRO_CORRELATION_PROVIDERS`
- **THEN** o backend consulta o próximo provedor apenas para os instrumentos que faltam e mantém os que já foram lidos, sem interromper a pesquisa

#### Scenario: Cotações indisponíveis nos provedores
- **WHEN** nenhum provedor configurado devolve cotação válida para um instrumento ou para todos eles
- **THEN** os instrumentos sem leitura são omitidos de `market_correlations` com aviso no log e a pesquisa macro continua normalmente

### Requirement: Uma execução vazia é refeita uma vez
Quando a execução termina sem fato material e as páginas abertas não confirmaram nada, o backend SHALL refazer a pesquisa uma vez, com o feedback do que falhou e o mesmo orçamento de execução, e SHALL gravar cada tentativa como registro próprio.

#### Scenario: Primeira tentativa sem confirmação
- **WHEN** a execução termina com `no_relevant_news` e nenhuma página lida
- **THEN** o backend refaz a pesquisa uma vez e os dois registros ficam disponíveis para auditoria

#### Scenario: Reutilização pela rota
- **WHEN** existem dois registros de tentativas do mesmo instrumento
- **THEN** a rota reutiliza o último e o anterior continua auditável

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
