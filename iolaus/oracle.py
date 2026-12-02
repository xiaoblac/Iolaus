"""Kernel reports, read by reFuzz's kernel_report_tool.

kernel_report_tool wraps reFuzz's KernelReportParser, which follows
syzkaller's Linux reporter: it reads a log on stdin and prints the first
report as JSON (title, report_type, KASAN details, stacks), or
{"found": false}. Kvd reads reports through the same tool. All matching rules
come from the tool; this module only feeds it.

kmemleak dumps are passed the way syz-executor passes them: each leaked
object prefixed with "BUG: memory leak".
"""

import json
import re
import subprocess
from pathlib import Path


def parse(tool: Path, text: str) -> dict | None:
    run = subprocess.run([str(tool)], input=text, capture_output=True, text=True, check=True)
    report = json.loads(run.stdout)
    return report if report.get("found") else None


def console_reports(tool: Path, text: str) -> list:
    """Every report in the console, in order.

    The tool returns the first report only. Its raw_title is the report's
    first line as printed, so the search continues after that line until the
    tool finds nothing more.
    """
    reports = []
    while True:
        report = parse(tool, text)
        if not report:
            return reports
        reports.append(report)
        at = text.find(report["raw_title"])
        if at < 0:
            return reports
        text = text[at + len(report["raw_title"]):]


def kmemleak_reports(tool: Path, text: str) -> list:
    objects = re.split(r"(?m)^(?=unreferenced object )", text)
    reports = []
    for obj in objects:
        if obj.startswith("unreferenced object "):
            report = parse(tool, "BUG: memory leak\n" + obj)
            if report:
                reports.append(report)
    return reports
