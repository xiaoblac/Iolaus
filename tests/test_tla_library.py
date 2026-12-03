"""Self-checks of the kernel semantics library (tla/tests). Needs IOLAUS_TLA2TOOLS.

Each tla/tests/<Spec>_<variant>.cfg starts with a line
    \\* expect: no_violation
or  \\* expect: violation <invariant>
and is checked with TLC against <Spec>.tla.
"""

import os
import tempfile
import unittest
from pathlib import Path

from iolaus import REPO
from iolaus.tlc import outcome, parse_output, run_tlc, violation_name

JAR = os.environ.get("IOLAUS_TLA2TOOLS")
TESTS = REPO / "tla" / "tests"


@unittest.skipUnless(JAR, "IOLAUS_TLA2TOOLS not set")
class LibraryTest(unittest.TestCase):
    def test_litmus(self):
        cfgs = sorted(TESTS.glob("*.cfg"))
        self.assertTrue(cfgs)
        for cfg in cfgs:
            with self.subTest(cfg=cfg.name):
                expect = cfg.read_text().splitlines()[0].split("expect:")[1].split()
                spec = cfg.stem.rsplit("_", 1)[0] + ".tla"
                with tempfile.TemporaryDirectory() as d:
                    code, out = run_tlc("java", Path(JAR), TESTS, spec, cfg.name, Path(d),
                                        1, 300, "1g")
                got = [outcome(code)]
                if got[0] == "violation":
                    got.append(violation_name(code, parse_output(out)[0]))
                self.assertEqual(got, expect, out[-2000:])


if __name__ == "__main__":
    unittest.main()
