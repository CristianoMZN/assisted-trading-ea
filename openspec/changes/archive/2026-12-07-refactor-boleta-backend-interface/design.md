# Design

## Context

O snapshot atual já inclui candles M5, tick volume, cotação e fluxo direcional quando disponível; os volumes direcionais por candle são declarados indisponíveis. `backend/risk.py` valida o alvo proposto pelo modelo e exige limite financeiro por operação. A EA calcula a trava diária em moeda, incluindo P&L aberto, e tenta fechar posições. O contrato atual é 1.1. Há especificações vivas contraditórias sobre macro, externas ao escopo desta mudança.

## Goals / Non-Goals

**Goals:** alinhar captura, contrato e execução; conservar validações de preço, risco geométrico e broker; tornar explícita a mudança de compatibilidade e o risco da inicialização automática.

**Non-Goals:** apurar resultados diários no backend, obter dados indisponíveis por aproximação, executar ordens no backend ou alterar o fluxo macro.

## Decisions

- **Versão e implantação:** definir nova versão de schema para o request incompatível e atualizar EA e backend coordenadamente na mesma rota. Não interpretar campos financeiros antigos como pontos. Rejeitar explicitamente a versão 1.1 e demais versões incompatíveis. Alternativa de alterar 1.1 silenciosamente foi descartada por incompatibilidade.
- **Preços:** o modelo escolhe direção e propõe stop até o máximo; backend deriva alvo pelo múltiplo de RR e valida tick, distância mínima e retorno após custos. Não arredondar de modo a ultrapassar tolerância ou alterar o lado da operação; se não houver nível válido, retornar `no_signal`. Alternativa de confiar no alvo do modelo não garante cálculo consistente.
- **Dados:** manter semântica dos campos existentes; dados ausentes continuam `null` e identificados. Não inferir contagem de negociações a partir de tick volume nem inventar volumes de compra/venda por candle.
- **Posição única:** a interface não abre nem aumenta posição enquanto houver posição ou ordem ativa no símbolo, independentemente da origem, e não consulta o backend enquanto houver exposição. Para execução parcial confirmada, acompanha apenas o volume efetivamente aberto, verifica SL/TP e não tenta completar o volume automaticamente. Resultado de execução ambíguo, proteção não confirmada ou intervenção que não possa ser apurada com segurança bloqueia novas operações e solicita conferência, sem fechar a posição nem remover suas proteções. Não há reconciliação automática obrigatória de aumentos externos ou reversões.
- **Apuração local:** para cada parcela fechada gerenciada e identificável, calcular a diferença direcional entre preço médio de entrada confirmado e saída dividida por `SYMBOL_POINT`, ponderada pelo volume fechado; somar ganhos e perdas em pontos-contrato. Parciais de execução da mesma ordem compõem a média ponderada pelo volume, e fechamentos parciais preservam a média do volume restante. Usar data do servidor, símbolo e Magic ID sem duplicar parcelas. Fechamento por stop, alvo ou manual identificável é apurado; falha, histórico insuficiente ou alteração externa ambígua bloqueia automação e exige conferência. Custo monetário e posições abertas não entram no cálculo. Essa definição evita conversão monetária, mas faz o limite variar com volume.
- **Reativação:** ao atingir limite, desligar automação, manter posições e proteções existentes e persistir estado e referência de apuração para evitar religamento automático após reinício. Reativação manual estabelece novo marco para a perda subsequente no mesmo dia; virada de dia limpa a apuração, mas não liga automação bloqueada. Na primeira instalação, manter a automação e execução bloqueadas até o operador conferir o histórico no terminal e confirmar explicitamente essa conferência; apurar o histórico, validar as demais travas e persistir o estado antes de permitir ativação. A confirmação não comprova tecnicamente que não há lacunas invisíveis: documentar essa limitação e bloquear inconsistências detectáveis. Estado previamente existente porém inconsistente ou falha de apuração/persistência deve bloquear com segurança.
- **Autoativação:** variável no código-fonte vem ligada, mas inicialização passa pelas mesmas travas de configuração, histórico, fixture, exposição e permissões; falhas impedem execução. Fixture nunca envia ordem. Desligar variável preserva operação manual.

## Risks / Trade-offs

- [Remoção de limites financeiros reduz proteção] → evidenciar mudança no painel e documentação, manter stop máximo, custo e validações de broker.
- [Inicialização automática pode operar em conta real] → alerta explícito na instalação, recomendação de simulação, estado visível e todas as travas; não inferir que o terminal está em simulação.
- [Histórico incompleto, parciais ou reinícios distorcem pontos] → apurar parcelas identificáveis por identificadores e volume, persistir marco e bloquear em caso de incerteza; testar no MT5 do usuário.
- [Diferença entre stop máximo e stop efetivo] → alvo usa stop efetivamente proposto e validado, não necessariamente o máximo configurado.

## Migration Plan

Atualizar contrato, geradores, backend e EA em conjunto; documentar versão, comportamento de clientes antigos e retirada dos campos. Implantar backend e EA compatíveis como conjunto e verificar `/health` e análise antes de habilitar automação. Em rollback, restaurar versões correspondentes de backend e EA e suas configurações, sem reinterpretar estados diários antigos como pontos.
