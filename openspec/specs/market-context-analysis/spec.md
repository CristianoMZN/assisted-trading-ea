# market-context-analysis Specification

## Purpose

Captura contexto de mercado local no MetaTrader 5 e o envia ao backend Python para análise. Notícias, Polymarket e a decisão de trading são responsabilidade do backend e não são implementados neste pacote MQL5.

## Requirements

### Requirement: EA coleta os dados locais definidos
O EA SHALL coletar candles M5 da janela móvel configurada pelo operador, com padrão de 24 horas e intervalo de 24 a 168 horas inteiras, para o símbolo configurado. SHALL incluir dados de ticks e volume disponíveis no terminal, identificando campos indisponíveis sem inventar valores.

#### Scenario: Histórico completo disponível
- **WHEN** o histórico do símbolo cobre a janela configurada
- **THEN** a requisição contém candles M5, timestamps e os campos de tick/volume disponíveis, associados ao símbolo e período

#### Scenario: Histórico insuficiente ou inconsistente
- **WHEN** faltam candles, timestamps ou campos essenciais, ou os dados locais são inconsistentes
- **THEN** o EA indica a deficiência e não envia o conjunto como snapshot íntegro

### Requirement: Backend é a única camada de análise e decisão
O EA SHALL enviar dados locais ao endpoint configurado e SHALL apresentar a análise e decisão recebidas sem calcular direção ou substituir resposta ausente por análise própria. Para o fluxo online atual, o backend SHALL combinar indicadores determinísticos e interpretação técnica do snapshot antes de solicitar ao agente DECISION a decisão final. Pesquisa macroeconômica, notícias e mercados de previsão não fazem parte deste fluxo.

#### Scenario: Backend devolve uma decisão válida
- **WHEN** o EA recebe uma resposta atual e compatível com o contrato
- **THEN** apresenta separadamente a evidência técnica e a direção decidida pelo backend, junto do plano executável (entrada, stop loss e take profit) derivado pelo EA da cotação viva, do stop configurado e do RR

#### Scenario: Backend não encontra mercado de previsão pertinente
- **WHEN** o backend não dispõe de mercado de previsão pertinente, que está fora do fluxo desta mudança
- **THEN** o backend não inventa probabilidade nem condiciona a análise técnica à pesquisa macroeconômica

#### Scenario: Serviço indisponível ou resposta inválida
- **WHEN** a consulta falha, excede timeout, ou a resposta está ausente, vencida ou incompatível
- **THEN** o painel informa a falha e fica sem sinal; não reutiliza decisão anterior como atual

### Requirement: Credenciais de provedores ficam fora do terminal
O EA SHALL usar somente o endpoint configurado do backend e SHALL não armazenar chaves secretas de notícias, Polymarket ou modelos no código distribuído nem em parâmetros do EA.

#### Scenario: Endpoint não está liberado
- **WHEN** o MetaTrader bloqueia o endereço por configuração de acesso web
- **THEN** o EA informa que o endpoint deve ser liberado e não substitui a resposta ausente por dados fictícios

### Requirement: Backend avalia o snapshot e as preferências recebidas
O backend SHALL associar cada análise ao snapshot e às preferências de risco/custo enviados pelo EA, SHALL distinguir dados ausentes, desatualizados ou inválidos antes de produzir sinal e SHALL reavaliar a atualidade do snapshot e da cotação ao concluir o processamento antes de qualquer resposta acionável.

#### Scenario: Snapshot íntegro e atual
- **WHEN** o backend recebe snapshot íntegro e atual junto às preferências válidas
- **THEN** usa ambos como entrada da análise técnica e da decisão, associando a resposta à requisição correspondente

#### Scenario: Snapshot inválido ou desatualizado
- **WHEN** os dados estão incompletos, inválidos ou fora da janela de atualidade aceita
- **THEN** o backend retorna `no_signal` ou erro estruturado sem inferir valores ausentes

#### Scenario: Snapshot envelhece durante a análise
- **WHEN** o snapshot ou a cotação ultrapassa o limite de atualidade durante as chamadas dos agentes
- **THEN** o backend não converte a decisão recebida em sinal acionável e registra o motivo de expiração dos dados

### Requirement: Evidências e fontes são apresentadas separadamente da decisão
O backend SHALL apresentar indicadores e interpretação técnica como evidências identificáveis, distintas da decisão final, e SHALL identificar sua origem e horários relevantes.

#### Scenario: Evidência disponível
- **WHEN** a análise técnica retorna indicadores ou interpretação utilizáveis
- **THEN** a resposta associa a evidência técnica à sua origem e a mantém distinta da decisão consolidada

#### Scenario: Etapa sem evidência
- **WHEN** os dados não permitem calcular ou interpretar um ou mais indicadores
- **THEN** a resposta informa essa insuficiência e não cria conteúdo ou evidência substituta
