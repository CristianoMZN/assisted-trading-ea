import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EA = ROOT / "MQL5/Experts/AssistedTradingEA"


class MqlRiskPreferenceContractTests(unittest.TestCase):
    def test_operational_defaults_match_documentation(self):
        config = (EA / "Include/Config.mqh").read_text(encoding="utf-8")
        install = (EA / "INSTALL.md").read_text(encoding="utf-8")
        for setting in (
            "InpPollingIntervalSeconds = 60",
            "InpHttpTimeoutMs = 30000",
            "InpStopDistancePoints = 10.0",
            "InpRoundTripCostPerContract = 6.0",
            "InpDailyLossLimit = 15.0",
            "InpInitialContracts = 1.0",
        ):
            with self.subTest(setting=setting):
                self.assertIn(setting, config)
        for statement in ("padrão 60", "padrão 10", "padrão 6", "padrão 15", "padrão 1", "30 a 300"):
            with self.subTest(statement=statement):
                self.assertIn(statement, install)
        self.assertIn("250 a 30000; padrão 30000 (30 s)", install)
        self.assertNotIn("InpPollingIntervalMinutes", config)

    def test_panel_edits_and_validates_all_risk_preferences(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("PanelAddEditField(PANEL_TAB_CONFIG", panel)
        for field in ("RR", "STOP_LOSS", "ROUND_TRIP_COST", "DAILY_LOSS", "INTERVAL"):
            with self.subTest(field=field):
                self.assertIn(f'"{field}"', panel)
                self.assertIn(f'PanelFullName("{field}")', panel)
        for field in ("RR", "STOP_LOSS", "ROUND_TRIP_COST", "DAILY_LOSS"):
            with self.subTest(field=field):
                self.assertIn(f'"ATEA_{field}"', source)
        for setting in ("risk_reward_preference", "stop_distance_points", "round_trip_cost_per_contract", "daily_loss_limit"):
            with self.subTest(setting=setting):
                self.assertIn(setting, source)
        self.assertIn("ValidateRiskPreferences", source)
        self.assertIn("Configure perda máxima diária positiva", source)
        self.assertIn('JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0', panel)
        self.assertIn("number != MathRound(number)", panel)
        self.assertIn("number < 30 || number > 300", panel)
        self.assertIn("Polling (segundos):", panel)
        self.assertIn("Stop máximo (pontos):", panel)
        self.assertIn("Custo por contrato (ida e volta):", panel)
        invalid_volume = source[source.index('if(sparam == "ATEA_VOLUME" && !ValidateConfiguredVolume'):]
        self.assertIn("g_automation_enabled = false;", invalid_volume.split("else if", 1)[0])

    def test_polling_in_seconds_timer_and_tick_flow_floor(self):
        config = (EA / "Include/Config.mqh").read_text(encoding="utf-8")
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("ValidatePollIntervalSeconds", config)
        self.assertIn("seconds >= 30 && seconds <= 300", config)
        self.assertIn("const int poll_interval_seconds", market_data)
        self.assertIn("poll_interval_seconds < 60 ? 60", market_data)
        self.assertIn("datetime flow_from_utc = to_time - flow_seconds;", market_data)
        self.assertIn("BuildMarketSnapshot(g_symbol, g_poll_interval_seconds,", source)
        self.assertIn("EventSetTimer(g_poll_interval_seconds)", source)
        self.assertIn("ValidatePollIntervalSeconds(g_poll_interval_seconds, interval_error)", source)
        self.assertIn('"interval_seconds=" + IntegerToString(g_poll_interval_seconds)', source)
        self.assertIn("InpPollingIntervalSeconds, tester_interval_error", source)
        for legacy in ("g_poll_interval_minutes", "InpPollingIntervalMinutes", "manual_poll_requested", "POLL_NOW"):
            self.assertNotIn(legacy, source)
        self.assertNotIn("POLL_NOW", panel)
        self.assertNotIn("PanelSetPollAvailability", panel)
        self.assertNotIn("POLLING AGORA", panel)

    def test_mql_snapshot_serializes_contract_and_symbol_properties(self):
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        for key in (
            "schema_version", "symbol_properties", "point", "tick_size", "tick_value_loss",
            "tick_value_profit", "stops_level_points", "risk_reward", "stop_distance_points",
            "round_trip_cost_per_contract", "contracts",
        ):
            with self.subTest(key=key):
                self.assertIn(f'\\"{key}\\"', market_data)
        self.assertIn('\\"1.5\\"', market_data)
        self.assertNotIn('\\"1.4\\"', market_data)
        self.assertNotIn('\\"max_stop_points\\"', market_data)
        self.assertIn('\\"terminal_indicators\\"', market_data)
        self.assertNotIn("iCustom", market_data)
        self.assertIn("ComputeClosedDailyVwap", market_data)
        self.assertIn("ComputeFormingDailyVwap", market_data)
        self.assertIn('\\"forming_candle\\"', market_data)
        self.assertIn("CopyMarketIndicatorValues(g_market_ema_9_handle, 0, 1, live_ema_9)", market_data)
        self.assertIn("CopyBuffer(handle, 0, start_shift, count, values)", market_data)
        self.assertIn("iBarShift(symbol, PERIOD_M5, rates[candle_index].time, true)", market_data)
        self.assertIn("oldest_shift - shift", market_data)
        self.assertIn("rates[i].time + 300 > to_server_time", market_data)
        self.assertIn("live_bars[0].time + 300 > to_server_time", market_data)
        self.assertIn("MathMin(written, 288)", market_data)
        # Missing/stale BID/ASK must not abort capture: current_quote is omitted.
        self.assertIn("bool include_quote =", market_data)
        self.assertIn("string current_quote_json = \"\";", market_data)
        self.assertIn("if(include_quote)", market_data)
        self.assertIn("current_quote_json +", market_data)
        self.assertIn('body += ",\\"current_quote\\",\\"current_quote.bid\\",\\"current_quote.ask\\"";', market_data)
        self.assertNotIn("Cotação bid/ask atual indisponível ou inconsistente", market_data)
        self.assertNotIn("Última cotação está desatualizada para a janela de polling", market_data)
        self.assertNotIn('\\"max_loss_per_trade\\"', market_data)
        self.assertNotIn('\\"daily_loss_limit\\"', market_data)

    def test_mql_request_and_response_use_schema_15_and_derive_levels_locally(self):
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        client = (EA / "Include/BackendClient.mqh").read_text(encoding="utf-8")
        execution = (EA / "Include/Execution.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn('\\"schema_version\\":\\"1.5\\"', market_data)
        self.assertIn('JsonString(tokens, 0, "schema_version") != "1.5"', client)
        # The decision carries only the direction; the EA derives SL/TP locally.
        self.assertNotIn('"stop_loss"', client)
        self.assertNotIn('"take_profit"', client)
        self.assertIn("ExecutionLevels(buy, entry, stop_distance_points, tick_size, rr_multiple,", execution)
        self.assertIn("double minimum_distance = (double)stops_level * point;", execution)
        self.assertIn('\\"stops_level_points\\"', market_data)
        # Post-trade protection compares the real position with the effective levels.
        self.assertIn("MathAbs(actual_sl - g_analysis.execution_sl)", source)
        self.assertIn("MathAbs(actual_tp - g_analysis.execution_tp)", source)

    def test_unavailable_market_volumes_are_not_replaced_with_zeros(self):
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        self.assertIn('\\"buy_volume\\":null,\\"sell_volume\\":null', market_data)
        self.assertIn('directional_volume_available ? "true" : "false"', market_data)
        self.assertIn('directional_volume_available ? DoubleToString(buy_volume, 4) : "null"', market_data)
        self.assertIn('directional_volume_available ? DoubleToString(sell_volume, 4) : "null"', market_data)
        self.assertIn('string real_volume = "null"', market_data)


class MqlNoSignalContractTests(unittest.TestCase):
    def test_http_diagnostics_classify_status_transport_and_anomalous_returns(self):
        client = (EA / "Include/BackendClient.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("call_result < 0", client)
        self.assertIn("call_result < 100 || call_result > 599", client)
        self.assertIn("http_status = call_result;", client)
        self.assertIn("GetLastError()", client)
        self.assertIn("received_bytes=%d; safe_headers=%s", client)
        self.assertIn("request_id=%s;", client)
        self.assertIn('"content-type" || name == "content-length"', client)
        self.assertNotIn("response_headers)", source)
        self.assertNotIn("authorization", client.lower())
        self.assertIn("http_error + \"; \" + http_diagnostic", source)
    def test_reason_codes_and_absent_sources_are_handled_fail_closed(self):
        client = (EA / "Include/BackendClient.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        self.assertIn("IsStableReasonCode(analysis.reason_code)", client)
        self.assertIn('if(type == "technical") technical_found = true;', client)
        self.assertIn('type == "technical" && status != "valid" && status != "insufficient"', client)
        self.assertIn("if(!technical_found)", client)
        self.assertIn("analysis.valid = true;", client)
        self.assertIn("analysis.actionable = false;", client)
        self.assertIn("analysis.reason_code", panel)
        self.assertIn("analysis.reason", panel)
        self.assertIn("ZeroMemory(g_analysis);", source)
        self.assertIn('manual ? "manual_response_rejected" : "response_rejected"', source)

    def test_complete_request_is_logged_before_http_for_every_response(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        audit = (EA / "Include/AuditLog.mqh").read_text(encoding="utf-8")
        run = source[source.index("void RunAnalysis("):source.index("int OnInit()")]
        capture = run.index("if(!BuildMarketSnapshot(")
        record = run.index('if(!RecordEvent("request_snapshot", g_last_request_id, body))')
        post = run.index("if(!PostMarketSnapshot(")
        pending_guard = run.index("if(g_analysis_in_progress)")
        self.assertLess(capture, record)
        self.assertLess(record, post)
        self.assertLess(pending_guard, capture)
        self.assertIn("return;", run[record:post])
        self.assertIn("InpHttpTimeoutMs, g_last_request_id, body", run)
        self.assertIn('RecordEvent(manual ? "manual_backend_error" : "backend_error", g_last_request_id', run)
        self.assertIn('RecordEvent(manual ? "manual_backend_response" : "backend_response", g_last_request_id', run)
        self.assertNotIn("retry", run.lower())
        self.assertIn("written == (uint)(byte_count - 1)", audit)
        self.assertNotIn("POST snapshot M5/7d", run)

    def test_terminal_indicator_dependency_and_audit_payload_are_explicit(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        install = (EA / "INSTALL.md").read_text(encoding="utf-8")
        self.assertNotIn('tester_indicator "Daily_VWAP', source)
        self.assertIn("ReleaseMarketIndicatorHandles();", source)
        self.assertIn('Daily_VWAP: typical price weighted by tick_volume (minimum 1), reset by broker server day', market_data)
        self.assertIn("request_snapshot", install)
        self.assertNotIn("MQL5/Indicators/Daily_VWAP.ex5", install)
        self.assertIn("WINDOW_HOURS", panel)
        self.assertIn('"WINDOW_HOURS"', panel)
        self.assertIn("int PanelReadWindowHours()", panel)
        self.assertIn("window_hours_changed", source)
        self.assertIn("window_hours_change_rejected", source)
        self.assertIn("g_snapshot_window_hours", source)
        self.assertNotIn("IntegerToString(InpSnapshotWindowHours)", panel)


class MqlDailyRiskTests(unittest.TestCase):
    def test_daily_points_are_scoped_and_do_not_close_positions(self):
        daily = (EA / "Include/DailyRisk.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        math = (EA / "Include/DailyMath.mqh").read_text(encoding="utf-8")
        self.assertIn("HistorySelect(0, server_now)", daily)
        self.assertIn("deal_magic != magic", daily)
        self.assertIn("DEAL_SYMBOL) != symbol", daily)
        self.assertIn("POSITION_MAGIC) != magic", daily)
        self.assertIn("DailyClosedPoints(positions[index].direction", daily)
        self.assertIn("Histórico indica posição aberta não encontrada", daily)
        self.assertIn("Aumento ou intervenção externa na posição requer conferência", daily)
        self.assertIn("Reversão ou fechamento especial requer conferência", daily)
        self.assertIn("Fechamento inconsistente com o histórico da posição", daily)
        self.assertIn("Histórico de negócios incompleto", daily)
        self.assertNotIn("POSITION_PROFIT", daily)
        self.assertNotIn("CloseManagedPositions(InpMagicNumber", source)
        self.assertIn("UpdateDailyRisk();", source)
        self.assertIn("direction * (exit_price - average) * volume", math)
        self.assertNotIn("SYMBOL_POINT", daily)

    def test_daily_state_migration_versions_units_and_fails_closed(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("ATEA_MKT1_", source)
        self.assertIn("ATEA_PTS_", source)
        self.assertIn("ATEA_DAILY_", source)
        self.assertIn("Marco legado em pontos SYMBOL_POINT não pode ser convertido com segurança", source)
        self.assertIn("if(old_block == 1.0)", source)
        self.assertIn("g_daily_limit_reached = true;", source)
        self.assertIn("g_execution_blocked = true;", source)

    def test_final_order_gate_rechecks_levels_and_net_costs(self):
        execution = (EA / "Include/Execution.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        # Levels are derived from the live quote and the configured distance.
        self.assertIn("ExecutionLevels(buy, entry, stop_distance_points, tick_size, rr_multiple,", execution)
        self.assertIn("executed_entry = entry;", execution)
        # Stops level is checked from the closing side (broker rule).
        self.assertIn("double closing_price = (buy ? tick.bid : tick.ask);", execution)
        self.assertIn("closing_price - executed_sl < minimum_distance", execution)
        self.assertNotIn("actual_stop_points > max_stop_points", execution)
        self.assertNotIn("actual_risk", execution)
        self.assertIn("round_trip_cost_per_contract * volume", execution)
        self.assertNotIn("max_loss", execution)
        self.assertIn("estimated_target_profit - total_cost", execution)
        self.assertIn("net_expected_reward <= 0", execution)
        apply_end = source.index("bool ApplyReviewedPositionExit") if "bool ApplyReviewedPositionExit" in source else source.index("void RunAnalysis")
        apply = source[source.index("bool ApplyCurrentAnalysis"):apply_end]
        self.assertGreaterEqual(apply.count("UpdateDailyRisk();"), 2)
        self.assertIn("ValidateRiskPreferences(preference_error)", apply)
        self.assertLess(apply.rindex("UpdateDailyRisk();"), apply.index("ValidateAndSendMarketOrder("))
        # Effective levels reach the audit log and the post-trade check.
        self.assertIn("g_analysis.execution_entry", source)
        self.assertIn("drift=%+.2f", source)

    def test_daily_block_survives_restart_and_resets_without_reenabling(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        self.assertIn("GlobalVariableSet(name, 0.0)", source)
        self.assertIn("GlobalVariablesFlush()", source)
        self.assertIn("LoadDailyBlock(trading_day)", source)
        self.assertIn("if(stored_day < trading_day)", source)
        self.assertIn("stored_day > trading_day", source)
        self.assertIn("GlobalVariableCheck(name + \"_base\")", source)
        self.assertIn("GlobalVariableCheck(name + \"_block\")", source)
        self.assertIn("if(GetLastError() != 0)", source)
        self.assertIn("g_daily_limit_reached = LoadDailyBlock(trading_day)", source)
        self.assertIn("g_daily_baseline = g_daily_total_pnl", source)
        reactivation = source[source.index("if(g_automation_enabled && !was_enabled)"):]
        self.assertLess(reactivation.index("UpdateDailyRisk();"), reactivation.index("g_daily_baseline = g_daily_total_pnl"))
        self.assertIn('sparam == "ATEA_CONFIRM_HISTORY"', source)
        self.assertIn("if(g_execution_blocked)", source)
        self.assertIn("else if(g_history_confirmed)", source)
        self.assertIn("else if(GlobalVariableCheck(name)", source)
        self.assertIn("g_execution_blocked || !g_history_confirmed || g_daily_limit_reached", source)
        self.assertNotIn("PositionClose(", source)
        self.assertIn("DAILY_PNL", panel)
        self.assertIn("DAILY_STATE", panel)
        self.assertIn("DAILY_CLOSE", panel)

    def test_analysis_rechecks_daily_block_before_any_capture_or_http(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        run = source[source.index("void RunAnalysis("):source.index("int OnInit()")]
        self.assertLess(run.index("UpdateDailyRisk();"), run.index("BuildMarketSnapshot("))
        self.assertLess(run.index("UpdateDailyRisk();"), run.index("PostMarketSnapshot("))
        self.assertIn("if(g_daily_limit_reached)", run)
        self.assertIn("novas consultas e ordens suspensas", run)


class MqlTesterSnapshotTests(unittest.TestCase):
    def test_tester_only_exports_snapshot_without_entering_live_handlers(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        exporter = source[source.index("void ExportTesterSnapshot()"):source.index("string DailyBlockGlobalName()")]
        self.assertIn("BuildMarketSnapshot(", exporter)
        self.assertIn("FileWriteString(handle, body)", exporter)
        self.assertIn("FileIsExist(filename)", exporter)
        self.assertNotIn("PostMarketSnapshot(", exporter)
        self.assertNotIn("ValidateAndSendMarketOrder(", exporter)
        init = source[source.index("int OnInit()"):source.index("void OnDeinit(")]
        self.assertLess(init.index("MQLInfoInteger(MQL_TESTER)"), init.index("PanelCreate("))
        self.assertIn("MQLInfoInteger(MQL_OPTIMIZATION)", init)
        for name, following in (("void OnTimer()", "void OnChartEvent("),
                                ("void OnChartEvent(", "void OnTradeTransaction(")):
            handler = source[source.index(name):source.index(following)]
            self.assertIn("if(MQLInfoInteger(MQL_TESTER))", handler)
        tick = source[source.index("void OnTick()"):source.index("void OnTimer()")]
        self.assertIn("ExportTesterSnapshot();", tick)

    def test_tabbed_ui_history_confirmation_and_help_are_separate_actions(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        for tab_name, label in (("TAB_INICIO", "Início"), ("TAB_CONFIG", "Configurações"), ("TAB_AJUDA", "Ajuda")):
            with self.subTest(tab=tab_name):
                self.assertIn(f'"{tab_name}"', panel)
                self.assertIn(f'"{label}"', panel)
        self.assertIn('PanelAddCard(PANEL_TAB_INICIO, "ACTIONS_SECTION"', panel)
        self.assertIn('PanelAddButtonField(PANEL_TAB_INICIO, "CONFIRM_HISTORY"', panel)
        self.assertIn('"CONFIRMAR"', panel)
        self.assertIn('"LIGAR AUTOMAÇÃO"', panel)
        self.assertIn('"DESLIGAR AUTOMAÇÃO"', panel)
        self.assertIn('"ANÁLISE MANUAL"', panel)
        self.assertIn('"APLICAR ANÁLISE"', panel)
        for legacy in ("HISTORY_HELP", "PanelOpenHistoryHelp", "PanelCloseHistoryHelp", "ACTIONS_HELP_LEGEND"):
            self.assertNotIn(legacy, panel)
            self.assertNotIn(legacy, source)

        nav = panel[panel.index("bool PanelHandleNavigationEvent"):panel.index("bool PanelHandleChartEvent")]
        for marker in ("PANEL_TAB_INICIO", "PANEL_TAB_CONFIG", "PANEL_TAB_AJUDA", "PanelSelectTab",
                       'PanelFullName("DOCK")'):
            self.assertIn(marker, nav)
        for forbidden in ("g_automation_enabled", "automation_enabled", "g_history_confirmed", "RunAnalysis",
                          "ApplyCurrentAnalysis", "ValidateAndSendMarketOrder", "PersistDailyBlock",
                          "InvalidateAnalysisForChangedSettings"):
            self.assertNotIn(forbidden, nav)

        confirmation_start = source.index('if(id == CHARTEVENT_OBJECT_CLICK && sparam == "ATEA_CONFIRM_HISTORY")')
        confirmation = source[confirmation_start:source.index("double requested_volume")]
        self.assertNotIn("PanelHandleNavigationEvent", confirmation)
        self.assertIn("if(!PanelHandleChartEvent", source)
        nav_guard_pos = source.index("if(PanelHandleNavigationEvent(id, lparam, dparam, sparam))")
        self.assertLess(nav_guard_pos, confirmation_start)
        nav_guard_block = source[nav_guard_pos:confirmation_start]
        self.assertIn("return;", nav_guard_block)
        if "UpdatePanel" in nav_guard_block:
            self.assertIn("g_panel_action_message", nav_guard_block)
            self.assertLess(nav_guard_block.index("g_panel_action_message"), nav_guard_block.index("UpdatePanel"))
        for forbidden in ("PersistDailyBlock", "RunAnalysis(", "ApplyCurrentAnalysis("):
            self.assertNotIn(forbidden, nav_guard_block)

        handler = panel[panel.index("bool PanelHandleChartEvent"):panel.index("// Preview of the executable plan")]
        self.assertNotIn("CONFIRM_HISTORY", handler)
        self.assertNotIn("TAB_INICIO", handler)
        self.assertNotIn("TAB_CONFIG", handler)
        self.assertNotIn("TAB_AJUDA", handler)

    def test_tabbed_panel_without_scroll_hides_inactive_items_without_layout_in_update(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        self.assertIn("CHART_HEIGHT_IN_PIXELS", panel)
        self.assertIn("CHARTEVENT_CHART_CHANGE", panel)
        self.assertIn("OBJPROP_TIMEFRAMES", panel)
        self.assertIn("OBJ_NO_PERIODS", panel)
        self.assertIn("OBJ_ALL_PERIODS", panel)
        for legacy_scroll in (
            "PanelScrollBy",
            "PanelLayoutItems",
            "g_panel_scroll",
            "g_panel_content_height",
            "g_panel_viewport_height",
            "PanelMaxOffset",
            "CHARTEVENT_MOUSE_WHEEL",
            "CHART_EVENT_MOUSE_WHEEL",
            "CHARTEVENT_OBJECT_DRAG",
            "SCROLL_UP",
            "SCROLL_DOWN",
            "SCROLL_TRACK",
            "SCROLL_THUMB",
            "PANEL_SCROLL_STEP",
            "g_saved_mouse_wheel_event",
            "GlobalVariablesFlush",
            "ROLAGEM E NAVEGAÇÃO",
        ):
            with self.subTest(legacy_scroll=legacy_scroll):
                self.assertNotIn(legacy_scroll, panel)
        update_block = panel[panel.index("void PanelUpdate("):panel.index("void PanelRemove()")]
        self.assertNotIn("PanelApplyChrome", update_block)
        self.assertNotIn("PanelComputeGroupPositions", update_block)
        self.assertNotIn("OBJPROP_YDISTANCE", update_block)
        self.assertNotIn("OBJPROP_XDISTANCE", update_block)
        self.assertNotIn("OBJPROP_TIMEFRAMES", update_block)
        for help_topic in (
            "O QUE A FERRAMENTA FAZ",
            "ABA INÍCIO: BOTÕES E ESTADO",
            "ABA CONFIGURAÇÕES: CAMPOS",
            "PROPRIEDADES DO EA (ENTRADAS ANTES DE INICIAR)",
            "ABAS E NAVEGAÇÃO",
            "SEGURANÇA E ESTADO PERSISTIDO",
        ):
            self.assertIn(help_topic, panel)

    def test_panel_stays_inside_mt5_with_optional_dedicated_boleta_window(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        config = (EA / "Include/Config.mqh").read_text(encoding="utf-8")
        install = (EA / "INSTALL.md").read_text(encoding="utf-8")
        self.assertIn("InpDedicatedBoletaWindow = false", config)
        for marker in (
            "CHART_IS_DOCKED",
            "CHART_BRING_TO_TOP",
            "CHART_SHOW",
            "CHART_COLOR_BACKGROUND",
            "CHART_FOREGROUND",
            "InpDedicatedBoletaWindow",
            "PanelRestoreHostChart",
            "PanelComputeGroupPositions",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, panel)
        self.assertIn('"DOCK"', panel)
        self.assertIn('"DESACOPLAR"', panel)
        self.assertIn('"ACOPLAR"', panel)
        for forbidden in (
            "CHART_IS_DOCKED, false",
            "CHART_FLOAT_",
            "GlobalVariableSet",
            "ATEA_WND_",
            "AJUSTAR",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, panel)
        btn = panel[panel.index("void PanelHandleDockButton()"):panel.index("void PanelBuildContent(")]
        self.assertIn("ChartOpen(", btn)
        self.assertIn("PanelSaveAndIsolateHostChart()", btn)
        self.assertIn("ChartSetInteger(0, CHART_IS_DOCKED, true)", btn)
        self.assertIn("CHART_BRING_TO_TOP", btn)
        self.assertIn("PanelRestoreHostChart()", btn)
        self.assertIn("ChartClose(g_separated_candles_chart_id)", btn)
        close_pos = btn.index("ChartClose(g_separated_candles_chart_id)")
        self.assertLess(btn.index("g_separated_candles_chart_id != ChartID()"), close_pos)
        self.assertLess(btn.index('ChartSymbol(g_separated_candles_chart_id) != ""'), close_pos)
        create_fn = panel[panel.index("void PanelCreate("):panel.index("void PanelSetAutomation(")]
        self.assertIn("g_separated_candles_chart_id = 0;", create_fn)
        self.assertIn("InpDedicatedBoletaWindow", install)
        self.assertIn("DESACOPLAR", install)
        self.assertIn("ACOPLAR", install)
        self.assertIn("sem rolagem", install)

    def test_panel_create_sweeps_orphan_objects_and_logs_build_timestamp(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        install = (EA / "INSTALL.md").read_text(encoding="utf-8")
        self.assertIn("void PanelDeleteAllObjects()", panel)
        del_fn = panel[panel.index("void PanelDeleteAllObjects()"):panel.index("void PanelSetText(")]
        self.assertIn("ObjectsTotal(0)", del_fn)
        self.assertIn("ObjectName(0, i)", del_fn)
        self.assertIn("StringFind(name, PANEL_PREFIX) == 0", del_fn)
        self.assertIn("ObjectDelete(0, name)", del_fn)
        create_fn = panel[panel.index("void PanelCreate("):panel.index("void PanelSetAutomation(")]
        self.assertIn("PanelDeleteAllObjects();", create_fn)
        self.assertLess(create_fn.index("PanelDeleteAllObjects();"), create_fn.index("PanelBuildContent("))
        remove_fn = panel[panel.index("void PanelRemove()"):]
        self.assertIn("PanelDeleteAllObjects();", remove_fn)
        self.assertIn("interface por abas sem rolagem", source)
        self.assertIn("__DATETIME__", source)
        self.assertIn("TIME_DATE|TIME_MINUTES|TIME_SECONDS", source)
        self.assertNotIn("__TIME__", source)
        self.assertIn("PanelDeleteAllObjects", install)
        self.assertIn("ATEA_SCROLL_", install)
        self.assertIn("Ctrl+B", install)

    def test_mql_sources_avoid_c_only_time_macro_and_unsupported_escapes(self):
        root = EA
        sources = list(root.rglob("*.mq5")) + list(root.rglob("*.mqh"))
        self.assertGreater(len(sources), 5)
        for path in sources:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path.relative_to(root))):
                self.assertNotIn("__TIME__", text)
                self.assertNotIn(r'"\b"', text)
                self.assertNotIn(r'"\f"', text)
        json_mqh = (EA / "Include/Json.mqh").read_text(encoding="utf-8")
        self.assertIn("value += ShortToString(8);", json_mqh)
        self.assertIn("value += ShortToString(12);", json_mqh)

    def test_history_confirmation_shows_acceptance_or_block_reason(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        confirmation = source[source.index('if(id == CHARTEVENT_OBJECT_CLICK && sparam == "ATEA_CONFIRM_HISTORY")'):
                              source.index("double requested_volume")]
        for feedback in (
            "Confirmação bloqueada:",
            "Histórico confirmado · automação ativa",
            "Histórico confirmado, mas o limite diário está atingido",
            "Histórico confirmado · automação não ativada:",
        ):
            with self.subTest(feedback=feedback):
                self.assertIn(feedback, confirmation)
        self.assertIn("if(!PersistDailyBlock(day))", confirmation)
        self.assertIn("g_history_confirmed = true;", confirmation)
        self.assertLess(source.index("if(PanelHandleNavigationEvent"),
                        source.index("if(!PanelHandleChartEvent"))

    def test_auto_start_is_gated_and_fixture_cannot_order(self):
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("const bool AUTO_START_ENABLED = true;", source)
        init = source[source.index("int OnInit()"):source.index("void OnDeinit(")]
        self.assertIn("if(AUTO_START_ENABLED && !g_daily_limit_reached)", init)
        self.assertLess(init.index("CanEnableAutomation(enable_error)"), init.index("g_automation_enabled = true;"))
        enable = source[source.index("bool CanEnableAutomation("):source.index("void UpdatePanel(")]
        for gate in ("g_execution_blocked", "!g_history_confirmed", "InpUseFixture",
                     "HasPositionForSymbol", "HasActiveOrderForSymbol", "ValidateRiskPreferences",
                     "ValidateConfiguredVolume", "TERMINAL_TRADE_ALLOWED"):
            with self.subTest(gate=gate):
                self.assertIn(gate, enable)
        fixture = source[source.index("void BuildFixtureAnalysis("):source.index("bool ApplyCurrentAnalysis(")]
        self.assertNotIn("ValidateAndSendMarketOrder(", fixture)
        timer = source[source.index("void OnTimer()"):source.index("void OnChartEvent(")]
        self.assertLess(timer.index("if(InpUseFixture)"), timer.index("if(g_automation_enabled)"))


if __name__ == "__main__":
    unittest.main()
