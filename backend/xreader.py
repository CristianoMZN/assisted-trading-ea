"""Read the latest posts of the monitored X accounts over plain HTTP.

The public X profile page is rendered by JavaScript: a plain request returns
only the profile shell, with no post. The readable-text proxy renders the page
and answers with markdown, and the proxy output is not deterministic — one
render carries the permalinks and the relative age, another carries the post
text alone. The reader therefore asks for both renders and keeps the richer
one.

The post identifier is a Snowflake id: the exact publication time is decoded
from it, so the report never depends on the relative age written on the page.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import httpx

from backend.config import (
    jina_api_key,
    macro_x_max_tweets,
    macro_x_timeout_seconds,
)


logger = logging.getLogger(__name__)


# The readable-text proxy: it renders the page and answers with markdown.
PROXY_URL = "https://r.jina.ai/https://x.com/{handle}"
# Public resolver of a single post; it answers with the canonical JSON.
RESOLVER_URL = "https://api.fxtwitter.com{path}"
# Twitter snowflake epoch, in milliseconds.
SNOWFLAKE_EPOCH_MS = 1288834974657

_IMAGE_PATTERN = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_EMPTY_LINK_PATTERN = re.compile(r"\[\]\([^)]*\)")
_LINK_PATTERN = re.compile(r"\[([^\]]*)\]\([^)]*\)")
# The relative age is written as the label of the permalink: "[58m](url)".
_AGE_PATTERN = re.compile(r"\[(\d+[smhd])\]\([^)]*\)")
# A profile link points at the account itself, without a path.
_PROFILE_MENTION_PATTERN = re.compile(r"\[@?([^\]]*)\]\(https://x\.com/([A-Za-z0-9_]+)\)")
_STATUS_PATTERN = re.compile(r"status/(\d+)")
_POSTS_HEADING_PATTERN = re.compile(r"^##\s+.*posts\s*$", re.MULTILINE)
_TRAILING_COUNTERS_PATTERN = re.compile(r"(?:\s+\d[\d.,]*[KMB]?){2,}\s*$")
_BLOCK_PATTERN = re.compile(r"^\*\s{2,}", re.MULTILINE)
# Media labels are decoration, not part of the message.
_MEDIA_LABEL_PATTERN = re.compile(
    r"\[(?:View media|Video \d+|Image \d+|Photo|Show more|GIF)\]", re.IGNORECASE
)


class XReadError(RuntimeError):
    """Raised when the posts of an account cannot be read."""


@dataclass(frozen=True)
class XPost:
    """One post read from a monitored account."""

    handle: str
    tier: str
    text: str
    url: str | None
    published_at: str | None
    status_id: str | None
    truncated: bool = False

    def as_tool_payload(self) -> dict:
        return {
            "account": self.handle,
            "tier": self.tier,
            "text": self.text,
            "url": self.url,
            "published_at": self.published_at,
            "has_permalink": self.url is not None,
            "truncated": self.truncated,
        }


def snowflake_timestamp(status_id: str) -> datetime | None:
    """Return the exact publication time encoded in a post identifier."""
    try:
        identifier = int(status_id)
    except (TypeError, ValueError):
        return None
    if identifier <= 0:
        return None
    milliseconds = (identifier >> 22) + SNOWFLAKE_EPOCH_MS
    try:
        return datetime.fromtimestamp(milliseconds / 1000, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _strip_markup(text: str) -> str:
    """Remove the markdown decorations of a post body."""
    without_images = _IMAGE_PATTERN.sub(" ", text)
    without_empty = _EMPTY_LINK_PATTERN.sub(" ", without_images)
    without_labels = _MEDIA_LABEL_PATTERN.sub(" ", without_empty)
    without_links = _LINK_PATTERN.sub(r"\1", without_labels)
    collapsed = re.sub(r"[ \t]+", " ", without_links)
    collapsed = re.sub(r"\s*\n\s*", " ", collapsed)
    return collapsed.strip()


def _post_text(block: str) -> str:
    """Return the readable body of one rendered post block.

    Two renderings exist. The richer one prefixes the body with the
    permalink, the author link, the handle mention and the relative age, and
    appends the engagement counters. The other one carries the body alone,
    after an optional "Pinned" marker.
    """
    body = _IMAGE_PATTERN.sub(" ", block)
    body = _EMPTY_LINK_PATTERN.sub(" ", body)
    age = _AGE_PATTERN.search(body)
    decorated = age is not None
    if age:
        body = body[age.end():]
    else:
        profiles = list(_PROFILE_MENTION_PATTERN.finditer(body))
        if profiles:
            body = body[profiles[-1].end():]
        else:
            status = _STATUS_PATTERN.search(body)
            if status:
                body = body[status.end():]
    body = _strip_markup(body)
    body = re.sub(r"^[*\s]+", "", body)
    body = re.sub(r"^Pinned\s*", "", body)
    body = body.replace("Show more", " ").strip()
    if decorated:
        body = _TRAILING_COUNTERS_PATTERN.sub("", body).strip()
    return body


def parse_posts(markdown: str, handle: str, tier: str) -> list[XPost]:
    """Return the posts carried by one rendered profile page."""
    if not markdown:
        return []
    heading = _POSTS_HEADING_PATTERN.search(markdown)
    section = markdown[heading.end():] if heading else markdown
    starts = [match.start() for match in _BLOCK_PATTERN.finditer(section)]
    posts: list[XPost] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(section)
        block = section[start:end]
        status = _STATUS_PATTERN.search(block)
        text = _post_text(block)
        # A block without a body is kept: dropping it would shift the
        # alignment with the articles of the rendered page.
        status_id = status.group(1) if status else None
        published_at = None
        url = None
        if status_id:
            moment = snowflake_timestamp(status_id)
            if moment:
                published_at = _stamp(moment)
            url = f"https://x.com/{handle}/status/{status_id}"
        posts.append(XPost(
            handle=handle,
            tier=tier,
            text=text[:600],
            url=url,
            published_at=published_at,
            status_id=status_id,
            truncated="Show more" in block,
        ))
    return posts


_ARTICLE_PATTERN = re.compile(r"<article[^>]*>(.*?)</article>", re.DOTALL)
_TEXT_CONTAINER_PATTERN = re.compile(r'dir="auto"[^>]*>(.*?)</div>', re.DOTALL)
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")


def parse_article_ids(html: str) -> list[str]:
    """Return the post identifiers of a rendered profile page, in order.

    The rendered page keeps one article per post, and each article carries
    exactly one permalink. The order of the articles is the order of the
    timeline, so the identifiers align with the posts parsed from markdown.
    """
    if not html:
        return []
    identifiers: list[str] = []
    for article in _ARTICLE_PATTERN.findall(html):
        found = _STATUS_PATTERN.search(article)
        if found:
            identifiers.append(found.group(1))
    return identifiers


def parse_article_texts(html: str) -> list[str]:
    """Return the bodies of the posts of a rendered profile page, in order."""
    if not html:
        return []
    bodies: list[str] = []
    for article in _ARTICLE_PATTERN.findall(html):
        candidates = []
        for block in _TEXT_CONTAINER_PATTERN.findall(article):
            text = _strip_markup(_HTML_TAG_PATTERN.sub(" ", block))
            if text:
                candidates.append(text)
        if not candidates:
            bodies.append("")
            continue
        # The author name shares the container with the body; the body is the
        # longest of the blocks.
        bodies.append(max(candidates, key=len))
    return bodies


def dedupe_repeated_prefix(text: str) -> str:
    """Collapse a body that repeats its own headline, as X renders it."""
    stripped = text.strip()
    if len(stripped) < 20:
        return stripped
    for size in range(len(stripped) // 2, 4, -1):
        head = stripped[:size].strip()
        if not head:
            continue
        remainder = stripped[size:].lstrip()
        if remainder.startswith(head):
            return remainder
    return stripped


class RateLimiter:
    """Pace the requests sent to the readable-text proxy.

    The proxy answers with HTTP 429 when the calls arrive too close to each
    other. The limiter spaces them; a key raises the allowance.
    """

    def __init__(self, min_interval_seconds: float = 4.0):
        self.min_interval_seconds = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = asyncio.get_running_loop().time()
            elapsed = now - self._last_request
            if elapsed < self.min_interval_seconds:
                await asyncio.sleep(self.min_interval_seconds - elapsed)
            self._last_request = asyncio.get_running_loop().time()


# Shared by every reader of the process: the allowance belongs to the proxy,
# not to a single account.
SHARED_LIMITER = RateLimiter()


class XReader:
    """Read the latest posts of the monitored X accounts."""

    def __init__(
        self,
        *,
        timeout_seconds: float | None = None,
        max_posts: int | None = None,
        attempts: int = 2,
        retry_delay_seconds: float = 5.0,
        limiter: RateLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        renderer: Callable[[str, str], str] | None = None,
    ):
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else macro_x_timeout_seconds()
        self.max_posts = max_posts if max_posts is not None else macro_x_max_tweets()
        self.attempts = max(1, attempts)
        self.retry_delay_seconds = retry_delay_seconds
        self.limiter = limiter if limiter is not None else SHARED_LIMITER
        self.transport = transport
        self._renderer = renderer

    def _headers(self, *, mode: str) -> dict[str, str]:
        headers = {"Accept": "text/plain"}
        api_key = jina_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if mode == "html":
            headers["X-Return-Format"] = "html"
            headers["X-No-Cache"] = "true"
        return headers

    async def _render_once(self, handle: str, *, mode: str) -> str:
        if self._renderer is not None:
            return self._renderer(handle, mode)
        url = PROXY_URL.format(handle=handle)
        await self.limiter.wait()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(url, headers=self._headers(mode=mode))
        except httpx.TimeoutException as exc:
            raise XReadError("A leitura da conta excedeu o tempo limite.") from exc
        except httpx.HTTPError as exc:
            raise XReadError("A leitura da conta não pôde ser executada.") from exc
        if response.status_code == 429:
            raise XReadError("A leitura da conta excedeu o limite de requisições do proxy.")
        if response.status_code >= 400:
            raise XReadError(f"A leitura da conta respondeu HTTP {response.status_code}.")
        return response.text

    async def _render(self, handle: str, *, mode: str = "markdown") -> str:
        """Render one profile page, waiting out the proxy rate limit."""
        last_error: XReadError | None = None
        for attempt in range(self.attempts):
            try:
                return await self._render_once(handle, mode=mode)
            except XReadError as exc:
                last_error = exc
                logger.warning(
                    "X render failed account=%s mode=%s attempt=%s detail=%s",
                    handle, mode, attempt + 1, exc,
                )
                if attempt + 1 < self.attempts:
                    await asyncio.sleep(self.retry_delay_seconds * (attempt + 1))
        raise last_error or XReadError("A conta não pôde ser lida.")

    async def _resolve(self, handle: str, status_id: str) -> dict | None:
        """Return the canonical JSON of one post, when the resolver answers."""
        url = RESOLVER_URL.format(path=f"/{handle}/status/{status_id}")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(url, headers={"Accept": "application/json"})
        except httpx.HTTPError:
            return None
        if response.status_code >= 400:
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        if not isinstance(payload, dict) or payload.get("code") != 200:
            return None
        tweet = payload.get("tweet")
        return tweet if isinstance(tweet, dict) else None

    async def read(self, handle: str, tier: str) -> list[XPost]:
        """Return the latest posts of one account.

        Two renderings are combined. The markdown rendering carries the
        readable body of each post but sometimes drops the permalink; the
        rendered page always keeps one article per post, and each article
        carries exactly one permalink. The identifiers of the articles are
        aligned with the posts parsed from markdown, so a post without a
        permalink still gets its exact publication time. A post that stays
        without an identifier has no verifiable date and can only be used as
        a lead.
        """
        markdown = ""
        try:
            markdown = await self._render(handle, mode="markdown")
        except XReadError as exc:
            logger.warning("X markdown render unavailable account=%s detail=%s", handle, exc)
        html = ""
        try:
            html = await self._render(handle, mode="html")
        except XReadError as exc:
            logger.warning("X html render unavailable account=%s detail=%s", handle, exc)
        identifiers = parse_article_ids(html)
        bodies = parse_article_texts(html)
        posts = parse_posts(markdown, handle, tier)
        if not posts and bodies:
            # The markdown rendering failed; the page still carries the bodies.
            posts = [
                XPost(handle=handle, tier=tier, text=body[:600], url=None,
                      published_at=None, status_id=None)
                for body in bodies if body
            ]
        aligned: list[XPost] = []
        for index, post in enumerate(posts):
            status_id = post.status_id
            if status_id is None and index < len(identifiers):
                status_id = identifiers[index]
            published_at = post.published_at
            url = post.url
            if status_id and published_at is None:
                moment = snowflake_timestamp(status_id)
                if moment:
                    published_at = _stamp(moment)
                url = f"https://x.com/{handle}/status/{status_id}"
            text = dedupe_repeated_prefix(post.text)
            if not text and index < len(bodies):
                text = dedupe_repeated_prefix(bodies[index])
            aligned.append(XPost(
                handle=handle, tier=tier, text=text[:600], url=url,
                published_at=published_at, status_id=status_id, truncated=post.truncated,
            ))
        aligned = [post for post in aligned if post.text][: self.max_posts]
        for index, post in enumerate(aligned):
            if not post.truncated or not post.status_id:
                continue
            tweet = await self._resolve(handle, post.status_id)
            text = tweet.get("text") if isinstance(tweet, dict) else None
            if isinstance(text, str) and text.strip():
                aligned[index] = XPost(
                    handle=post.handle, tier=post.tier, text=text.strip()[:600],
                    url=post.url, published_at=post.published_at,
                    status_id=post.status_id, truncated=False,
                )
        return aligned
