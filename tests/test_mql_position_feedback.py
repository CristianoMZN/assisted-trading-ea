import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EA = ROOT / "MQL5/Experts/AssistedTradingEA"


def read_source(relative):
    return (EA / relative).read_text(encoding="utf-8")


class MqlPositionFeedbackPanelTests(unittest.TestCase):
    def test_input_default_and_documentation(self):
        config = read_source("Include/Config.mqh")
        install = read_source("INSTALL.md")
        self.assertIn("InpPositionFeedbackEnabled = false", config)
        self.assertIn("InpPositionFeedbackEnabled", install)
        self.assertIn("Feedback de posição", install)

    def test_config_toggle_keeps_fixed_cards_and_bounds(self):
        panel = read_source("Include/Panel.mqh")
        self.assertEqual(panel.count("PanelAddCard(PANEL_TAB_"), 7)
        # Card CONFIG_INFO_SECTION sits at cy=400, natural_h=116 below CONFIG_SECTION.
        self.assertIn('PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_INFO_SECTION", 400, 116)', panel)
        match = re.search(
            r'PanelAddButtonField\(PANEL_TAB_CONFIG,\s*"POSITION_FEEDBACK",\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),',
            panel,
        )
        self.assertIsNotNone(match)
        x, cy, w, h = (int(g) for g in match.groups())
        self.assertGreaterEqual(cy, 400)
        self.assertLessEqual(cy + h, 400 + 116)
        self.assertGreater(cy, 442 + 13, "button must not overlap the 3 info labels above it")
        self.assertLessEqual(x + w, 492)

        self.assertIn("void PanelSetPositionFeedback(const bool enabled)", panel)
        self.assertIn("FEEDBACK DE POSIÇÃO: LIGADO", panel)
        self.assertIn("FEEDBACK DE POSIÇÃO: DESLIGADO", panel)

        handler = panel[panel.index("bool PanelHandleChartEvent"):panel.index("// Preview of the executable plan")]
        self.assertIn('object_name == PanelFullName("POSITION_FEEDBACK")', handler)
        self.assertIn("position_feedback_enabled = !position_feedback_enabled;", handler)
        for forbidden in ("CONFIRM_HISTORY", "TAB_INICIO", "TAB_CONFIG", "TAB_AJUDA", "RunAnalysis"):
            self.assertNotIn(forbidden, handler)

        update_block = panel[panel.index("void PanelUpdate("):panel.index("void PanelRemove()")]
        for forbidden in ("PanelApplyChrome", "PanelComputeGroupPositions", "OBJPROP_YDISTANCE",
                          "OBJPROP_XDISTANCE", "OBJPROP_TIMEFRAMES"):
            self.assertNotIn(forbidden, update_block)
        self.assertIn('"REVISAR POSIÇÃO"', update_block)
        self.assertIn('"FECHAR POSIÇÃO"', update_block)
        self.assertIn("has_current_close", update_block)
        self.assertIn("position_feedback_enabled", update_block)

        # Help keeps exact 6 headers and 24 body lines fitting on one screen.
        self.assertEqual(panel.count('PanelAddHelpHeader("'), 6)
        self.assertEqual(panel.count('PanelAddHelpBody("'), 24)
        help_block = panel[panel.index("PanelAddHelpHeader("):]
        for text in re.findall(r'PanelAddHelpBody\("([^"]+)"\)', help_block):
            self.assertLessEqual(len(text), 76, f"help line too long: {text}")

    def test_onchart_toggle_invalidates_analysis_without_side_effects(self):
        source = read_source("AssistedTradingEA.mq5")
        toggle_start = source.index('sparam == "ATEA_POSITION_FEEDBACK"')
        block = source[toggle_start:toggle_start + 700]
        self.assertIn("g_position_feedback_enabled = requested_feedback;", block)
        self.assertIn("InvalidateAnalysisForChangedSettings();", block)
        self.assertIn('"position_feedback_changed"', block)
        self.assertIn("return;", block)
        self.assertNotIn("PersistDailyBlock", block)
        self.assertNotIn("RunAnalysis(", block)
        self.assertNotIn("ApplyCurrentAnalysis(", block)


class MqlPositionFeedbackContractTests(unittest.TestCase):
    def test_snapshot_serializes_position_feedback_without_daily_limit(self):
        market = read_source("Include/MarketData.mqh")
        for key in ("position_feedback", "position_id", "direction", "volume", "entry_price",
                    "stop_loss", "take_profit", "opened_at", "unrealized_profit", "daily_realized_points"):
            self.assertIn(f'\\"{key}\\"', market)
        self.assertNotIn('\\"daily_loss_limit\\"', market)
        self.assertIn('matching expected_position_identifier', market)
        self.assertIn("matches != 1", market)
        self.assertIn("found_identifier != expected_position_identifier", market)
        self.assertIn('OrderGetString(ORDER_SYMBOL) == symbol', market)
        # Closes preferences object, appends optional feedback and closes root object.
        self.assertIn('position_feedback_json + "}"', market)

    def test_mql5_serializer_and_parser_keys_match_python_validators(self):
        market = read_source("Include/MarketData.mqh")
        client = read_source("Include/BackendClient.mqh")
        builder_start = market.index("bool BuildPositionFeedbackJson(")
        fragment_block = market[market.index("   fragment = ", builder_start):market.index("   return true;", builder_start)]
        serialized_keys = set(re.findall(r'\\"([a-z_]+)\\":', fragment_block))
        self.assertEqual(serialized_keys, {
            "position_feedback", "position_id", "direction", "volume", "entry_price",
            "stop_loss", "take_profit", "opened_at", "unrealized_profit", "daily_realized_points",
        })

        parse_start = client.index('if(status == "position_feedback")')
        review_block = client[parse_start:client.index("if(expected_position_feedback)", parse_start)]
        review_obj = review_block[review_block.index('int review = JsonFind('):]
        read_keys = set(re.findall(r'Json(?:String|Number|Find)\(tokens, review,\s*"([a-z_]+)"', review_obj))
        self.assertEqual(read_keys, {
            "action", "position_id", "direction", "confidence", "scenario", "reference_price",
        })

    def test_parse_analysis_response_is_strict_and_fail_closed(self):
        client = read_source("Include/BackendClient.mqh")
        start = client.index("bool ParseAnalysisResponse(")
        end = client.index("string SafeResponseHeaderSummary")
        parse = client[start:end]
        self.assertLess(parse.index('if(status == "no_signal")'), parse.index('if(status == "position_feedback")'))
        review = parse[parse.index('if(status == "position_feedback")'):parse.index("if(expected_position_feedback)")]
        self.assertIn("if(!expected_position_feedback || expected_position_identifier == 0", review)
        self.assertIn('tokens[decision].type != JSON_NULL', review)
        self.assertIn("tokens[position_id_index].type == JSON_STRING", review)
        self.assertIn("StringToInteger(position_id_text) != expected_position_identifier", review)
        self.assertIn("direction != expected_position_direction", review)
        self.assertIn('(action != "HOLD" && action != "CLOSE")', review)
        self.assertIn("analysis.position_feedback = true;", review)
        self.assertIn("analysis.close_position = (action == \"CLOSE\");", review)
        self.assertIn("analysis.actionable = false;", review)
        self.assertNotIn("analysis.actionable = true;", review)
        # Outside review mode, status=position_feedback cannot reach actionable branch.
        self.assertIn("if(expected_position_feedback)", parse[parse.index("if(status == \"position_feedback\")"):])
        self.assertIn('if(status != "actionable"', parse)


class MqlPositionFeedbackExecutionTests(unittest.TestCase):
    def test_close_order_uses_ticket_and_position_volume_without_sl_tp(self):
        execution = read_source("Include/Execution.mqh")
        start = execution.index("bool SendReviewedPositionExit(")
        close_fn = execution[start:]
        self.assertIn("TRADE_ACTION_DEAL", close_fn)
        self.assertIn("request.position = position_ticket;", close_fn)
        self.assertIn("request.volume = volume;", close_fn)
        self.assertIn("PositionGetDouble(POSITION_VOLUME)", close_fn)
        self.assertIn("order_type = (close_buy_position ? ORDER_TYPE_SELL : ORDER_TYPE_BUY)", close_fn)
        self.assertNotIn("request.sl =", close_fn)
        self.assertNotIn("request.tp =", close_fn)
        self.assertLess(close_fn.index("OrderCheck("), close_fn.index("OrderSend("))
        self.assertIn("position_direction != expected_direction", close_fn)
        self.assertIn("ambiguous = true;", close_fn)
        self.assertIn("TRADE_RETCODE_TIMEOUT", close_fn)
        self.assertIn("TRADE_RETCODE_CONNECTION", close_fn)
        self.assertNotIn("PositionClose(", close_fn)

    def test_apply_reviewed_exit_revalidates_before_send(self):
        source = read_source("AssistedTradingEA.mq5")
        start = source.index("bool ApplyReviewedPositionExit(")
        fn = source[start:source.index("void RunAnalysis(", start)]
        for required in (
            "g_analysis.position_feedback", "g_analysis.close_position",
            "UpdateDailyRisk();", "g_daily_limit_reached", "g_execution_pending",
            "TimeGMT() >= g_analysis.expires_at", "AcquireExecutionLock",
            "SelectPositionByIdentifier(g_symbol, target_identifier)",
            "live_direction != expected_direction", 'RecordEvent("close_requested"',
            "SendReviewedPositionExit(", "g_execution_blocked = true;",
        ):
            self.assertIn(required, fn)
        self.assertLess(fn.index('RecordEvent("close_requested"'), fn.index("SendReviewedPositionExit("))
        amb_block = fn[fn.index("if(ambiguous)"):]
        self.assertIn("g_execution_blocked = true;", amb_block)
        self.assertIn("g_automation_enabled = false;", amb_block)
        self.assertLess(fn.index("SelectPositionByIdentifier(g_symbol, target_identifier)"),
                        fn.index("SendReviewedPositionExit("))
        self.assertNotIn("ValidateAndSendMarketOrder(", fn)
        self.assertNotIn("PositionClose(", fn)

    def test_run_analysis_never_auto_closes_in_manual_or_hold(self):
        source = read_source("AssistedTradingEA.mq5")
        run = source[source.index("void RunAnalysis("):source.index("int OnInit()")]
        self.assertIn("bool review_mode = (open_positions == 1 && !active_order && g_position_feedback_enabled);", run)
        self.assertIn("review_mode, review_identifier, review_direction", run)
        self.assertIn("if(g_analysis.position_feedback)", run)
        self.assertIn("ApplyReviewedPositionExit(false);", run)
        self.assertNotIn("ApplyReviewedPositionExit(true)", run)
        self.assertNotIn("ValidateAndSendMarketOrder(", run)
        # HOLD branch returns before any apply/close call.
        feedback_branch = run[run.index("if(g_analysis.position_feedback)"):]
        hold_branch = feedback_branch[feedback_branch.index("if(!g_analysis.close_position)"):feedback_branch.index("if(manual)")]
        self.assertIn("return;", hold_branch)
        self.assertNotIn("ApplyReviewedPositionExit", hold_branch)

    def test_ontrade_transaction_separates_close_from_entry_protection(self):
        source = read_source("AssistedTradingEA.mq5")
        ot = source[source.index("void OnTradeTransaction("):]
        close_branch_pos = ot.index("if(g_execution_pending && g_pending_is_close)")
        sltp_check_pos = ot.index("MathAbs(actual_sl - g_analysis.execution_sl)")
        self.assertLess(close_branch_pos, sltp_check_pos)
        close_block = ot[close_branch_pos:sltp_check_pos]
        self.assertIn("ReleaseExecutionLock(", close_block)
        self.assertIn("ZeroMemory(g_analysis);", close_block)
        self.assertIn("return;", close_block)

    def test_daily_loss_lock_still_never_closes_positions(self):
        source = read_source("AssistedTradingEA.mq5")
        daily = read_source("Include/DailyRisk.mqh")
        update_daily = source[source.index("void UpdateDailyRisk()"):source.index("bool ResolveConfiguredSymbol(")]
        for forbidden in ("SendReviewedPositionExit", "OrderSend", "PositionClose"):
            self.assertNotIn(forbidden, update_daily)
            self.assertNotIn(forbidden, daily)
        self.assertNotIn("PositionClose(", source)


if __name__ == "__main__":
    unittest.main()
