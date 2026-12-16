# Spec Delta

## MODIFIED Requirements

### Requirement: Automação e polling são controláveis pelo cliente
O painel SHALL refletir o estado inicial configurado no código-fonte, ligado por padrão, permitir ativar e desativar a automação e expor intervalo de polling de 1 a 5 minutos. O estado de exposição e pausa SHALL ficar visível.

#### Scenario: Automação ativada
- **WHEN** a automação é iniciada com configurações válidas
- **THEN** o painel identifica automação ativa e mostra o intervalo selecionado

#### Scenario: Posição aberta
- **WHEN** existe posição ou ordem ativa no símbolo configurado
- **THEN** o painel informa que o polling está pausado até cessar a exposição

### Requirement: Painel configura preferências de risco e custo
O painel SHALL permitir configurar relação risco-retorno 1:2 ou 1:3, máximo de stop em pontos, custo estimado de ida e volta por contrato, contratos e limite de perda diária local em pontos. Não SHALL exigir limites financeiros diários ou por operação.

#### Scenario: Preferências válidas
- **WHEN** o operador define valores válidos para os parâmetros
- **THEN** o painel apresenta as configurações e o EA envia apenas as preferências de análise ao backend

#### Scenario: Preferência ausente ou inválida
- **WHEN** um valor obrigatório está ausente, fora do intervalo permitido ou não representa configuração válida
- **THEN** o painel identifica o campo e impede a ativação da automação

### Requirement: Painel apresenta bloqueio de perda diária
O painel SHALL mostrar o resultado realizado diário em pontos, o limite configurado e o estado de automação após o limite ser atingido.

#### Scenario: EA alcança o limite diário
- **WHEN** o resultado das operações fechadas gerenciadas atinge o limite diário
- **THEN** o painel informa que a automação foi desligada, sem afirmar que posições foram fechadas

#### Scenario: Novo dia de operação
- **WHEN** inicia um novo dia do servidor
- **THEN** o painel atualiza o resultado e permite ao cliente reativar a automação manualmente
