"""Acceptance test for the documents (step 10): they must match what is running."""
import json
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REQUIRED = [
    "01-systemkarta-och-forvaltningsplan.md", "02-informationsklassning-och-riskanalys.md",
    "03-registerforteckning-gdpr.md", "rutiner/onboarding.md", "rutiner/offboarding.md",
    "rutiner/backup-och-aterlasning.md", "rutiner/incidenthantering.md", "rutiner/andringshantering.md",
    "incidenter/README.md", "andringslogg.md", "checklists/windows-server-ad.md",
]


def compose_services() -> dict:
    names = re.findall(r"^([A-Z0-9_]+)=", (ROOT / ".env.example").read_text(), re.M)
    done = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "compose.yaml"), "config", "--format", "json"],
        capture_output=True, text=True, cwd=ROOT, env={**os.environ, **{n: "x" for n in names}})
    return json.loads(done.stdout)["services"]


class Documents(unittest.TestCase):
    def test_every_required_document_exists_with_an_english_summary(self):
        for name in REQUIRED:
            path = DOCS / name
            self.assertTrue(path.exists(), name)
            if name.startswith("checklists/"):
                continue  # written in English throughout
            self.assertIn("Summary in English", path.read_text("utf-8"), name)

    def test_the_system_map_lists_exactly_the_containers_that_run(self):
        text = (DOCS / "01-systemkarta-och-forvaltningsplan.md").read_text("utf-8")
        table = text.split("## 2. System i drift")[1].split("Utanför Docker")[0]
        documented = set(re.findall(r"^\| `([a-z0-9-]+)` \|", table, re.M))
        self.assertEqual(documented, set(compose_services()))

    def test_documented_versions_match_the_images(self):
        text = (DOCS / "01-systemkarta-och-forvaltningsplan.md").read_text("utf-8")
        services = compose_services()
        for service, version in (("keycloak", "26.8"), ("glpi", "12.0"), ("n8n", "2.42"),
                                 ("glpi-db", "11.4"), ("postgres", "16")):
            self.assertIn(f":{version}", services[service]["image"], service)
            row = next(line for line in text.splitlines() if line.startswith(f"| `{service}` |"))
            self.assertIn(f"| {version} |", row, service)

    def test_every_tool_and_test_the_documents_name_exists(self):
        for path in DOCS.rglob("*.md"):
            for mentioned in re.findall(r"`((?:tools|tests|deploy|db|lab|n8n|config|docs)/[\w./-]+\.\w+)`",
                                        path.read_text("utf-8")):
                self.assertTrue((ROOT / mentioned).exists(), f"{path.name} names {mentioned}")

    def test_the_documents_say_it_is_a_lab_and_never_a_client(self):
        for name in REQUIRED[:3]:
            text = (DOCS / name).read_text("utf-8").lower()
            self.assertTrue("labbmiljö" in text and "fiktiv" in text, name)
        everything = " ".join(p.read_text("utf-8").lower() for p in DOCS.rglob("*.md"))
        for forbidden in ("vår kund", "uppdragsgivare", "our client", "real employer"):
            self.assertNotIn(forbidden, everything)

    def test_the_agents_group_names_match_the_windows_checklist(self):
        import tomllib
        settings = tomllib.loads((ROOT / "config" / "lab.toml").read_text("utf-8"))["it_agent"]
        checklist = (DOCS / "checklists" / "windows-server-ad.md").read_text("utf-8")
        for groups in settings["approved_groups"].values():
            for group in groups:
                self.assertIn(f"`{group}`", checklist, group)
        for group in ("Ekonomi-Lon", "Ledning-Konfidentiellt", "IT-Admin"):
            self.assertIn(f"`{group}`", checklist, group)


if __name__ == "__main__":
    unittest.main()
