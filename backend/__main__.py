"""Run the local API or run instrument-specific macroeconomic analysis."""

import argparse
import json
import sys
import uvicorn

from backend.config import log_level, server_host, server_port


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "refresh-macro":
        parser = argparse.ArgumentParser(prog="python -m backend refresh-macro")
        parser.add_argument("--instrument", choices=("WIN", "WDO"), required=True)
        parsed = parser.parse_args(args[1:])
        from backend.macro_refresh import run_refresh_macro
        return run_refresh_macro(parsed.instrument)
    if args and args[0] == "macro-check":
        parser = argparse.ArgumentParser(prog="python -m backend macro-check")
        parser.add_argument("--instrument", choices=("WIN", "WDO"), default="WDO")
        parsed = parser.parse_args(args[1:])
        from backend.preflight import run_check_macro_research
        return run_check_macro_research(parsed.instrument)
    if args and args[0] == "generate-test-request":
        from scripts.hopscotch_snapshot import (
            MIN_WINDOW_MINUTES,
            WINDOW_MINUTES_HELP,
            add_position_feedback_arguments,
            make_snapshot,
            position_feedback_cli_overrides,
        )

        parser = argparse.ArgumentParser(prog="python -m backend generate-test-request")
        parser.add_argument("--instrument", choices=("WIN", "WDO"), required=True)
        parser.add_argument("--broker-symbol", required=True)
        parser.add_argument("--bid", required=True, type=float)
        parser.add_argument("--ask", required=True, type=float)
        parser.add_argument("--window-minutes", type=int, default=MIN_WINDOW_MINUTES, help=WINDOW_MINUTES_HELP)
        parser.add_argument("--entry-strictness", type=int, help="0 to 100; omit to use the backend default")
        parser.add_argument("--entry-types",
                            help="comma-separated allowed entry types: MARKET, LIMIT, STOP (e.g. MARKET,LIMIT); default MARKET")
        add_position_feedback_arguments(parser)
        parsed = parser.parse_args(args[1:])
        if parsed.bid <= 0 or parsed.ask < parsed.bid:
            parser.error("require 0 < bid <= ask")
        try:
            payload = make_snapshot(parsed.instrument, parsed.broker_symbol, parsed.bid,
                                    parsed.ask, parsed.window_minutes, entry_strictness=parsed.entry_strictness,
                                    allowed_entry_types=parsed.entry_types,
                                    position_feedback=position_feedback_cli_overrides(parsed),
                                    position_opened_minutes_ago=parsed.position_opened_minutes_ago)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args:
        raise SystemExit(f"Unknown command: {args[0]}")
    uvicorn.run("backend.main:app", host=server_host(), port=server_port(), log_level=log_level())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
