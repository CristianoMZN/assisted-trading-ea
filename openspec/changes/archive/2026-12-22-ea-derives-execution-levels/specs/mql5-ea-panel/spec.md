# Spec Delta

## MODIFIED Requirements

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
