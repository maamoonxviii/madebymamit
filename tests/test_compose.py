"""The compose file must never publish a port on a public address."""
import json
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def compose_config():
    names = re.findall(r"^([A-Z0-9_]+)=", (ROOT / ".env.example").read_text(), re.M)
    env = {**os.environ, **{name: "x" for name in names}}
    done = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "compose.yaml"), "config", "--format", "json"],
        capture_output=True, text=True, env=env, cwd=ROOT,
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class Compose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = compose_config()

    def test_every_published_port_is_local_only(self):
        published = 0
        for name, service in self.config["services"].items():
            self.assertNotEqual(service.get("network_mode"), "host", name)
            for port in service.get("ports", []):
                published += 1
                self.assertEqual(port.get("host_ip"), "127.0.0.1", f"{name} publishes {port}")
        self.assertGreater(published, 0)

    def test_databases_publish_nothing(self):
        for name in ("postgres", "glpi-db"):
            self.assertFalse(self.config["services"][name].get("ports"), name)

    def test_every_service_has_health_check_memory_limit_and_no_privileges(self):
        for name, service in self.config["services"].items():
            self.assertIn("healthcheck", service, name)
            self.assertIn("mem_limit", service, name)
            self.assertFalse(service.get("privileged"), name)

    def test_no_secret_is_written_in_the_file(self):
        text = (ROOT / "compose.yaml").read_text()
        for line in text.splitlines():
            if re.search(r"(PASSWORD|KEY|TOKEN|SECRET)\s*:", line):
                # Either required from .env (${NAME:?...}) or optional and empty (${NAME:-}).
                self.assertRegex(line, r"\$\{[A-Z0-9_]+:(\?|-\})", line)


if __name__ == "__main__":
    unittest.main()
