"""Runs reFuzz's kernel_report_tool; set IOLAUS_REPORT_TOOL to its path."""

import os
import unittest
from pathlib import Path

from iolaus import oracle

TOOL = os.environ.get("IOLAUS_REPORT_TOOL")

KMEMLEAK = """unreferenced object 0xffff888012345600 (size 64):
  comm "trigger", pid 231, jiffies 4294937296
  hex dump (first 32 bytes):
    00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00  ................
  backtrace (crc 1a2b3c4d):
    kmemleak_alloc+0x4a/0x80
    __kmalloc_cache_noprof+0x2a1/0x3c0
    __do_sys_getppid+0x60/0x120
    do_syscall_64+0xc1/0x1d0
    entry_SYSCALL_64_after_hwframe+0x77/0x7f
unreferenced object 0xffff888012345700 (size 32):
  comm "trigger", pid 231, jiffies 4294937296
  backtrace (crc 1a2b3c4e):
    kmemleak_alloc+0x4a/0x80
    __kmalloc_cache_noprof+0x2a1/0x3c0
    padata_alloc_pd+0x60/0x7a0
    padata_replace+0x1c0/0x300
    do_syscall_64+0xc1/0x1d0
"""


@unittest.skipUnless(TOOL, "IOLAUS_REPORT_TOOL not set")
class OracleTest(unittest.TestCase):
    def test_kmemleak_one_report_per_object(self):
        reports = oracle.kmemleak_reports(Path(TOOL), "header line\n" + KMEMLEAK)
        self.assertEqual([r["report_type"] for r in reports], ["LEAK", "LEAK"])
        self.assertEqual(reports[0]["title"], "memory leak in getppid")  # syzkaller strips __do_sys_

    def test_console_finds_every_report(self):
        first, second = KMEMLEAK.split("unreferenced object 0xffff888012345700")
        text = ("[    1.0] boot\nBUG: memory leak\n" + first
                + "BUG: memory leak\nunreferenced object 0xffff888012345700" + second)
        titles = [r["title"] for r in oracle.console_reports(Path(TOOL), text)]
        self.assertEqual(titles, ["memory leak in getppid", "memory leak in padata_replace"])

    def test_no_report(self):
        self.assertEqual(oracle.console_reports(Path(TOOL), "[    1.0] hello\n"), [])


if __name__ == "__main__":
    unittest.main()
