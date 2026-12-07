import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EA = ROOT / "MQL5/Experts/AssistedTradingEA"


class MqlRiskPreferenceContractTests(unittest.TestCase):
    def test_panel_edits_and_validates_all_risk_preferences(self):
        panel = (EA / "Include/Panel.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        for field in ("RR", "MAX_STOP", "ROUND_TRIP_COST", "DAILY_LOSS"):
            with self.subTest(field=field):
                self.assertIn(f'PANEL_PREFIX + "{field}"', panel)
                self.assertIn(f'"ATEA_{field}"', source)
        for setting in ("risk_reward_preference", "max_stop_points", "round_trip_cost_per_contract", "daily_loss_limit"):
            with self.subTest(setting=setting):
                self.assertIn(setting, source)
        self.assertIn("ValidateRiskPreferences", source)
        self.assertIn("Configure perda máxima diária positiva", source)
        self.assertIn('JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0', panel)
        self.assertIn("number != MathRound(number)", panel)
        invalid_volume = source[source.index('if(sparam == "ATEA_VOLUME" && !ValidateConfiguredVolume'):]
        self.assertIn("g_automation_enabled = false;", invalid_volume.split("else if", 1)[0])

    def test_mql_snapshot_serializes_contract_and_symbol_properties(self):
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        for key in (
            "schema_version", "symbol_properties", "point", "tick_size", "tick_value_loss",
            "tick_value_profit", "stops_level_points", "risk_reward", "max_stop_points",
            "round_trip_cost_per_contract", "contracts",
        ):
            with self.subTest(key=key):
                self.assertIn(f'\\"{key}\\"', market_data)
        self.assertIn('\\"1.2\\"', market_data)
        self.assertNotIn('\\"max_loss_per_trade\\"', market_data)
        self.assertNotIn('\\"daily_loss_limit\\"', market_data)

    def test_unavailable_market_volumes_are_not_replaced_with_zeros(self):
        market_data = (EA / "Include/MarketData.mqh").read_text(encoding="utf-8")
        self.assertIn('\\"buy_volume\\":null,\\"sell_volume\\":null', market_data)
        self.assertIn('directional_volume_available ? "true" : "false"', market_data)
        self.assertIn('directional_volume_available ? DoubleToString(buy_volume, 4) : "null"', market_data)
        self.assertIn('directional_volume_available ? DoubleToString(sell_volume, 4) : "null"', market_data)
        self.assertIn('string real_volume = "null"', market_data)


class MqlNoSignalContractTests(unittest.TestCase):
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
        self.assertLess(capture, record)
        self.assertLess(record, post)
        self.assertIn("return;", run[record:post])
        self.assertIn("written == (uint)(byte_count - 1)", audit)
        self.assertNotIn("POST snapshot M5/7d", run)


class MqlDailyRiskTests(unittest.TestCase):
    def test_daily_points_are_scoped_and_do_not_close_positions(self):
        daily = (EA / "Include/DailyRisk.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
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

    def test_final_order_gate_rechecks_stop_and_net_costs(self):
        execution = (EA / "Include/Execution.mqh").read_text(encoding="utf-8")
        source = (EA / "AssistedTradingEA.mq5").read_text(encoding="utf-8")
        self.assertIn("actual_stop_points > max_stop_points", execution)
        self.assertIn("round_trip_cost_per_contract * volume", execution)
        self.assertNotIn("max_loss", execution)
        self.assertIn("estimated_target_profit - total_cost", execution)
        self.assertIn("net_expected_reward <= 0", execution)
        apply = source[source.index("bool ApplyCurrentAnalysis"):source.index("void RunAnalysis")]
        self.assertGreaterEqual(apply.count("UpdateDailyRisk();"), 2)
        self.assertIn("ValidateRiskPreferences(preference_error)", apply)
        self.assertLess(apply.rindex("UpdateDailyRisk();"), apply.index("ValidateAndSendMarketOrder("))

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
        self.assertIn("g_execution_blocked || g_history_confirmed || GlobalVariableCheck(name)", source)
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
