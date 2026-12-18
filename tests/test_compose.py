import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "docker-compose.yml"
SETTINGS_FILE = ROOT / "deploy" / "searxng" / "settings.yml"
MAKEFILE = ROOT / "Makefile"


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.compose = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
        self.settings = yaml.safe_load(SETTINGS_FILE.read_text(encoding="utf-8"))
        self.makefile = MAKEFILE.read_text(encoding="utf-8")

    def test_compose_declares_the_searxng_service(self):
        services = self.compose.get("services") or {}
        self.assertIn("searxng", services)
        service = services["searxng"]
        self.assertEqual(service["image"], "searxng/searxng:latest")
        self.assertIn("8080:8080", service["ports"])
        self.assertEqual(service["environment"]["BASE_URL"], "http://localhost:8080/")

    def test_compose_mounts_the_settings_file_of_the_repository(self):
        service = (self.compose.get("services") or {})["searxng"]
        volumes = service["volumes"]
        self.assertIn("./deploy/searxng/settings.yml:/etc/searxng/settings.yml:ro", volumes)
        self.assertTrue(SETTINGS_FILE.exists())

    def test_compose_defines_a_healthcheck_the_image_can_run(self):
        service = (self.compose.get("services") or {})["searxng"]
        healthcheck = service.get("healthcheck") or {}
        test = " ".join(healthcheck.get("test") or [])
        self.assertIn("/healthz", test)
        # The image ships wget and no curl.
        self.assertIn("wget", test)
        self.assertNotIn("curl", test)

    def test_searxng_settings_keep_the_json_format_the_backend_reads(self):
        formats = ((self.settings.get("search") or {}).get("formats")) or []
        self.assertIn("json", formats)

    def test_makefile_starts_and_stops_the_instance_through_compose(self):
        self.assertIn("docker compose up -d --wait", self.makefile)
        self.assertIn("searxng-down:", self.makefile)
        self.assertIn("docker compose down", self.makefile)
        # The instance is managed by compose, not by a raw docker run.
        self.assertNotIn("docker run -d --name assisted-trading-searxng", self.makefile)


if __name__ == "__main__":
    unittest.main()
