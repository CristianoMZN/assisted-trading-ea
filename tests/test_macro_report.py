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
            "direction": "supports_upside", "impact": "high",
            "channel": "Juros dos EUA sustentam o dólar global.",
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

    def test_source_reading_fields_are_strict(self):
        for field, value in (
            ("direction", "bullish"), ("impact", "extreme"),
        ):
            with self.subTest(field=field):
                payload = report()
                payload["sources"][0][field] = value
                with self.assertRaises(OpenAIApiError) as caught:
                    validate_macro_report(payload, "WDO")
                self.assertIn(field, caught.exception.message)
        payload = report()
        payload["sources"][0]["channel"] = "x" * 301
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("source channel", caught.exception.message)
        # The per-source reading is mandatory: a v8-shaped source is rejected.
        payload = report()
        payload["sources"][0].pop("direction")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("source 0", caught.exception.message)

    def test_source_direction_may_diverge_from_the_aggregate_bias(self):
        payload = report()
        payload["sources"][0]["direction"] = "supports_downside"
        payload["sources"][0]["impact"] = "low"
        validated = validate_macro_report(payload, "WDO")
        self.assertEqual(validated["sources"][0]["direction"], "supports_downside")
        self.assertEqual(validated["assessment"]["bias"], "supports_upside")

    def test_opposing_high_drivers_forbid_a_directional_bias(self):
        payload = report()
        payload["drivers"] = [
            {"factor": "bcb_policy", "direction": "supports_downside",
             "detail": "Ciclo de juros ascendente no Brasil.", "channel": "DI mais alto sustenta o real.",
             "relevance": "high"},
            {"factor": "fed_policy", "direction": "supports_upside",
             "detail": "Ciclo de juros descendente nos EUA.", "channel": "Juros dos EUA sustentam o dólar.",
             "relevance": "high"},
        ]
        payload["assessment"]["confidence"] = "medium"
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("Opposing high-relevance drivers", caught.exception.message)
        # The same evidence is valid as a declared conflict or stagnation.
        payload["assessment"]["bias"] = "unclear"
        payload["assessment"]["confidence"] = "low"
        validated = validate_macro_report(payload, "WDO")
        self.assertEqual(validated["assessment"]["bias"], "unclear")
        payload["assessment"]["bias"] = "neutral"
        payload["assessment"]["confidence"] = "medium"
        validated = validate_macro_report(payload, "WDO")
        self.assertEqual(validated["assessment"]["bias"], "neutral")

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
        payload["sources"] = payload["sources"] * 7
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("sources", caught.exception.message)


class SocialSourceRejectionTests(unittest.TestCase):
    """A social network URL is never a report source."""

    def social_report(self, handle, confirmation="single_report"):
        payload = report()
        payload["sources"] = [{
            "title": "Publicação do mercado", "url": f"https://x.com/{handle}/status/2133987544903684192",
            "published_at": "2026-12-18T18:07:32Z", "confirmation": confirmation,
            "relevance": "medium", "direction": "supports_downside", "impact": "medium",
            "channel": "Publicação sem página verificável.",
        }]
        return payload

    def test_social_url_is_rejected_outside_the_allowed_list(self):
        payload = self.social_report("DeItaone")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("outside the allowed source list", caught.exception.message)

    def test_social_url_is_rejected_even_as_an_unverified_rumor(self):
        payload = self.social_report("zerohedge", "unverified_rumor")
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report(payload, "WDO")
        self.assertIn("outside the allowed source list", caught.exception.message)

    def test_press_source_keeps_financial_news_type_without_rumor_flag(self):
        payload = report()
        payload["sources"] = [{
            "title": "Reportagem do Valor", "url": "https://valor.globo.com/economia/noticia/2026/12/18/selic.html",
            "published_at": "2026-12-18T18:07:32Z", "confirmation": "single_report",
            "relevance": "medium", "direction": "supports_downside", "impact": "low",
            "channel": "Expectativa de Selic alimenta o diferencial de juros.",
        }]
        result = validate_macro_report(payload, "WDO")
        self.assertEqual(result["sources"][0]["source_type"], "financial_news")
        self.assertFalse(result["sources"][0]["rumor_only"])


if __name__ == "__main__":
    unittest.main()
