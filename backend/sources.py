"""Allowed source lists shared by the research layer and the report validator.

The lists live outside the provider client so the web research, the X reader
and the macro report validation share one definition without importing each
other.
"""

from __future__ import annotations


# Official primary sources and established wire press. Every domain here was
# verified to answer with readable text when requested with a browser agent.
MACRO_NEWS_DOMAINS = [
    "bcb.gov.br", "ibge.gov.br", "gov.br", "tesourotransparente.gov.br", "b3.com.br",
    "federalreserve.gov", "fred.stlouisfed.org", "bls.gov", "bea.gov", "home.treasury.gov",
    "census.gov", "cftc.gov", "ecb.europa.eu", "boj.or.jp", "imf.org", "bis.org",
    "oecd.org", "worldbank.org", "opec.org",
    "reuters.com", "bloomberg.com", "ft.com", "wsj.com", "valor.globo.com",
    "estadao.com.br", "apnews.com",
]

# Established financial press. The Brazilian outlets below only answer to a
# browser user agent; with the default agent they refuse the request.
MACRO_PRESS_DOMAINS = [
    "nytimes.com", "cnbc.com", "marketwatch.com", "economist.com", "theguardian.com",
    "globo.com", "pipelinevalor.globo.com", "expansion.com", "infomoney.com.br",
    "ebc.com.br", "jornada.globo.com", "oglobo.globo.com", "metropoles.com", "g1.globo.com",
    "suno.com.br", "moneytimes.com.br", "cnnbrasil.com.br", "economia.uol.com.br",
    "folha.uol.com.br", "exame.com", "nordinvestimentos.com.br",
]

# Social networks are read through the X reader only. The plain page fetcher
# cannot open them: the public profile page renders no timeline without
# JavaScript, so a fetched social page carries no post.
MACRO_SOCIAL_DOMAINS = ("x.com", "twitter.com")

# Domains that may be opened with web_fetch and cited as report sources.
MACRO_CITABLE_DOMAINS = tuple(MACRO_NEWS_DOMAINS) + tuple(MACRO_PRESS_DOMAINS)

# Official primary sources: a fact found here is an official confirmation.
MACRO_PRIMARY_DOMAINS = {
    "bcb.gov.br", "ibge.gov.br", "gov.br", "tesourotransparente.gov.br", "b3.com.br",
    "federalreserve.gov", "fred.stlouisfed.org", "bls.gov", "bea.gov", "home.treasury.gov",
    "census.gov", "cftc.gov", "ecb.europa.eu", "boj.or.jp", "imf.org", "bis.org",
    "oecd.org", "worldbank.org", "opec.org",
}

# Trust tiers of the monitored X accounts.
# - official: the account republishes primary documents; its posts are a lead
#   and the cited source must be the official page opened with web_fetch.
# - wire: the account is the original report of the fact; its post may be cited.
# - rumor: opinionated commentary; it may never carry a directional view.
MACRO_X_TIERS = ("official", "wire", "rumor")

# The confirmation level each tier allows on a cited post.
MACRO_X_CONFIRMATION_BY_TIER = {
    "official": (),
    "wire": ("single_report",),
    "rumor": ("unverified_rumor",),
}
