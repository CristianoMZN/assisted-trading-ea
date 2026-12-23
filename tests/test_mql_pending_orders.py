import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.backend_contract import validate_request, validate_response


ROOT = Path(__file__).resolve().parents[1]
EA = ROOT / "MQL5/Experts/AssistedTradingEA"


def read_source(relative):
    return (EA / relative).read_text(encoding="utf-8")


class MqlPendingConfigAndPanelTests(unittest.TestCase):
    def test_inputs_masks_and_documented_defaults(self):
        config = read_source("Include/Config.mqh")
        install = read_source("INSTALL.md")
        self.assertIn('input string InpAllowedEntryTypes = "MARKET";', config)
        self.assertIn("input int InpPendingOrderExpirationMinutes = 15;", config)
        for marker in (
            "#define ENTRY_TYPE_MASK_MARKET 1",
            "#define ENTRY_TYPE_MASK_LIMIT  2",
            "#define ENTRY_TYPE_MASK_STOP   4",
            "#define ENTRY_TYPE_MASK_ALL    7",
            "return (mask >= 1 && mask <= ENTRY_TYPE_MASK_ALL);",
            "int ParseAllowedEntryTypesMask(const string text)",
            "bool ValidatePendingExpirationMinutes(const int minutes, string &error)",
            "minutes >= 1 && minutes <= 240",
        ):
            self.assertIn(marker, config)
        parse_fn = config[config.index("int ParseAllowedEntryTypesMask("):config.index("string EntryTypesMaskCsv(")]
        # Empty token or unknown token returns 0 — never silent fallback to MARKET bit.
        self.assertIn("if(StringLen(token) == 0)\n         return 0;", parse_fn)
        self.assertIn("else\n         return 0;", parse_fn)
        for marker in (
            "InpAllowedEntryTypes", "InpPendingOrderExpirationMinutes",
            "Buy Limit", "Sell Limit", "Buy Stop", "Sell Stop",
            "ORDER_TIME_SPECIFIED", "ORDER_FILLING_RETURN",
        ):
            self.assertIn(marker, install)
        self.assertNotIn("toda ordem é a mercado pelo EA", read_source("Include/Panel.mqh"))

    def test_config_tab_layout_keeps_seven_cards_and_no_overlap(self):
        panel = read_source("Include/Panel.mqh")
        self.assertEqual(panel.count("PanelAddCard(PANEL_TAB_"), 7)
        self.assertIn('PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_SECTION", 4, 392)', panel)
        self.assertIn('PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_INFO_SECTION", 400, 116)', panel)

        # Minimum window height for all items is 614 px: content_top + stack + bottom margin.
        content_top = int(re.search(r"#define PANEL_CONTENT_TOP (\d+)", panel).group(1))
        bottom_margin = int(re.search(r"#define PANEL_BOTTOM_MARGIN (\d+)", panel).group(1))
        top_offset = int(re.search(r"#define PANEL_TOP_OFFSET (\d+)", panel).group(1))
        stack_h = 392 + 4 + 116
        self.assertEqual(content_top + top_offset + stack_h + bottom_margin, 614)

        # Seven numeric rows at 44 px pitch: label (14h), edit (24h from cy-3), note (13h from cy+22).
        self.assertIn("for(int i = 0; i < 7; i++)", panel)
        self.assertIn('cfg_names[6] = "WINDOW_HOURS";', panel)
        self.assertIn("int base_cy = 26 + i * 44;", panel)
        previous_note_bottom = 0
        for i in range(7):
            base_cy = 26 + i * 44
            label_top, label_bottom = base_cy, base_cy + 14
            edit_top, edit_bottom = base_cy - 3, base_cy + 21
            note_top, note_bottom = base_cy + 22, base_cy + 35
            self.assertLessEqual(label_bottom, edit_bottom + 1)
            self.assertGreaterEqual(note_top, edit_top)
            self.assertGreaterEqual(note_top, edit_bottom)
            self.assertLess(previous_note_bottom, label_top)
            previous_note_bottom = note_bottom
        last_note_bottom = previous_note_bottom
        self.assertLess(last_note_bottom, 330)  # WINDOW_HOURS note ends at 325; ENTRY_TYPE_LABEL cy = 330

        # Selector label, 3 buttons, and note inside CONFIG_SECTION (card bottom = 4 + 392 = 396).
        self.assertIn('PanelAddLabel(PANEL_TAB_CONFIG, "ENTRY_TYPE_LABEL", 26, 330,', panel)
        boxes = []
        for name in ("ENTRY_MARKET", "ENTRY_LIMIT", "ENTRY_STOP"):
            m = re.search(
                rf'PanelAddButtonField\(PANEL_TAB_CONFIG,\s*"{name}",\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),',
                panel,
            )
            self.assertIsNotNone(m, name)
            x, cy, w, h = (int(g) for g in m.groups())
            self.assertEqual((cy, h), (348, 24))
            self.assertGreaterEqual(cy, 330 + 14)
            self.assertLessEqual(x + w, 492)
            boxes.append((x, cy, x + w, cy + h))
        boxes.sort()
        for left, right in zip(boxes, boxes[1:]):
            self.assertLessEqual(left[2], right[0])  # no horizontal overlap between buttons
        self.assertIn('PanelAddLabel(PANEL_TAB_CONFIG, "ENTRY_TYPE_NOTE", 26, 376,', panel)
        self.assertLess(348 + 24, 376)  # buttons end before note starts
        self.assertLessEqual(376 + 13, 4 + 392)
        self.assertIn("object_name == PanelFullName(\"WINDOW_HOURS\")", panel)
        self.assertIn("number < 24 || number > 168 || number != MathRound(number)", panel)

    def test_panel_setters_handlers_and_help_invariants(self):
        panel = read_source("Include/Panel.mqh")
        self.assertIn("void PanelSetEntryTypes(const int mask)", panel)
        for text in ("MERCADO: SIM", "MERCADO: NÃO", "LIMIT: SIM", "LIMIT: NÃO", "STOP: SIM", "STOP: NÃO"):
            self.assertIn(text, panel)

        handler = panel[panel.index("bool PanelHandleChartEvent"):panel.index("// Preview of the executable plan")]
        self.assertIn("entry_types_mask ^ bit", handler)
        self.assertIn("next_mask == 0", handler)
        self.assertIn("entry_types_min_blocked = true;", handler)
        for forbidden in ("RunAnalysis", "OrderSend", "CONFIRM_HISTORY", "TAB_CONFIG", "ValidateAndSend"):
            self.assertNotIn(forbidden, handler)

        update_block = panel[panel.index("void PanelUpdate("):panel.index("void PanelRemove()")]
        for forbidden in ("PanelApplyChrome", "PanelComputeGroupPositions", "OBJPROP_YDISTANCE",
                          "OBJPROP_XDISTANCE", "OBJPROP_TIMEFRAMES"):
            self.assertNotIn(forbidden, update_block)
        self.assertIn("PanelPendingLevelsPreview", update_block)
        self.assertIn("PanelPendingDistancePreview", update_block)
        self.assertIn('"COLOCAR ORDEM PENDENTE"', update_block)
        self.assertIn('"ORDEM PENDENTE ATIVA"', update_block)
        self.assertIn("active_order_summary", update_block)

        self.assertEqual(panel.count('PanelAddHelpHeader("'), 6)
        self.assertEqual(panel.count('PanelAddHelpBody("'), 24)
        help_block = panel[panel.index("PanelAddHelpHeader("):]
        for text in re.findall(r'PanelAddHelpBody\("([^"]+)"\)', help_block):
            self.assertLessEqual(len(text), 76, f"help line too long: {text}")


class MqlPendingContractAndExecutionTests(unittest.TestCase):
    def test_snapshot_serializes_allowed_entry_types_from_mask(self):
        market = read_source("Include/MarketData.mqh")
        self.assertIn("const double round_trip_cost, const int entry_types_mask,", market)
        self.assertIn("if(!IsValidEntryTypesMask(entry_types_mask))", market)
        self.assertIn('\\"allowed_entry_types\\":" + AllowedEntryTypesJson(entry_types_mask)', market)
        # Position feedback fragment is still appended outside preferences.
        self.assertIn("position_feedback_json + \"}\"", market)

        source = read_source("AssistedTradingEA.mq5")
        self.assertIn("g_round_trip_cost_per_contract,\n                           g_allowed_entry_types_mask,", source)
        self.assertIn("ParseAllowedEntryTypesMask(InpAllowedEntryTypes)", source)

    def test_response_parser_validates_entry_type_and_entry_price_on_tick(self):
        client = read_source("Include/BackendClient.mqh")
        self.assertIn('(entry_type != "MARKET" && entry_type != "LIMIT" && entry_type != "STOP")', client)
        self.assertIn('JsonNumber(tokens, decision, "entry_price", -1.0)', client)
        self.assertIn("trigger_steps = analysis.entry_price / tick_size", client)
        self.assertNotIn('"stop_loss"', client)
        self.assertNotIn('"take_profit"', client)

        req = __import__("json").loads((ROOT / "contracts/examples/request-entry-types.json").read_text())
        validate_request(req)
        for name in ("response-buy-limit.json", "response-sell-limit.json",
                     "response-buy-stop.json", "response-sell-stop.json"):
            body = __import__("json").loads((ROOT / "contracts/examples" / name).read_text())
            validate_response(
                body, now=datetime(2026, 11, 25, 14, 5, 30, tzinfo=timezone.utc),
                expected_request_id=req["request_id"], expected_instrument=req["instrument"],
                tick_size=req["symbol_properties"]["tick_size"],
                expected_entry_types=req["preferences"]["allowed_entry_types"],
            )

    def test_pending_execution_uses_trade_action_pending_never_market_fallback(self):
        execution = read_source("Include/Execution.mqh")
        start = execution.index("bool ValidateAndSendPendingOrder(")
        end = execution.index("int CancelEaPendingOrders(")
        fn = execution[start:end]
        self.assertIn("request.action = TRADE_ACTION_PENDING;", fn)
        self.assertNotIn("TRADE_ACTION_DEAL", fn)
        self.assertIn("request.type_filling = ORDER_FILLING_RETURN;", fn)
        self.assertIn("ExecutionLevels(buy, order_price, stop_distance_points, tick_size, rr_multiple,", fn)
        self.assertIn("PendingTriggerIsValid(buy, is_limit, order_price, tick.bid, tick.ask, minimum_distance, tick_size)", fn)
        self.assertIn("result.retcode == TRADE_RETCODE_PLACED && result.order > 0", fn)
        self.assertIn("(order_modes & SYMBOL_ORDER_LIMIT)", fn)
        self.assertIn("(order_modes & SYMBOL_ORDER_STOP)", fn)
        self.assertIn("IsPriceOnTick(executed_sl, tick_size)", fn)
        self.assertIn("estimated_target_profit - total_cost <= 0", fn)
        self.assertLess(fn.index("OrderCheck(request, check)"), fn.index("OrderSend(request, result)"))

        resolver = execution[execution.index("bool ResolvePendingOrderType("):execution.index("bool ResolvePendingExpiration(")]
        for t in ("ORDER_TYPE_BUY_LIMIT", "ORDER_TYPE_SELL_LIMIT", "ORDER_TYPE_BUY_STOP", "ORDER_TYPE_SELL_STOP"):
            self.assertIn(t, resolver)
        self.assertNotIn("ORDER_TYPE_BUY ", resolver)
        self.assertNotIn("ORDER_TYPE_SELL ", resolver)

        exp = execution[execution.index("bool ResolvePendingExpiration("):execution.index("bool ValidateAndSendPendingOrder(")]
        self.assertIn("SYMBOL_EXPIRATION_SPECIFIED", exp)
        self.assertIn("type_time = ORDER_TIME_SPECIFIED;", exp)
        self.assertIn("expiration = (datetime)(server_now + expiration_minutes * 60);", exp)
        self.assertIn("TimeTradeServer()", exp)
        self.assertLess(exp.index("if((modes & SYMBOL_EXPIRATION_SPECIFIED)"),
                        exp.index("if((modes & SYMBOL_EXPIRATION_DAY)"))
        self.assertLess(exp.index("if((modes & SYMBOL_EXPIRATION_DAY)"),
                        exp.index("if((modes & SYMBOL_EXPIRATION_GTC)"))

        # Stop Limit orders are not part of the scope in any EA source.
        for path in list(EA.rglob("*.mq5")) + list(EA.rglob("*.mqh")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("ORDER_TYPE_BUY_STOP_LIMIT", text)
            self.assertNotIn("ORDER_TYPE_SELL_STOP_LIMIT", text)
            self.assertNotIn("TRADE_ACTION_SLTP", text)

    def test_cancel_only_ea_pending_orders_on_daily_loss_never_closes_positions(self):
        execution = read_source("Include/Execution.mqh")
        start = execution.index("int CancelEaPendingOrders(")
        end = execution.index("string ActivePendingOrderSummary(")
        fn = execution[start:end]
        self.assertIn("request.action = TRADE_ACTION_REMOVE;", fn)
        self.assertIn("request.order = ticket;", fn)
        self.assertIn("OrderGetString(ORDER_SYMBOL) != symbol", fn)
        self.assertIn("OrderGetInteger(ORDER_MAGIC) != magic", fn)
        self.assertIn("if(!IsPendingOrderType(order_type))", fn)
        self.assertIn("result.retcode == TRADE_RETCODE_DONE", fn)
        self.assertNotIn("PositionClose", fn)
        self.assertNotIn("TRADE_ACTION_DEAL", fn)
        self.assertNotIn("request.position", fn)

        source = read_source("AssistedTradingEA.mq5")
        daily_start = source.index("void UpdateDailyRisk()")
        daily_end = source.index("bool ResolveConfiguredSymbol(")
        daily = source[daily_start:daily_end]
        self.assertIn("if(!g_daily_limit_reached)", daily)
        self.assertIn("CancelEaPendingOrders(g_symbol, InpMagicNumber, failed_cancel, cancel_detail)", daily)
        self.assertIn("g_automation_enabled = false;", daily)
        self.assertIn("daily_pending_orders_cancelled", daily)
        self.assertIn("g_execution_blocked = true;", daily)
        # Disabling automation does not cancel pending orders anywhere in the toggle handler.
        off_branch = source[source.index("else if(!g_automation_enabled && was_enabled)"):]
        self.assertNotIn("CancelEaPendingOrders", off_branch.split("UpdatePanel();")[0])
        on_deinit = source[source.index("void OnDeinit("):source.index("void OnTick(")]
        self.assertNotIn("CancelEaPendingOrders", on_deinit)
        self.assertNotIn("OrderSend", on_deinit)

    def test_apply_current_analysis_dispatch_ambiguity_and_pending_state(self):
        source = read_source("AssistedTradingEA.mq5")
        apply_start = source.index("bool ApplyCurrentAnalysis(")
        apply_end = source.index("bool ApplyReviewedPositionExit(")
        apply = source[apply_start:apply_end]
        self.assertIn("IsEntryTypeAllowedInMask(g_allowed_entry_types_mask, g_analysis.entry_type)", apply)
        self.assertIn("ValidateAndSendMarketOrder(", apply)
        self.assertIn("ValidateAndSendPendingOrder(", apply)
        self.assertLess(apply.rindex("UpdateDailyRisk();"), apply.index("ValidateAndSendMarketOrder("))
        self.assertLess(apply.rindex("UpdateDailyRisk();"), apply.index("ValidateAndSendPendingOrder("))

        pending_branch = apply[apply.index("if(is_pending_entry && HasActiveOrderForSymbol(g_symbol)"):]
        self.assertIn("g_execution_pending = false;", pending_branch)
        self.assertIn("ReleaseExecutionLock(lock_name, lock_token);", pending_branch)
        self.assertIn('"manual_pending_order_placed"', pending_branch)
        self.assertIn('"pending_order_placed"', pending_branch)
        # Locals must be saved before ZeroMemory(g_analysis) and logged from locals after it.
        zero_pos = pending_branch.index("ZeroMemory(g_analysis);")
        self.assertLess(pending_branch.index("double placed_sl = g_analysis.execution_sl;"), zero_pos)
        self.assertLess(zero_pos, pending_branch.index("DoubleToString(placed_sl,"))
        placed_block = pending_branch[zero_pos:pending_branch.index("return logged_pending;")]
        self.assertNotIn("g_analysis.execution_sl", placed_block)

        ambig = apply[apply.index("if(!sent)"):apply.index("if(is_pending_entry && HasActiveOrderForSymbol")]
        self.assertIn("if(is_pending_entry)", ambig)
        self.assertIn("g_automation_enabled = false;", ambig)
        self.assertIn("g_execution_blocked = true;", ambig)

        # Pending placement helper is only called from ApplyCurrentAnalysis, never from feedback.
        self.assertEqual(source.count("ValidateAndSendPendingOrder("), 1)

    def test_run_analysis_and_onchart_validate_allowed_types(self):
        source = read_source("AssistedTradingEA.mq5")
        run = source[source.index("void RunAnalysis("):source.index("int OnInit()")]
        self.assertIn("decision.entry_type not in configured allowed_entry_types", run)
        self.assertIn("if(g_analysis.actionable && !IsEntryTypeAllowedInMask(g_allowed_entry_types_mask, g_analysis.entry_type))", run)

        toggle_start = source.index('sparam == "ATEA_ENTRY_MARKET"')
        block = source[toggle_start:toggle_start + 900]
        self.assertIn("g_allowed_entry_types_mask = requested_entry_types_mask;", block)
        self.assertIn("InvalidateAnalysisForChangedSettings();", block)
        self.assertIn('"entry_types_changed"', block)
        self.assertIn("return;", block)
        for forbidden in ("PersistDailyBlock", "RunAnalysis(", "ValidateAndSend", "CancelEaPendingOrders", "g_automation_enabled ="):
            self.assertNotIn(forbidden, block)

        min_block_start = source.index("if(entry_types_min_blocked)")
        min_block = source[min_block_start:min_block_start + 450]
        self.assertIn("entry_types_change_rejected", min_block)
        self.assertIn("return;", min_block)
        self.assertNotIn("InvalidateAnalysisForChangedSettings", min_block)

    def test_ontrade_transaction_checks_pending_fill_protection_and_expiry(self):
        source = read_source("AssistedTradingEA.mq5")
        start = source.index("void OnTradeTransaction(")
        fn = source[start:]
        self.assertIn("HistoryOrderSelect(deal_order_ticket)", fn)
        self.assertIn("MathAbs(psl - expected_sl) <= tolerance", fn)
        self.assertIn("MathAbs(ptp - expected_tp) <= tolerance", fn)
        self.assertIn('"protection_missing"', fn)
        self.assertIn("ORDER_STATE_EXPIRED", fn)
        self.assertIn("ORDER_STATE_CANCELED", fn)
        self.assertIn("ManagedPositionProtectionMissing(g_symbol, InpMagicNumber, protection_detail)", fn)
        # Original market-order confirmation check is still intact.
        self.assertIn("MathAbs(actual_sl - g_analysis.execution_sl)", fn)
        self.assertIn("MathAbs(actual_tp - g_analysis.execution_tp)", fn)

    def test_install_documents_market_limit_stop_and_safety_rules(self):
        install = read_source("INSTALL.md")
        self.assertIn("COLOCAR ORDEM PENDENTE", install)
        self.assertIn("TRADE_ACTION_PENDING", install)
        self.assertIn("TRADE_ACTION_REMOVE", install)
        self.assertIn("InpAllowedEntryTypes", install)
        self.assertIn("allowed_entry_types", install)
        self.assertIn("entry_price", install)
        self.assertIn("market-decision-v12", install)


if __name__ == "__main__":
    unittest.main()
