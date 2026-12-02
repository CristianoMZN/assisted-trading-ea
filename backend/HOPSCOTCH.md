# Hoppscotch validation of backend contract 1.1

## Enviar um snapshot novo pelo endpoint real

Inicie o backend com `.venv/bin/python -m backend`. Para gerar um snapshot sintético de WDO com 24 horas e copiar o JSON no Linux com `xclip`, execute:

```bash
.venv/bin/python -m backend generate-test-request \
  --instrument WDO --broker-symbol WDOZ26 \
  --bid 5422.0 --ask 5422.5 --window-minutes 1440 |
  xclip -selection clipboard
```

Cole o JSON no Hoppscotch em **Body → application/json** como objeto e envie para `POST http://127.0.0.1:9000/v1/analyze`. Para imprimir o JSON no terminal, retire o pipe para `xclip`. O comando cria um novo `request_id` e timestamps atuais a cada execução. Gere e cole um corpo novo antes de cada envio. Para testar sem pesquisa NEWS, desative `AGENT_NEWS_ANALYSIS_ENABLED` e reinicie o backend.

Use `--window-minutes` de `1440` (24 horas, padrão se omitido) a `10080` (7 dias), em múltiplos de 5. Comece com 24 horas, que geram 288 candles M5 sintéticos. Uma janela de 7 dias gera 2.016 candles. Como o snapshot completo entra no contexto dos agentes de interpretação técnica e decisão quando habilitados, janelas maiores consomem mais tokens e podem atingir o limite do modelo.

Para testar outro rigor de entrada, acrescente `--entry-strictness 25` antes do pipe para `xclip` ou edite `preferences.entry_strictness` no JSON. Use um inteiro de 0 a 100. Ao omitir o campo, o DECISION usa `AGENT_DECISION_ENTRY_STRICTNESS` do backend, com padrão 50. No script de pré-requisição, ajuste `input.entryStrictness` e use `null` nessa variável para omitir o campo gerado.

Se aparecer HTTP 422 `dict_type` em `loc: ["body"]`, o Hoppscotch enviou o snapshot como uma string JSON. O backend atualizado aceita tanto o objeto JSON quanto essa string com uma camada de codificação; reinicie o servidor e envie um snapshot novo. Se o conteúdo da string não for um objeto JSON válido, a resposta será `invalid_request`. Essa etapa de transporte ocorre antes da checagem de validade da cotação e antes da análise.

Consulte `GET http://127.0.0.1:9000/health` para conferir os agentes ativos. NEWS habilitado pesquisa notícias para cada POST; desabilitado, o backend continua sem coletar RSS, buscar na web ou exigir cache macro. O agente DECISION revisa os resultados dos subagentes ativos.

Não cole no Body um JSON gerado anteriormente. O último `stale_market_snapshot` registrado em 26/11/2026 chegou às `22:45:38 UTC` com `sent_at` e cotação de `22:21:58 UTC`, atraso de 23 minutos e 40 segundos. A requisição foi recebida; o backend a classificou como vencida antes de chamar os agentes. O limite local de 300 segundos não pode aceitar esse corpo antigo.

O comando usa preços e candles **sintéticos**: serve para testar o transporte, o contrato e a análise do backend com os parâmetros informados, sem representar mercado ao vivo ou uma recomendação operacional. Se usar dados reais, atualize a cotação e os candles juntos; alterar apenas timestamps torna o snapshot incoerente. NEWS faz pesquisa ao vivo quando está habilitado; desligá-lo remove essa chamada e a exigência de contexto macro.

Se aparecer `stale_market_snapshot`, examine os timestamps do request enviado e gere outro corpo pelo comando antes do próximo envio. A validade é conferida antes e depois das chamadas dos agentes.

O backend usa `MARKET_SNAPSHOT_MAX_AGE_SECONDS` para limitar a idade de `sent_at` e da cotação, inclusive depois das chamadas dos modelos. O valor padrão é 30 segundos; para testes sintéticos de integração pode ser configurado até 300 segundos no ambiente do processo do backend, seguido de reinício. No ambiente local deste projeto, `.env` já contém 300 segundos.

Para uma sessão de testes WDO que dure mais de 15 minutos, gere **um novo** cache com `MACRO_VALIDITY_MINUTES=120 .venv/bin/python -m backend refresh-macro --instrument WDO`. Confira `state=available` ou `state=no_relevant_news` e o novo `valid_until` antes de enviar outra request. O comando não estende a validade de um cache antigo e não altera a configuração padrão do servidor.

Exemplo de WIN com a janela máxima de 7 dias:

```bash
.venv/bin/python -m backend generate-test-request --instrument WIN --broker-symbol WINZ26 --bid 130000 --ask 130005 --window-minutes 10080
```

Check `schema_version: 1.1`, the same `request_id`, and valid `created_at`/`expires_at` in every response. When NEWS is active, inspect `sources` for `news` and `macroeconomic_news`, including source URLs, model and prompt version. When NEWS is disabled, verify the analysis proceeds without those sources. Check `no_relevant_news`, provider failure, stale snapshot, validated `actionable`, and reasoned `no_signal` outcomes. The optional `refresh-macro` command can still create a cache for administrative inspection; the POST route does not depend on it. Server logs identify active agents and record stage durations.

## Validation record — 2026-11-26

- Alembic is at `0005_analysis_macro_link` (head). The local SQLite database contains historical macro executions.
- A real `refresh-macro --instrument WDO` attempt was recorded as macro execution `16`: `state=unavailable`, `error_code=provider_unavailable`, safe diagnostic `OpenRouter could not be reached.` It has no `valid_until`; no new usable context was created. This is a provider connectivity failure, not `invalid_model_output`.
- A later WDO attempt (`17`) returned `research_unavailable`. A separate Hoppscotch call to OpenRouter using `upstage/solar-mini-4-5` returned a completion with `web_search_requests=1` and `tool_calls_executed=1`. This establishes that the key, model, and web search worked for that smaller request. It did not test the refresh command's required `web_fetch`, strict JSON schema, or full macro prompt. The response's generated URL should not be treated as validated macro evidence.
- WDO attempt `18` returned `invalid_model_output` for `transmission_channel` after the one allowed retry. The original response was not stored, so its exact invalid value cannot be recovered. Prompt v7 now states the non-empty 300-character limit and discards items without a source-backed mechanism; the validator now distinguishes wrong type, empty text, and excess length without logging the text.
- WDO attempt `19` completed with `state=available` and one macro item. SQLite confirms a summary, an HTTPS source URL, non-empty item fields, a model ID, prompt version `macroeconomic-news-v7`, and no error code. It completed at `2026-11-26 22:10:38 UTC` and retained the configured 15-minute validity through `22:25:38 UTC`. The source page itself was not independently fetched by this validation session; this check covers the stored record and CLI result.
- The Hoppscotch POST with request ID `a4c53919-1cc0-4a76-8888-970684e2037c` first arrived with a 39-second-old snapshot against the then-configured 30-second limit. After the local limit was raised to 300 seconds, a retry with the same request ID read macro cache `19` and completed technical interpretation, then returned `invalid_model_output` because the decision model's `scenario` failed local validation. The old diagnostic combined wrong type, empty text, and excess length; the raw model response was not stored. Decision prompt v2 now requests a short explanation and the validator reports these cases separately.
- The last previously successful WDO execution (`12`) has a summary, seven items, RSS evidence, model ID, and prompt version `macroeconomic-news-v5`. Its original validity ended at `2026-11-26 19:33:19 UTC`; it remains historical cache data and is no longer required by the POST route.
- Local tests for macro refresh, analysis API, and current snapshot generation passed (18 tests). These tests use simulated provider responses and do not count as Hoppscotch validation.
- Hoppscotch could open, but its browser could not connect to this workspace's `127.0.0.1:9000`. No Hoppscotch scenario was marked complete. The earlier POST latency baseline and a comparable new measurement are not available in the project records inspected here.

To finish the manual check in the browser that shares the backend's network, generate a new snapshot immediately before every POST. Record the HTTP status, `request_id`, response status or error code, active agents, `created_at`/`expires_at`, and server stage durations. Exercise NEWS enabled and disabled, `no_relevant_news`, provider failure, stale snapshot, `actionable`, and `no_signal` cases. Compare the measured POST durations with a recorded pre-change baseline; do not infer a latency improvement or trading accuracy from the architecture alone. Restart the backend after changing any `AGENT_*_ENABLED` flag.
