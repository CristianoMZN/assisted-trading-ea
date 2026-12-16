# Proposal

## Why

A boleta aguarda apenas 3 segundos enquanto análises reais podem levar mais de 6 segundos, e registra o resultado anômalo como HTTP 1003. Além disso, o risco usa `SYMBOL_POINT` embora o operador configure risco em pontos de mercado, e os controles de ação não explicam claramente suas consequências.

## What Changes

- **BREAKING** Criar o contrato 1.3 para definir ponto de mercado como 1,0 unidade de preço e permitir frações em incrementos negociáveis de 0,5; distinguir essa unidade de `SYMBOL_POINT` usado por propriedades do broker.
- Alinhar validação do stop máximo e apuração local da perda diária em pontos de mercado e pontos-contrato.
- Configurar defaults do EA: timeout 30.000 ms, stop máximo 5 pontos de mercado, custo 6 por contrato, limite diário 15 pontos-contrato, volume 1 e polling de 2 minutos.
- Diagnosticar separadamente status HTTP, erros da plataforma, headers e corpo; impedir novas consultas enquanto uma estiver pendente e não repetir automaticamente após timeout.
- Reorganizar botões em AÇÕES, renomear a confirmação de histórico para CONFIRMAR e adicionar ajuda em popover com feedback explícito, sem efeitos operacionais ao abrir ou fechar a ajuda.

## Capabilities

### New Capabilities

### Modified Capabilities
- `assisted-trade-ticket`: define unidades de ponto para limites de stop e apuração diária e os defaults operacionais.
- `fastapi-analysis-api`: define a versão incompatível do contrato e as unidades de risco aceitas.
- `mql5-ea-panel`: define timeout, prevenção de consultas concorrentes, feedback HTTP e interação dos botões.
- `multi-agent-market-analysis`: valida o limite de stop convertido em pontos de mercado e mantém preços alinhados ao tick.

## Impact

Afeta `scripts/backend_contract.py`, `backend/main.py`, `backend/risk.py`, geradores de snapshot, exemplos e documentação do contrato; fontes MQL5 de captura, risco, cliente HTTP e painel; testes Python e roteiro de validação. A API mantém somente `GET /health` e `POST /v1/analyze`. A compilação e validação final do EA continuam dependendo do MetaEditor/MT5 do usuário.
