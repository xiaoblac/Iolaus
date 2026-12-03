"""TLC, schedule derivation and verdict. The TLC tests need IOLAUS_TLA2TOOLS."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from iolaus import case as case_mod
from iolaus.ledger import Ledger
from iolaus.schedule import derive
from iolaus.tlc import check, model_sha, set_fixes
from iolaus.verdict import compute

HERE = Path(__file__).resolve().parent
JAR = os.environ.get("IOLAUS_TLA2TOOLS")


class FixesTest(unittest.TestCase):
    def test_set_fixes(self):
        cfg = "CONSTANTS\n    FIX_A = TRUE\nCONSTANT FIX_B = FALSE\n    N = 3\nINVARIANT Inv\n"
        off, values = set_fixes(cfg, "off")
        self.assertEqual(values, {"FIX_A": False, "FIX_B": False})
        self.assertIn("    FIX_A = FALSE\n", off)
        self.assertIn("CONSTANT FIX_B = FALSE\n", off)
        self.assertIn("    N = 3\n", off)
        _, values = set_fixes(cfg, "as-is")
        self.assertEqual(values, {"FIX_A": True, "FIX_B": False})

    def test_model_sha_ignores_fix_values(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d)
            shutil.copy(HERE / "tla" / "Counter.tla", m)
            (m / "a.cfg").write_text("CONSTANTS\n    FIX_LOCK = TRUE\n")
            h1 = model_sha(m, "a.cfg")
            (m / "a.cfg").write_text("CONSTANTS\n    FIX_LOCK = FALSE\n")
            self.assertEqual(h1, model_sha(m, "a.cfg"))
            (m / "a.cfg").write_text("CONSTANTS\n    FIX_LOCK = FALSE\nINVARIANT X\n")
            self.assertNotEqual(h1, model_sha(m, "a.cfg"))


@unittest.skipUnless(JAR, "IOLAUS_TLA2TOOLS not set")
class EndToEndTest(unittest.TestCase):
    """K1/K2 on the Counter model, schedules derived from traces, and verdicts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.fix = d / "fix.patch"
        self.fix.write_text("--- a/x\n+++ b/x\n")
        self.run_dir = d / "run"
        case_mod.init(self.run_dir, kernel_src=d, image=d / "img", image_key=d / "key",
                      report_tool=d / "tool", tla2tools=Path(JAR), java="java",
                      fix=[self.fix], src_has_fix=True, bug_titles=["KASAN: bug"],
                      inputs=[], configs=[], task=None)
        model = self.run_dir / "work" / "model"
        model.mkdir()
        shutil.copy(HERE / "tla" / "Counter.tla", model)
        shutil.copy(HERE / "tla" / "Counter.cfg", model)
        self.spec, self.cfg = model / "Counter.tla", model / "Counter.cfg"

    def tearDown(self):
        self.tmp.cleanup()

    def test_k1_k2_schedule_verdict(self):
        k1 = check(self.run_dir, self.spec, self.cfg, "off", 1, 300, "1g")
        self.assertEqual(k1["outcome"], "violation", k1)
        self.assertEqual(k1["violation"]["name"], "NoLostUpdate")
        self.assertEqual(k1["actions"], ["<Initial predicate>", "Read", "Read", "Write", "Write"])
        k2 = check(self.run_dir, self.spec, self.cfg, "on", 1, 300, "1g")
        self.assertEqual(k2["outcome"], "no_violation", k2)
        self.assertEqual(k1["model_sha256"], k2["model_sha256"])

        mapping = self.run_dir / "work" / "mapping.json"
        mapping.write_text(json.dumps({"actions": {"Read": ["r"]}}))
        bad = derive(self.run_dir, k1["id"], mapping, 5000)
        self.assertIn("Write", bad["error"])
        mapping.write_text(json.dumps({"actions": {"Read": ["r"], "Write": ["w1", "w2"]}}))
        sched = derive(self.run_dir, k1["id"], mapping, 5000)
        self.assertEqual(sched["steps"], ["r", "r", "w1", "w2", "w1", "w2"])

        # No K3 and the clean K2 -> undecided, missing K3.
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "undecided")
        self.assertEqual(v["missing"], ["K3"])

        # Builds: "pre" reverts the fix (source has it), "post" keeps it.
        led = Ledger(self.run_dir)
        for name, inputs in (("pre", {"revert:fix.patch": self.fix}), ("post", {})):
            rid = led.start("build", {"name": name}, inputs)
            led.end(rid, "ok", {"name": name})
        rid = led.start("replay", {"build": "pre"}, {})
        led.end(rid, "ok", {"reports": [{"type": "KASAN", "title": "KASAN: bug"}]})
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "no_violation_found", v)

        # A fix that does not help: the lock is taken but never waited for, so
        # K2 (fixes on) still loses an update, on a new model hash.
        weak = self.spec.read_text().replace("FIX_LOCK => lock = 0", "TRUE")
        self.spec.write_text(weak)
        k1b = check(self.run_dir, self.spec, self.cfg, "off", 1, 300, "1g")
        k2b = check(self.run_dir, self.spec, self.cfg, "on", 1, 300, "1g")
        self.assertEqual(k2b["outcome"], "violation", k2b)
        self.assertEqual(k1b["model_sha256"], k2b["model_sha256"])
        sched = derive(self.run_dir, k2b["id"], mapping, 5000)
        rid = led.start("replay", {"build": "post"}, {"schedule": Path(sched["schedule"])})
        led.end(rid, "ok", {"schedule_completed": True,
                            "reports": [{"type": "KASAN", "title": "KASAN: other"}]})
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "incomplete", v)
        chain = v["chains"][0]
        self.assertEqual((chain["K2"], chain["K1"], chain["kind"]),
                         (k2b["id"], k1b["id"], "original defect remains"))


if __name__ == "__main__":
    unittest.main()
