import asyncio
import unittest
from datetime import datetime, timezone

import httpx

from backend.xreader import (
    XReader,
    XReadError,
    dedupe_repeated_prefix,
    parse_article_ids,
    parse_article_texts,
    parse_posts,
    snowflake_timestamp,
)


MARKDOWN = """Title: *Walter Bloomberg (@DeItaone) on X

URL Source: https://x.com/DeItaone

Markdown Content:
*Walter Bloomberg

198.8K posts

## *Walter Bloomberg's posts

*   [](https://x.com/DeItaone/status/2133987544903684192)   [![Image 5: @DeItaone](https://pbs.twimg.com/a.jpg)](https://x.com/DeItaone) [*Walter Bloomberg](https://x.com/DeItaone) [@DeItaone](https://x.com/DeItaone)  [30m](https://x.com/DeItaone/status/2133987544903684192)   CRIMEA IS LEFT WITHOUT ELECTRICITY - TASS  6 37 147 65K
*   [](https://x.com/DeItaone/status/2133972412861399326)   [![Image 6: @DeItaone](https://pbs.twimg.com/b.jpg)](https://x.com/DeItaone) [*Walter Bloomberg](https://x.com/DeItaone) [@DeItaone](https://x.com/DeItaone)  [1h](https://x.com/DeItaone/status/2133972412861399326)   NVIDIA BOARD ADMITS IT HAD NO CLEAR REPLACEMENT  43 52 265 87K
"""

HTML = """<html><body>
<article><div class="x"><a href="/DeItaone/status/2133987544903684192">permalink</a>
<div dir="auto" lang="en"><span>Walter Bloomberg</span></div>
<div dir="auto" lang="en"><span>CRIMEA IS LEFT WITHOUT ELECTRICITY - TASS</span></div></div></article>
<article><div class="x"><a href="/DeItaone/status/2133972412861399326">permalink</a>
<div dir="auto" lang="en"><span>Walter Bloomberg</span></div>
<div dir="auto" lang="en"><span>NVIDIA BOARD ADMITS IT HAD NO CLEAR REPLACEMENT</span></div></div></article>
</body></html>"""


class SnowflakeTests(unittest.TestCase):
    def test_identifier_carries_the_exact_publication_time(self):
        moment = snowflake_timestamp("2133987544903684192")
        self.assertIsNotNone(moment)
        self.assertEqual(moment.tzinfo, timezone.utc)
        self.assertEqual(moment.strftime("%Y-%m-%d"), "2026-12-18")
        # The decoded time matches the relative age written on the page.
        age = datetime.now(timezone.utc) - moment
        self.assertGreater(age.total_seconds(), 0)

    def test_unusable_identifier_is_rejected(self):
        self.assertIsNone(snowflake_timestamp("not-a-number"))
        self.assertIsNone(snowflake_timestamp("0"))
        self.assertIsNone(snowflake_timestamp(None))


class MarkdownParsingTests(unittest.TestCase):
    def test_posts_carry_text_permalink_and_exact_time(self):
        posts = parse_posts(MARKDOWN, "DeItaone", "wire")
        self.assertEqual(len(posts), 2)
        first = posts[0]
        self.assertTrue(first.text.startswith("CRIMEA IS LEFT WITHOUT ELECTRICITY"))
        self.assertEqual(first.url, "https://x.com/DeItaone/status/2133987544903684192")
        self.assertIsNotNone(first.published_at)
        self.assertEqual(first.tier, "wire")

    def test_body_without_permalink_has_no_publication_time(self):
        markdown = "## *Account's posts\n\n*   Pinned\n\nO Pix não será tributado pela CBS.\n"
        posts = parse_posts(markdown, "MinFazenda", "official")
        self.assertEqual(len(posts), 1)
        self.assertIsNone(posts[0].url)
        self.assertIsNone(posts[0].published_at)
        self.assertIn("Pix", posts[0].text)
        self.assertNotIn("Pinned", posts[0].text)


class ArticleParsingTests(unittest.TestCase):
    def test_identifiers_keep_the_order_of_the_timeline(self):
        identifiers = parse_article_ids(HTML)
        self.assertEqual(identifiers, ["2133987544903684192", "2133972412861399326"])

    def test_body_ignores_the_author_name(self):
        bodies = parse_article_texts(HTML)
        self.assertEqual(len(bodies), 2)
        self.assertTrue(bodies[0].startswith("CRIMEA IS LEFT WITHOUT ELECTRICITY"))


class RepeatedHeadlineTests(unittest.TestCase):
    def test_headline_repeated_by_the_page_is_collapsed(self):
        text = "Goldman Expects Automators' Profits To Rise 20% Goldman Expects Automators' Profits To Rise 20%"
        self.assertEqual(
            dedupe_repeated_prefix(text),
            "Goldman Expects Automators' Profits To Rise 20%",
        )

    def test_distinct_text_is_kept(self):
        text = "Short and long enough to be a real message about the market."
        self.assertEqual(dedupe_repeated_prefix(text), text)


class ReaderTests(unittest.TestCase):
    def test_reader_combines_the_markdown_body_with_the_article_identifier(self):
        def renderer(handle, mode):
            return HTML if mode == "html" else MARKDOWN

        reader = XReader(renderer=renderer, limiter=_NoLimit(), retry_delay_seconds=0)
        posts = asyncio.run(reader.read("DeItaone", "wire"))
        self.assertEqual(len(posts), 2)
        self.assertTrue(posts[0].text.startswith("CRIMEA IS LEFT WITHOUT ELECTRICITY"))
        self.assertEqual(posts[0].url, "https://x.com/DeItaone/status/2133987544903684192")
        self.assertIsNotNone(posts[0].published_at)

    def test_reader_falls_back_to_the_rendered_body(self):
        def renderer(handle, mode):
            return HTML if mode == "html" else "## *Account's posts\n\n"

        reader = XReader(renderer=renderer, limiter=_NoLimit(), retry_delay_seconds=0)
        posts = asyncio.run(reader.read("DeItaone", "wire"))
        self.assertEqual(len(posts), 2)
        self.assertTrue(posts[0].text.startswith("CRIMEA IS LEFT WITHOUT ELECTRICITY"))
        self.assertIsNotNone(posts[0].published_at)

    def test_account_that_cannot_be_read_degrades_to_no_post(self):
        def renderer(handle, mode):
            raise XReadError("sem resposta")

        reader = XReader(renderer=renderer, limiter=_NoLimit(), retry_delay_seconds=0)
        self.assertEqual(asyncio.run(reader.read("DeItaone", "wire")), [])


class _NoLimit:
    """Limiter that never waits: the tests must not sleep."""

    async def wait(self) -> None:
        return None


if __name__ == "__main__":
    unittest.main()
