"""Run the agent on a case, isolated in a bwrap sandbox.

The agent is Claude Code pointed at an Anthropic-compatible endpoint. The
caller provides ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN and ANTHROPIC_MODEL
in the environment; the key is passed through the environment only.

Inside the sandbox the agent sees:
  /work         its workspace (read-write)
  /records      tool records: ledger, builds, replays (read-only)
  /kernel       the case's kernel source (read-only)
  /opt/iolaus   this repository; `iolaus` on PATH forwards to the broker
and the system directories read-only. Web tools and subagents are disabled.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .. import REPO
from ..case import Case
from . import broker

PROMPT = "Read /work/TASK.md and complete the task it describes. Work only inside /work."
LLM_ENV = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_MODEL")


def run_agent(run: Path, timeout: int, claude: str | None) -> dict:
    case = Case(run)
    missing = [k for k in LLM_ENV if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"set {', '.join(missing)} in the environment")
    claude = os.path.realpath(claude or shutil.which("claude") or "")
    if not os.path.isfile(claude):
        raise SystemExit("claude binary not found; pass --claude")
    adir = case.run / "agent"
    if adir.exists():
        raise SystemExit(f"{adir} exists; an agent session is never overwritten")
    (adir / "cfg").mkdir(parents=True)
    sock = adir / "iolaus.sock"
    server = broker.serve(case.run, sock)

    model = os.environ["ANTHROPIC_MODEL"]
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
           "ANTHROPIC_BASE_URL": os.environ["ANTHROPIC_BASE_URL"],
           "ANTHROPIC_AUTH_TOKEN": os.environ["ANTHROPIC_AUTH_TOKEN"],
           "ANTHROPIC_MODEL": model, "ANTHROPIC_SMALL_FAST_MODEL": model,
           "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
           "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1"}
    ro = ["/usr", "/bin", "/lib", "/lib64", "/etc", "/run/systemd/resolve"]
    cmd = ["timeout", str(timeout), "bwrap"]
    for d in ro:
        cmd += ["--ro-bind", d, d]
    cmd += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--ro-bind", claude, "/opt/claude",
            "--ro-bind", str(REPO), "/opt/iolaus",
            "--ro-bind", str(case.kernel_src), "/kernel",
            "--bind", str(case.work), "/work",
            "--ro-bind", str(case.records), "/records",
            "--bind", str(sock), "/run/iolaus.sock",
            "--bind", str(adir / "cfg"), "/cfg",
            "--setenv", "HOME", "/cfg", "--setenv", "CLAUDE_CONFIG_DIR", "/cfg",
            "--setenv", "PATH", "/opt/iolaus/bin:/usr/bin:/bin",
            "--setenv", "IOLAUS_BROKER", "/run/iolaus.sock",
            "--chdir", "/work", "--unshare-pid", "--die-with-parent",
            "/opt/claude", "-p", PROMPT,
            "--allowedTools", "Bash Read Write Edit Glob Grep",
            "--disallowedTools", "WebFetch WebSearch Agent",
            "--output-format", "stream-json", "--verbose"]
    start = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    with open(adir / "stream.jsonl", "wb") as out, open(adir / "stderr.log", "wb") as err:
        rc = subprocess.run(cmd, env=env, stdout=out, stderr=err).returncode
    server.shutdown()
    server.server_close()
    version = subprocess.run([claude, "--version"], stdout=subprocess.PIPE).stdout.decode().strip()
    meta = {"model": model, "harness": f"claude-code {version}", "start": start,
            "end": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "timeout_s": timeout, "exit": rc}
    (adir / "meta.json").write_text(json.dumps(meta, indent=2))
    return meta
