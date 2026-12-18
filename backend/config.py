"""Environment-backed settings for the local backend process."""

from __future__ import annotations

import os

from backend.sources import MACRO_X_TIERS


SERVICE_VERSION = "0.1.0"
CONTRACT_VERSION = "1.5"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000
# Any OpenAI-compatible provider can be selected with OPENAI_API_BASE_URL;
# OpenRouter is only the out-of-the-box default.
DEFAULT_OPENAI_API_BASE_URL = "https://openrouter.ai/api/v1"
# OpenCode Go requires a session-affinity header on every inference request
# (HTTP 400 MissingSessionID otherwise); other providers ignore it. The value
# is the configured prefix followed by a random alphanumeric token.
DEFAULT_OPENAI_API_SESSION_HEADER = "x-opencode-session"
DEFAULT_OPENAI_API_SESSION_ID_PREFIX = "ses_"
# Local SearXNG instance used as the web search source of the macro report.
DEFAULT_SEARXNG_URL = "http://localhost:8080"
# Browser user agent: several Brazilian outlets answer with readable text only
# when the request does not announce the backend.
DEFAULT_RESEARCH_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
# Monitored X accounts and their trust tier, used when MACRO_X_ACCOUNTS is unset.
DEFAULT_MACRO_X_ACCOUNTS = (
    "BancoCentralBR:official",
    "MinFazenda:official",
    "federalreserve:official",
    "WhiteHouse:official",
    "POTUS:official",
    "DeItaone:wire",
    "FinancialJuice:wire",
    "FirstSquawk:wire",
    "zerohedge:rumor",
)
# Public economic calendar feed: it carries the expectation and the previous
# reading of each event, but no Brazilian events and no actual result.
DEFAULT_MACRO_CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DEFAULT_MACRO_CALENDAR_CURRENCIES = "USD,EUR,GBP,JPY,CNY"
# Market context instruments that corroborate the macro reading.
DEFAULT_MACRO_CORRELATION_SYMBOLS = "DX-Y.NYB,^TNX,BZ=F"
DEFAULT_MACRO_CORRELATION_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
DEFAULT_MACRO_CORRELATION_NAMES = {
    "DX-Y.NYB": "dxy",
    "^TNX": "us10y",
    "BZ=F": "brent",
}
# Go reasoning models consume most of the completion budget when reasoning is
# unbounded; a low default keeps enough room for the actual answer.
DEFAULT_OPENAI_API_REASONING_EFFORT_GO = "low"

_AGENT_SETTINGS = {
    "decision": "AGENT_DECISION_ENABLED",
    "news_analysis": "AGENT_NEWS_ANALYSIS_ENABLED",
    "technical_interpretation": "AGENT_TECHNICAL_INTERPRETATION_ENABLED",
}
_LEGACY_AGENT_SWITCHES = {
    "decision": (),
    "news_analysis": (),
    "technical_interpretation": (
        "TECHNICAL_INTERPRETATION",
    ),
}
_BOOLEAN_VALUES = {
    "true": True, "1": True, "yes": True, "on": True,
    "false": False, "0": False, "no": False, "off": False,
}


def agent_enabled(agent: str) -> bool:
    """Return whether an agent is enabled, accepting legacy boolean aliases."""
    try:
        setting_name = _AGENT_SETTINGS[agent]
    except KeyError as exc:
        raise ValueError(f"Unknown analysis agent: {agent}") from exc

    configured = os.getenv(setting_name)
    if configured is not None:
        value = _BOOLEAN_VALUES.get(configured.strip().lower())
        if value is None:
            raise ValueError(f"{setting_name} must be a boolean value")
        return value

    # Older deployments used names that overlap with model IDs. Honor them only
    # when their value is an unambiguous boolean; normal model IDs remain intact.
    for legacy_name in _LEGACY_AGENT_SWITCHES[agent]:
        legacy_value = os.getenv(legacy_name, "").strip().lower()
        if legacy_value in _BOOLEAN_VALUES:
            return _BOOLEAN_VALUES[legacy_value]
    return True


def online_agent_enabled(agent: str) -> bool:
    """Return the effective agent setting for the HTTP analysis flow."""
    if agent == "news_analysis":
        return False
    return agent_enabled(agent)


def server_host() -> str:
    return os.getenv("BACKEND_HOST", DEFAULT_HOST)


def server_port() -> int:
    try:
        port = int(os.getenv("BACKEND_PORT", str(DEFAULT_PORT)))
    except ValueError as exc:
        raise ValueError("BACKEND_PORT must be an integer") from exc
    if not 1 <= port <= 65535:
        raise ValueError("BACKEND_PORT must be between 1 and 65535")
    return port


def log_level() -> str:
    return os.getenv("BACKEND_LOG_LEVEL", "info").lower()


def analysis_retention_days() -> int:
    try:
        days = int(os.getenv("ANALYSIS_RETENTION_DAYS", "30"))
    except ValueError as exc:
        raise ValueError("ANALYSIS_RETENTION_DAYS must be an integer") from exc
    if not 1 <= days <= 3650:
        raise ValueError("ANALYSIS_RETENTION_DAYS must be between 1 and 3650")
    return days


def macro_validity_minutes() -> int:
    try:
        minutes = int(os.getenv("MACRO_VALIDITY_MINUTES", "90"))
    except ValueError as exc:
        raise ValueError("MACRO_VALIDITY_MINUTES must be an integer") from exc
    if not 1 <= minutes <= 1440:
        raise ValueError("MACRO_VALIDITY_MINUTES must be between 1 and 1440")
    return minutes


def macro_context_enabled() -> bool:
    """Return whether the persisted macroeconomic context is enabled.

    The legacy ``AGENT_NEWS_ANALYSIS_ENABLED`` switch now controls the
    persisted macroeconomic context: the manual refresh command and the
    online route that reuses the stored report in the decision context.
    The switch is opt-in: when the variable is absent the feature stays
    off, and the live news agent never runs inside the HTTP request.
    """
    setting_name = "AGENT_NEWS_ANALYSIS_ENABLED"
    configured = os.getenv(setting_name)
    if configured is None:
        return False
    value = _BOOLEAN_VALUES.get(configured.strip().lower())
    if value is None:
        raise ValueError(f"{setting_name} must be a boolean value")
    return value


def searxng_url() -> str:
    """Return the base URL of the local SearXNG instance used for web search."""
    base_url = os.getenv("SEARXNG_URL", DEFAULT_SEARXNG_URL).strip()
    if not base_url:
        raise ValueError("SEARXNG_URL must not be empty")
    if not base_url.lower().startswith(("http://", "https://")):
        raise ValueError("SEARXNG_URL must start with http:// or https://")
    return base_url.rstrip("/")


def _bounded_int(setting: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(setting, str(default)))
    except ValueError as exc:
        raise ValueError(f"{setting} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{setting} must be between {minimum} and {maximum}")
    return value


def macro_research_max_searches() -> int:
    """Return how many web searches one macro research run may execute."""
    return _bounded_int("MACRO_RESEARCH_MAX_SEARCHES", 8, 1, 100)


def macro_research_max_fetches() -> int:
    """Return how many pages one macro research run may open."""
    return _bounded_int("MACRO_RESEARCH_MAX_FETCHES", 6, 1, 100)


def macro_research_max_turns() -> int:
    """Return how many model turns one macro research run may consume."""
    return _bounded_int("MACRO_RESEARCH_MAX_TURNS", 12, 1, 60)


def macro_research_max_x_calls() -> int:
    """Return how many monitored accounts one macro research run may read."""
    return _bounded_int("MACRO_RESEARCH_MAX_X_CALLS", 4, 0, 40)


def macro_research_search_timeout_seconds() -> float:
    """Return the timeout of a single web search."""
    try:
        value = float(os.getenv("MACRO_RESEARCH_SEARCH_TIMEOUT_SECONDS", "20"))
    except ValueError as exc:
        raise ValueError("MACRO_RESEARCH_SEARCH_TIMEOUT_SECONDS must be a number") from exc
    if not 1 <= value <= 120:
        raise ValueError("MACRO_RESEARCH_SEARCH_TIMEOUT_SECONDS must be between 1 and 120")
    return value


def macro_research_fetch_timeout_seconds() -> float:
    """Return the timeout of a single page download."""
    try:
        value = float(os.getenv("MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS", "20"))
    except ValueError as exc:
        raise ValueError("MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS must be a number") from exc
    if not 1 <= value <= 120:
        raise ValueError("MACRO_RESEARCH_FETCH_TIMEOUT_SECONDS must be between 1 and 120")
    return value


def macro_research_fetch_max_bytes() -> int:
    """Return the maximum size of a downloaded page."""
    return _bounded_int("MACRO_RESEARCH_FETCH_MAX_BYTES", 2_000_000, 10_000, 20_000_000)


def macro_research_search_limit() -> int:
    """Return how many results one web search keeps for the model.

    The raw engine order mixes citable articles with quote pages, so the
    search keeps a wider window and ranks it before handing it over.
    """
    return _bounded_int("MACRO_RESEARCH_SEARCH_LIMIT", 25, 1, 100)


def macro_research_min_page_chars() -> int:
    """Return the readable-text size below which a page counts as unreadable.

    Pages rendered by JavaScript answer with an empty shell; treating them as
    readable would make the model believe it confirmed a fact.
    """
    return _bounded_int("MACRO_RESEARCH_MIN_PAGE_CHARS", 400, 0, 100_000)


def macro_research_user_agent() -> str:
    """Return the user agent used to open pages."""
    value = os.getenv("MACRO_RESEARCH_USER_AGENT", DEFAULT_RESEARCH_USER_AGENT).strip()
    return value or DEFAULT_RESEARCH_USER_AGENT


def macro_research_time_range() -> str:
    """Return the recency filter of the web search.

    A one-day window empties the result set on quiet days, so the default
    covers a week and the prompt applies the freshness filter.
    """
    value = os.getenv("MACRO_RESEARCH_TIME_RANGE", "week").strip().lower()
    if value in ("none", "off"):
        return ""
    if value not in ("day", "week", "month", "year"):
        raise ValueError("MACRO_RESEARCH_TIME_RANGE must be day, week, month, year or none")
    return value


def macro_x_accounts() -> list[tuple[str, str]]:
    """Return the monitored X accounts with their trust tier."""
    raw = os.getenv("MACRO_X_ACCOUNTS")
    entries = raw.split(",") if raw is not None else list(DEFAULT_MACRO_X_ACCOUNTS)
    accounts: list[tuple[str, str]] = []
    for entry in entries:
        entry = entry.strip()
        if not entry:
            continue
        handle, _, tier = entry.partition(":")
        handle = handle.strip().lstrip("@")
        tier = (tier.strip() or "wire").lower()
        if not handle:
            continue
        if tier not in MACRO_X_TIERS:
            raise ValueError(
                f"MACRO_X_ACCOUNTS tier must be one of {', '.join(MACRO_X_TIERS)}"
            )
        accounts.append((handle, tier))
    return accounts


def macro_x_max_tweets() -> int:
    """Return how many posts one X account contributes."""
    return _bounded_int("MACRO_X_MAX_TWEETS", 5, 1, 40)


def macro_x_timeout_seconds() -> float:
    """Return the timeout of one X page read."""
    try:
        value = float(os.getenv("MACRO_X_TIMEOUT_SECONDS", "45"))
    except ValueError as exc:
        raise ValueError("MACRO_X_TIMEOUT_SECONDS must be a number") from exc
    if not 5 <= value <= 180:
        raise ValueError("MACRO_X_TIMEOUT_SECONDS must be between 5 and 180")
    return value


def jina_api_key() -> str:
    """Return the optional API key of the readable-text proxy."""
    return os.getenv("JINA_API_KEY", "").strip()


def macro_calendar_url() -> str:
    """Return the URL of the public economic calendar feed."""
    value = os.getenv("MACRO_CALENDAR_URL", DEFAULT_MACRO_CALENDAR_URL).strip()
    if not value:
        raise ValueError("MACRO_CALENDAR_URL must not be empty")
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("MACRO_CALENDAR_URL must start with http:// or https://")
    return value


def macro_calendar_currencies() -> tuple[str, ...]:
    """Return the currencies kept in the economic calendar."""
    raw = os.getenv("MACRO_CALENDAR_CURRENCIES", DEFAULT_MACRO_CALENDAR_CURRENCIES)
    return tuple(item.strip().upper() for item in raw.split(",") if item.strip())


def macro_correlation_symbols() -> tuple[str, ...]:
    """Return the market instruments read as macro context."""
    raw = os.getenv("MACRO_CORRELATION_SYMBOLS", DEFAULT_MACRO_CORRELATION_SYMBOLS)
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def macro_correlation_url() -> str:
    """Return the URL template of the market reading endpoint.

    The template carries the ``{symbol}`` placeholder. The default is a
    public endpoint without a key; it answers with HTTP 429 when the calls
    arrive too close to each other, and the run continues without the
    readings.
    """
    value = os.getenv("MACRO_CORRELATION_URL", DEFAULT_MACRO_CORRELATION_URL).strip()
    if not value:
        raise ValueError("MACRO_CORRELATION_URL must not be empty")
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("MACRO_CORRELATION_URL must start with http:// or https://")
    if "{symbol}" not in value:
        raise ValueError("MACRO_CORRELATION_URL must carry the {symbol} placeholder")
    return value


def market_snapshot_max_age_seconds() -> int:
    try:
        seconds = int(os.getenv("MARKET_SNAPSHOT_MAX_AGE_SECONDS", "30"))
    except ValueError as exc:
        raise ValueError("MARKET_SNAPSHOT_MAX_AGE_SECONDS must be an integer") from exc
    if not 1 <= seconds <= 300:
        raise ValueError("MARKET_SNAPSHOT_MAX_AGE_SECONDS must be between 1 and 300")
    return seconds


def decision_entry_strictness() -> int:
    setting = "AGENT_DECISION_ENTRY_STRICTNESS"
    message = f"{setting} must be an integer from 0 through 100"
    try:
        value = int(os.getenv(setting, "50"))
    except ValueError as exc:
        raise ValueError(message) from exc
    if not 0 <= value <= 100:
        raise ValueError(message)
    return value


def openai_api_base_url() -> str:
    """Return the base URL of an OpenAI-compatible chat-completions endpoint.

    Any provider implementing `POST {base}/chat/completions` can be used.
    """
    base_url = os.getenv("OPENAI_API_BASE_URL", DEFAULT_OPENAI_API_BASE_URL).strip()
    if not base_url:
        raise ValueError("OPENAI_API_BASE_URL must not be empty")
    if not base_url.lower().startswith(("http://", "https://")):
        raise ValueError("OPENAI_API_BASE_URL must start with http:// or https://")
    return base_url.rstrip("/")


def openai_api_model(agent: str = "decision") -> str:
    """Return the configured model for an analysis agent.

    OPENAI_MODEL remains a compatibility fallback for installs that configure a
    single model for every agent.
    """
    setting_by_agent = {
        "news_analysis": "OPENAI_MODEL_NEWS_ANALYSIS",
        "technical_interpretation": "OPENAI_MODEL_TECHNICAL_INTERPRETATION",
        "decision": "OPENAI_MODEL_DECISION",
    }
    try:
        setting_name = setting_by_agent[agent]
    except KeyError as exc:
        raise ValueError(f"Unknown model agent: {agent}") from exc
    configured = os.getenv(setting_name, "").strip()
    if configured.lower() in _BOOLEAN_VALUES:
        configured = ""
    if agent == "news_analysis" and not configured:
        configured = os.getenv("OPENAI_MODEL_TECHNICAL_INTERPRETATION", "").strip()
        if configured.lower() in _BOOLEAN_VALUES:
            configured = ""
    if configured:
        return configured
    return configured or os.getenv("OPENAI_MODEL", "").strip()


def openai_api_timeout_seconds() -> float:
    try:
        timeout = float(os.getenv("OPENAI_API_TIMEOUT_SECONDS", "60"))
    except ValueError as exc:
        raise ValueError("OPENAI_API_TIMEOUT_SECONDS must be a number") from exc
    if not 0.5 <= timeout <= 120:
        raise ValueError("OPENAI_API_TIMEOUT_SECONDS must be between 0.5 and 120")
    return timeout


def openai_api_session_header(go_dialect: bool) -> str:
    """Return the session-affinity header name, or '' when it is disabled.

    Unset defaults to the OpenCode header on the Go dialect and to nothing on
    other providers; an explicit value (including empty) wins everywhere.
    """
    raw = os.getenv("OPENAI_API_SESSION_HEADER")
    if raw is None:
        return DEFAULT_OPENAI_API_SESSION_HEADER if go_dialect else ""
    return raw.strip()


def openai_api_session_id_prefix() -> str:
    """Return the prefix of the session id sent in the session header."""
    raw = os.getenv("OPENAI_API_SESSION_ID_PREFIX")
    if raw is None:
        return DEFAULT_OPENAI_API_SESSION_ID_PREFIX
    return raw.strip()


def openai_api_reasoning_effort(go_dialect: bool) -> str:
    """Return the reasoning_effort value to send, or '' to omit the parameter."""
    raw = os.getenv("OPENAI_API_REASONING_EFFORT")
    if raw is None:
        return DEFAULT_OPENAI_API_REASONING_EFFORT_GO if go_dialect else ""
    return raw.strip()


def openai_api_max_tokens() -> int | None:
    """Return the completion token cap, or None when the provider default applies."""
    raw = os.getenv("OPENAI_API_MAX_TOKENS")
    if raw is None or not raw.strip():
        return None
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError("OPENAI_API_MAX_TOKENS must be an integer") from exc
    if value <= 0:
        raise ValueError("OPENAI_API_MAX_TOKENS must be greater than zero")
    return value
