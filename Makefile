.DEFAULT_GOAL := help

override PROJECT_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
override PROJECT_EA_DIR := $(PROJECT_ROOT)/MQL5/Experts
override MT5_MQL5_DIR := /home/past/.mt5/drive_c/Program Files/MetaTrader 5/MQL5
override MT5_EXPERTS_DIR := $(MT5_MQL5_DIR)/Experts

.PHONY: help backend migrate test snapshot macro-analysis macro macro-check searxng deploy-mt5

help:
	@printf '%s\n' \
	  'Targets:' \
	  '  make backend      Start at 127.0.0.1:9000 in the foreground; press Ctrl+C to stop it.' \
	  '  make migrate      Apply pending local database migrations.' \
	  '  make test         Run the complete Python unittest suite.' \
	  '  make snapshot     Generate a synthetic request for Hoppscotch (set INSTRUMENT, BROKER_SYMBOL, BID, ASK).' \
	  '  make macro-analysis  Run the macroeconomic report for an instrument (set INSTRUMENT=WIN or WDO).' \
	  '                   The report is researched, validated and stored in the local SQLite database.' \
	  '  make macro-check  Verify the web research setup (SearXNG and model tool calls) without a full run.' \
	  '  make searxng      Start the local SearXNG instance used as the web search source.' \
	  '  make deploy-mt5  Back up the current MT5 Experts folder, then replace its contents with this project’s EA sources.' \
	  '                   The copied .mq5/.mqh sources still need to be compiled in MetaEditor.'

backend:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && exec .venv/bin/python -m backend

migrate:
	@test -x "$(PROJECT_ROOT)/.venv/bin/alembic" || { echo 'Backend virtualenv/dependencies are missing; follow backend/README.md to set them up.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && .venv/bin/alembic upgrade head

test:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && .venv/bin/python -m unittest discover -s tests

snapshot:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@test -n "$(INSTRUMENT)" || { echo 'Set INSTRUMENT=WIN or WDO.' >&2; exit 1; }
	@test -n "$(BROKER_SYMBOL)" || { echo 'Set BROKER_SYMBOL to the broker symbol.' >&2; exit 1; }
	@test -n "$(BID)" || { echo 'Set BID to the current bid.' >&2; exit 1; }
	@test -n "$(ASK)" || { echo 'Set ASK to the current ask.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && .venv/bin/python -m backend generate-test-request \
		--instrument "$(INSTRUMENT)" --broker-symbol "$(BROKER_SYMBOL)" \
		--bid "$(BID)" --ask "$(ASK)" \
		$(if $(WINDOW_MINUTES),--window-minutes "$(WINDOW_MINUTES)") \
		$(if $(ENTRY_STRICTNESS),--entry-strictness "$(ENTRY_STRICTNESS)")

macro-analysis:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@test -n "$(INSTRUMENT)" || { echo 'Set INSTRUMENT=WIN or WDO.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && .venv/bin/python -m backend refresh-macro --instrument "$(INSTRUMENT)"

macro: macro-analysis

macro-check:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && .venv/bin/python -m backend macro-check --instrument "$(or $(INSTRUMENT),WDO)"

searxng:
	@command -v docker >/dev/null 2>&1 || { echo 'Docker is required to run the local SearXNG instance.' >&2; exit 1; }
	@docker rm -f assisted-trading-searxng >/dev/null 2>&1 || true
	@docker run -d --name assisted-trading-searxng -p 8080:8080 \
		-v "$(PROJECT_ROOT)/deploy/searxng/settings.yml:/etc/searxng/settings.yml:ro" \
		-e BASE_URL=http://localhost:8080/ -e INSTANCE_NAME=assisted-trading \
		searxng/searxng >/dev/null
	@printf 'SearXNG started on http://localhost:8080\n'

deploy-mt5:
	@set -eu; \
	test -d "$(MT5_MQL5_DIR)" || { echo 'MT5 MQL5 directory not found.' >&2; exit 1; }; \
	test -d "$(MT5_EXPERTS_DIR)" || { echo 'MT5 Experts directory not found.' >&2; exit 1; }; \
	test -f "$(PROJECT_EA_DIR)/AssistedTradingEA/AssistedTradingEA.mq5" || { echo 'AssistedTradingEA source not found.' >&2; exit 1; }; \
	test -f "$(PROJECT_EA_DIR)/AutomaticPosition/AutomaticPosition.mq5" || { echo 'AutomaticPosition source not found.' >&2; exit 1; }; \
	backup_dir="$(MT5_MQL5_DIR)/Experts.backup-$$(date +%Y%m%d-%H%M%S%N)"; \
	cp -a "$(MT5_EXPERTS_DIR)" "$$backup_dir"; \
	find "$(MT5_EXPERTS_DIR)" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +; \
	cp -a "$(PROJECT_EA_DIR)/." "$(MT5_EXPERTS_DIR)/"; \
	diff -qr "$(PROJECT_EA_DIR)" "$(MT5_EXPERTS_DIR)"; \
	printf 'Installed project EA sources in: %s\nBackup of previous contents: %s\n' "$(MT5_EXPERTS_DIR)" "$$backup_dir"
