"""Check that the macro analysis can run before spending a full execution."""

from __future__ import annotations

import asyncio

from backend.database import get_session_factory
from backend.openai_api import OpenAIApiClient, OpenAIApiError
from backend.research import SearchError, SearXNGSearchSource
from backend.secrets import ProviderCredentialStore


def _provider_key() -> str | None:
    with get_session_factory()() as session:
        return ProviderCredentialStore(session).get()


async def check_macro_research(instrument: str = "WDO") -> tuple[bool, list[dict]]:
    """Return whether macro collection and model synthesis are usable."""
    checks: list[dict] = []
    source = SearXNGSearchSource()
    try:
        results = await source.search("dólar juros Fed")
        checks.append({
            "check": "search_source",
            "ok": True,
            "detail": f"{source.base_url} respondeu {len(results)} resultado(s).",
        })
    except SearchError as exc:
        checks.append({"check": "search_source", "ok": False, "detail": str(exc)})

    # The macro LLM never calls tools: it synthesizes the report in one call
    # from backend-collected data. Probe the structured JSON output for real
    # so an incompatible model is caught before a full collection runs.
    try:
        client = OpenAIApiClient(_provider_key)
        probe = await client.probe_macro_model()
        checks.append({
            "check": "macro_model",
            "ok": bool(probe.get("supported")),
            "detail": probe.get("detail", ""),
        })
    except OpenAIApiError as exc:
        checks.append({"check": "macro_model", "ok": False, "detail": exc.message})
    except ValueError as exc:
        checks.append({"check": "macro_model", "ok": False, "detail": str(exc)})
    return all(item["ok"] for item in checks), checks


def run_check_macro_research(instrument: str = "WDO") -> int:
    ok, checks = asyncio.run(check_macro_research(instrument))
    for item in checks:
        state = "ok" if item["ok"] else "failed"
        print(f"{item['check']}={state} detail={item['detail']}")
    if ok:
        print("macro research=ready")
        return 0
    print(
        "macro research=not_ready hint=start the local SearXNG instance and configure "
        "OPENAI_MODEL_MACRO_ANALYSIS with a model that returns strict report JSON"
    )
    return 1
