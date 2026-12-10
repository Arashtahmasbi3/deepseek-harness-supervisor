"""Phase 0: raw DSH fixture is present, parsable, and contains real protocol events."""
import json
import re
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dsh"


class TestDshFixtures(unittest.TestCase):
    def test_fixture_contains_initialize_status_and_assistant(self):
        text = (FIXTURES / "process-a.stdout.ndjson").read_text(encoding="utf-8")
        frames = [json.loads(line) for line in text.splitlines() if line.strip()]
        self.assertTrue(any("serverInfo" in (frame.get("result") or {}) for frame in frames))
        methods = {frame.get("method") for frame in frames if "method" in frame}
        self.assertIn("session.status", methods)
        self.assertIn("session.event", methods)
        assistant = [
            frame for frame in frames
            if frame.get("method") == "session.event"
            and (frame.get("params") or {}).get("event", {}).get("type") == "assistant/message"
        ]
        self.assertGreaterEqual(len(assistant), 2)

    def test_fixtures_have_no_obvious_secret(self):
        for path in FIXTURES.glob("*.ndjson"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("api_key", text.lower())
            self.assertNotIn("bearer ", text.lower())
            self.assertIsNone(re.search(r"\bsk-[A-Za-z0-9]{20,}", text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
