import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from iolaus import REPO
from iolaus.agent import broker
from iolaus.ledger import Ledger


class MapperTest(unittest.TestCase):
    def test_paths(self):
        m = broker._Mapper(Path("/r"))
        self.assertEqual(m.arg("/work/a.c"), "/r/work/a.c")
        self.assertEqual(m.arg("--schedule=/work/s.json"), "--schedule=/r/work/s.json")
        self.assertEqual(m.arg("relative.c"), "relative.c")
        self.assertEqual(m.back("see /r/records/x"), "see /records/x")
        with self.assertRaises(ValueError):
            m.arg("/etc/passwd")
        with self.assertRaises(ValueError):
            m.arg("/workx/a")


class RoundTripTest(unittest.TestCase):
    """A sandboxed `iolaus ledger` goes through the broker and runs on the host."""

    def test_ledger_via_broker(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "work").mkdir()
            Ledger(run).start("build", {"name": "base"}, {})
            sock = run / "iolaus.sock"
            server = broker.serve(run, sock)
            try:
                env = dict(os.environ, IOLAUS_BROKER=str(sock))
                # cwd as the sandbox would report it is mapped by the broker;
                # the client sends os.getcwd(), so run it from a mapped path.
                code = ("import os, sys; sys.path.insert(0, %r); os.getcwd = lambda: '/work'; "
                        "from iolaus.cli import main; sys.exit(main(sys.argv[1:]))" % str(REPO))
                ok = subprocess.run([sys.executable, "-c", code, "ledger"], env=env,
                                    capture_output=True, text=True)
                self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
                self.assertIn("build-0001", ok.stdout)
                denied = subprocess.run([sys.executable, "-c", code, "ledger", "--run", "/work"],
                                        env=env, capture_output=True, text=True)
                self.assertEqual(denied.returncode, 2)
                other = subprocess.run([sys.executable, "-c", code, "case", "init"], env=env,
                                       capture_output=True, text=True)
                self.assertEqual(other.returncode, 2)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
