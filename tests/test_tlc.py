"""TLC, schedules, conformance and the verdict. The TLC tests need IOLAUS_TLA2TOOLS."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from iolaus import case as case_mod
from iolaus.conform import constants_of
from iolaus.ledger import Ledger
from iolaus.schedule import derive, events_of
from iolaus.tlc import check, model_sha, set_fixes
from iolaus.verdict import compute

HERE = Path(__file__).resolve().parent
JAR = os.environ.get("IOLAUS_TLA2TOOLS")


class PureTest(unittest.TestCase):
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

    def test_events_of(self):
        self.assertEqual(events_of('/\\ x = 1\n/\\ iolausEv = <<"a", "b">>\n'), ["a", "b"])
        self.assertEqual(events_of('/\\ iolausEv = <<>>'), [])
        self.assertIsNone(events_of('/\\ x = 1'))

    def test_constants_of(self):
        cfg = ("\\* comment\nCONSTANTS\n    N = 2 \\* two\n    FIX_A = TRUE\n"
               "SPECIFICATION Spec\nINVARIANT\n    Inv\nCONSTANT M = 1\n")
        self.assertEqual(constants_of(cfg),
                         "CONSTANTS\n    N = 2 \\* two\n    FIX_A = TRUE\nCONSTANT M = 1")


@unittest.skipUnless(JAR, "IOLAUS_TLA2TOOLS not set")
class EndToEndTest(unittest.TestCase):
    """The Counter model: K1, K2, a schedule, conformance, and the verdicts."""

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
        self.led = Ledger(self.run_dir)
        # Builds: "pre" reverts the fix (the source has it), "post" keeps it.
        for name, inputs in (("pre", {"revert:fix.patch": self.fix}), ("post", {})):
            rid = self.led.start("build", {"name": name}, inputs)
            self.led.end(rid, "ok", {"name": name})

    def tearDown(self):
        self.tmp.cleanup()

    def _trace(self, build: str, slices: dict) -> str:
        """A trace call as trace.py records it, with the given slices."""
        rid = self.led.start("trace", {"build": build}, {})
        path = self.run_dir / "records" / f"{rid}-slices.json"
        path.write_text(json.dumps(slices))
        self.led.end(rid, "ok", {"slices": str(path), "slice_lengths": {}, "reports": []})
        return rid

    def _conform(self, trace_id):
        from iolaus.conform import conform
        return conform(self.run_dir, trace_id, self.spec, self.cfg, [], 1, 300, "1g")

    def test_conformance(self):
        lost = ["read", "read", "write", "write"]
        serial = ["read", "write", "read", "write"]
        pre = self._conform(self._trace("pre", {"1/0": lost, "2/0": serial}))
        self.assertEqual(pre["fixes_mode"], "off")
        self.assertTrue(pre["accepted_all"], pre)
        post = self._conform(self._trace("post", {"1/0": lost, "2/0": serial}))
        self.assertEqual(post["fixes_mode"], "on")
        self.assertEqual(post["rejected"], ["1/0"])
        row = next(r for r in post["slices"] if r["slice"] == "1/0")
        self.assertEqual((row["prefix"], row["stuck_at"]), (1, "read"))

    def test_k1_k2_schedule_verdict(self):
        k1 = check(self.run_dir, self.spec, self.cfg, "off", 1, 300, "1g")
        self.assertEqual(k1["outcome"], "violation", k1)
        self.assertEqual(k1["violation"]["name"], "NoLostUpdate")
        self.assertEqual(k1["actions"], ["<Initial predicate>", "Read", "Read", "Write", "Write"])
        k2 = check(self.run_dir, self.spec, self.cfg, "on", 1, 300, "1g")
        self.assertEqual(k2["outcome"], "no_violation", k2)
        self.assertEqual(k1["model_sha256"], k2["model_sha256"])
        sched = derive(self.run_dir, k1["id"], 5000)
        self.assertEqual(sched["steps"], ["read", "read", "write", "write"])

        missing = compute(self.run_dir)["missing"]
        self.assertEqual(missing[0], "K3")
        self.assertTrue(missing[1].startswith("K5"), missing)
        rid = self.led.start("replay", {"build": "pre"}, {})
        self.led.end(rid, "ok", {"reports": [{"type": "KASAN", "title": "KASAN: bug"}]})
        # Clean K2 and K3, but nothing shows the fixed model matches the kernel.
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "undecided")
        self.assertTrue(v["missing"][0].startswith("K5"), v)
        self._conform(self._trace("post", {"1/0": ["read", "write", "read", "write"]}))
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "no_violation_found", v)
        # A rejected conformance check of the same model withdraws it.
        self._conform(self._trace("post", {"1/0": ["read", "read"]}))
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "undecided", v)
        self.assertEqual(len(v["rejected_conformance"]), 1)

    def test_incomplete(self):
        # A fix that does not help: the lock is taken but never waited for.
        self.spec.write_text(self.spec.read_text().replace("FIX_LOCK => lock = 0", "TRUE"))
        k1 = check(self.run_dir, self.spec, self.cfg, "off", 1, 300, "1g")
        k2 = check(self.run_dir, self.spec, self.cfg, "on", 1, 300, "1g")
        self.assertEqual(k2["outcome"], "violation", k2)
        sched = derive(self.run_dir, k2["id"], 5000)
        rid = self.led.start("replay", {"build": "post"}, {"schedule": Path(sched["schedule"])})
        self.led.end(rid, "ok", {"schedule_completed": True,
                                 "reports": [{"type": "KASAN", "title": "KASAN: other"}]})
        v = compute(self.run_dir)
        self.assertEqual(v["verdict"], "incomplete", v)
        chain = v["chains"][0]
        self.assertEqual((chain["K2"], chain["K1"], chain["kind"]),
                         (k2["id"], k1["id"], "original defect remains"))


if __name__ == "__main__":
    unittest.main()
