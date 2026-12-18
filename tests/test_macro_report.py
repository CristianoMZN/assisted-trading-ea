import unittest

from backend.openai_api import (
    MACRO_REPORT_SCHEMA,
    OpenAIApiError,
    validate_macro_report,
)


def report(status="available", **overrides):
    """Return a valid structured macroeconomic report (v8)."""
    available = status == "available"
    value = {
        "status": status,
        "summary": "Juros externos sustentam o lado comprador do dólar.",
        "assessment": {
            "bias": "supports_upside" if available else "unclear",
            "confidence": "medium" if available else "low",
            "horizon": "intraday",
            "attention": "medium" if available else "low",
            "rationale": "Corte de juros nos EUA reduz o diferencial de juros." if available else "Sem fato macro material.",
            "invalidators": "Copia de juros divergente do consenso.",
        },
        "drivers": [{
            "factor": "fed_policy", "direction": "supports_upside",
            "detail": "Ciclo de juros descendente nos EUA.",
            "channel": "Juros dos EUA pressionam a demanda por dólar.",
            "relevance": "high",
        }] if available else [],
        "events": [{
            "name": "Payroll", "time_brl": "2026-11-26T10:00:00-03:00",
            "state": "upcoming", "impact": "mixed", "expectation_vs_result": "",
        }] if available else [],
        "sources": [{
            "title": "Comunicado do Federal Reserve", "url": "https://www.federalreserve.gov/fato",
            "published_at": None, "confirmation": "official_confirmation", "relevance": "high",
        }] if available else [],
    }
    value.update(overrides)
    return value


class MacroReportValidationTests(unittest.TestCase):
    def test_valid_report_is_accepted_with_derived_source_fields(self):
        result = validate_macro_report(report(), "WDO")
        self.assertEqual(result["assessment"]["bias"], "supports_upside")
        self.assertEqual(result["sources"][0]["source_name"], "www.federalreserve.gov")
        self.assertEqual(result["sources"][0]["source_type"], "primary_official")
        self.assertEqual(result["sources"][0]["instrument"], "WDO")
        self.assertEqual(set(result), set(MACRO_REPORT_SCHEMA["properties"]))

    def test_instrument_is_required(self):
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(report(), "SPX")
        self.assertEqual(caught.exception.code, "invalid_model_output")

    def test_missing_and_extra_fields_are_rejected_without_content(self):
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report({"status": "available", "private": "do not log"}, "WDO")
        self.assertIn("missing fields", caught.exception.message)
        self.assertNotIn("private", caught.exception.message)
        value = report()
        value["extra_field"] = "x"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(value, "WDO")
        self.assertIn("unexpected field count: 1", caught.exception.message)

    def test_summary_and_assessment_text_are_bounded(self):
        for summary in ("", None, "x" * 601):
            with self.subTest(summary=type(summary).__name__):
                with self.assertRaises(OpenAIApiError) as caught:
                    validate_macro_report(report(summary=summary), "WDO")
                self.assertIn("summary", caught.exception.message)
        value = report()
        value["assessment"]["rationale"] = "x" * 301
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(value, "WDO")
        self.assertIn("rationale", caught.exception.message)

    def test_assessment_enums_are_strict(self):
        for field, value in (
            ("bias", "pressure_up"), ("confidence", "certain"),
            ("horizon", "weekly"), ("attention", "extreme"),
        ):
            with self.subTest(field=field):
                payload = report()
                payload["assessment"][field] = value
                with self.assertRaises(OpenAIApiError) as caught:
                    validate_macro_report(payload, "WDO")
                self.assertIn(field, caught.exception.message)

    def test_available_report_requires_drivers_and_sources(self):
        payload = report(drivers=[])
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("driver", caught.exception.message)
        payload = report(sources=[])
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("source", caught.exception.message)

    def test_non_available_report_carries_no_content(self):
        payload = report(status="no_relevant_news")
        payload["drivers"] = report()["drivers"]
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("must not include drivers", caught.exception.message)

    def test_unclear_bias_cannot_carry_high_confidence(self):
        payload = report()
        payload["assessment"]["bias"] = "unclear"
        payload["assessment"]["confidence"] = "medium"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("unclear", caught.exception.message)

    def test_high_confidence_requires_two_strong_aligned_drivers(self):
        payload = report()
        payload["assessment"]["confidence"] = "high"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("two high-relevance drivers", caught.exception.message)
        payload["drivers"].append({**payload["drivers"][0], "direction": "supports_downside"})
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("conflicting driver", caught.exception.message)
        payload["drivers"][1]["direction"] = "supports_upside"
        validated = validate_macro_report(payload, "WDO")
        self.assertEqual(validated["assessment"]["confidence"], "high")

    def test_high_confidence_requires_a_directional_bias(self):
        payload = report()
        payload["assessment"]["bias"] = "neutral"
        payload["assessment"]["confidence"] = "high"
        payload["drivers"].append({**payload["drivers"][0]})
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("directional bias", caught.exception.message)

    def test_sources_require_allowed_https_urls(self):
        for url, diagnostic in (
            ("http://www.bcb.gov.br/fato", "allowed source"),
            ("https://example.org/fato", "allowed source"),
            ("https://user:pass@www.bcb.gov.br/fato", "allowed source"),
        ):
            with self.subTest(url=url):
                payload = report()
                payload["sources"][0]["url"] = url
                with self.assertRaises(OpenAIApiError) as caught:
                    validate_macro_report(payload, "WDO")
                self.assertIn(diagnostic, caught.exception.message)

    def test_publication_time_without_timezone_is_dropped(self):
        payload = report()
        payload["sources"][0]["published_at"] = "2026-11-26"
        validated = validate_macro_report(payload, "WDO")
        self.assertIsNone(validated["sources"][0]["published_at"])

    def test_driver_and_event_fields_are_bounded_and_typed(self):
        payload = report()
        payload["drivers"][0]["factor"] = "crypto"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("factor", caught.exception.message)
        payload = report()
        payload["drivers"][0]["channel"] = "x" * 301
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("driver channel", caught.exception.message)
        payload = report()
        payload["events"][0]["state"] = "expected"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("state", caught.exception.message)
        payload = report()
        payload["events"][0]["time_brl"] = 12345
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("time_brl", caught.exception.message)

    def test_list_caps_are_enforced(self):
        payload = report()
        payload["drivers"] = payload["drivers"] * 4
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("drivers", caught.exception.message)
        payload = report()
        payload["sources"] = payload["sources"] * 5
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("sources", caught.exception.message)


class SocialSourceTierTests(unittest.TestCase):
    """The tier of the account decides whether a post may be cited."""

    ACCOUNTS = {"deitaone": "wire", "bancocentralbr": "official", "zerohedge": "rumor"}

    def social_report(self, handle, confirmation, relevance="medium"):
        payload = report()
        payload["sources"] = [{
            "title": "Publicação do mercado", "url": f"https://x.com/{handle}/status/2133987544903684192",
            "published_at": "2026-12-18T18:07:32Z", "confirmation": confirmation,
            "relevance": relevance,
        }]
        return payload

    def test_wire_account_may_be_cited_as_a_single_report(self):
        payload = self.social_report("DeItaone", "single_report")
        result = validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertEqual(result["sources"][0]["source_type"], "social_media")
        self.assertFalse(result["sources"][0]["rumor_only"])

    def test_official_account_must_be_cited_through_the_official_page(self):
        payload = self.social_report("BancoCentralBR", "official_confirmation")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertIn("official account", caught.exception.message)

    def test_rumor_account_requires_the_rumor_confirmation(self):
        payload = self.social_report("zerohedge", "single_report")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertIn("confirmation level", caught.exception.message)

    def test_rumor_account_cannot_carry_high_relevance(self):
        payload = self.social_report("zerohedge", "unverified_rumor", relevance="high")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertIn("high relevance", caught.exception.message)

    def test_account_outside_the_monitored_list_is_rejected(self):
        payload = self.social_report("contaqualquer", "single_report")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertIn("not monitored", caught.exception.message)

    def test_social_source_alone_cannot_carry_a_directional_view(self):
        payload = self.social_report("zerohedge", "unverified_rumor")
        payload["assessment"] = {
            "bias": "supports_upside", "confidence": "medium", "horizon": "intraday",
            "attention": "medium", "rationale": "Boato do mercado.",
            "invalidators": "Divergência do BoJ.",
        }
        payload["drivers"][0]["relevance"] = "high"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO", x_accounts=self.ACCOUNTS)
        self.assertIn("only rumours", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
