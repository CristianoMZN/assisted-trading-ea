.DEFAULT_GOAL := help

override PROJECT_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
override PROJECT_EA_DIR := $(PROJECT_ROOT)/MQL5/Experts
override MT5_MQL5_DIR := /home/past/.mt5/drive_c/Program Files/MetaTrader 5/MQL5
override MT5_EXPERTS_DIR := $(MT5_MQL5_DIR)/Experts

.PHONY: help deploy-mt5 backend

help:
	@printf '%s\n' \
	  'Targets:' \
	  '  make backend      Start at 127.0.0.1:9000 in the foreground; press Ctrl+C to stop it.' \
	  '  make deploy-mt5  Back up the current MT5 Experts folder, then replace its contents with this project’s EA sources.' \
	  '                   The copied .mq5/.mqh sources still need to be compiled in MetaEditor.'

backend:
	@test -x "$(PROJECT_ROOT)/.venv/bin/python" || { echo 'Backend virtualenv is missing; follow backend/README.md to set it up.' >&2; exit 1; }
	@cd "$(PROJECT_ROOT)" && exec .venv/bin/python -m backend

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
