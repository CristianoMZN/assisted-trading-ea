# Proposal

## Why

A boleta envia limites financeiros que não correspondem à configuração desejada e mantém uma trava diária em moeda. A interface deve refletir os parâmetros operacionais em pontos e permitir inicialização automática para simulações, preservando as verificações de execução.

## What Changes

- **BREAKING** Remover `max_loss_per_trade` e `daily_loss_limit` das preferências do contrato de análise e dos controles financeiros associados, coordenando EA, backend e clientes de teste.
- Enviar identificação do instrumento, candles, cotações e volumes disponíveis, sem inventar dados ausentes, e preferências de stop máximo em pontos, custo de ida e volta por contrato, risco-retorno e contratos.
- Manter a entrada a mercado e calcular deterministicamente o alvo a partir da distância efetiva do stop e da relação selecionada, respeitando tick e limites do broker.
- Substituir a proteção diária financeira por controle exclusivamente local de resultado de operações fechadas em pontos, que desliga a automação e permite reativação manual.
- Iniciar a automação por padrão, controlada por variável no código-fonte, somente se as demais condições de segurança permitirem.
- Não criar apuração de resultados diários no backend nem endpoints adicionais.

## Capabilities

### New Capabilities

Nenhuma.

### Modified Capabilities

- `assisted-trade-ticket`: execução, inicialização e trava diária local em pontos.
- `mql5-ea-panel`: configurações, indicação de automação e limite diário.
- `fastapi-analysis-api`: contrato de preferências e alvo calculado.
- `multi-agent-market-analysis`: cálculo e validação determinísticos do alvo e risco.

## Impact

EA MQL5, captura e painel, contrato de `/v1/analyze`, validação e risco do backend, prompts/modelo, testes, exemplos e geradores Hoppscotch. A mudança é incompatível com clientes que dependem dos antigos campos; a estratégia de versão será definida na implementação sem mudar silenciosamente o significado da versão existente. As especificações atuais apresentam conflito pré-existente sobre dependência macro; esta proposta não altera esse fluxo.
