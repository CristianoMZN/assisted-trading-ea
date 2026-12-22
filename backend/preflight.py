"""Check that the macro research can run before spending a full execution."""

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
    """Return whether the macro research is usable and the detail of each check."""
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
    client = OpenAIApiClient(_provider_key)
    try:
        probe = await client.probe_research_tools()
        checks.append({
            "check": "model_tools",
            "ok": bool(probe.get("supported")),
            "detail": probe.get("detail", ""),
        })
    except OpenAIApiError as exc:
        checks.append({"check": "model_tools", "ok": False, "detail": exc.message})
    # The consolidation turn turns the collected pages into the report; it may
    # run on a dedicated model. Report which model consolidates so the
    # operator notices a misconfigured OPENAI_MODEL_MACRO_ANALYST before
    # spending a full research run.
    analyst = client.macro_analyst_model
    checks.append({
        "check": "analyst_model",
        "ok": True,
        "detail": (
            f"Consolidação usa {analyst} (dedicado via OPENAI_MODEL_MACRO_ANALYST)."
            if analyst != client.news_model
            else "Consolidação usa o próprio modelo de pesquisa (OPENAI_MODEL_MACRO_ANALYST não configurado)."
        ),
    })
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
        "macro research=not_ready hint=start the local SearXNG instance and configure a model "
        "that emits tool calls (OPENAI_MODEL_NEWS_ANALYSIS)"
    )
    return 1
