import tempfile
import unittest
from pathlib import Path

from iolaus.ledger import Ledger


class LedgerTest(unittest.TestCase):
    def test_start_end_merge(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            inp = run / "trigger.c"
            inp.write_text("int main(void) { return 0; }\n")
            led = Ledger(run)
            a = led.start("replay", {"build": "x"}, {"trigger": inp})
            b = led.start("replay", {"build": "y"}, {"trigger": inp})
            led.end(a, "ok", {"schedule_completed": True})
            self.assertEqual((a, b), ("replay-0001", "replay-0002"))
            calls = {c["id"]: c for c in led.calls()}
            self.assertEqual(calls[a]["status"], "ok")
            self.assertEqual(calls[b]["status"], "running")
            self.assertEqual(len(calls[a]["inputs"]["trigger"]), 64)


if __name__ == "__main__":
    unittest.main()
