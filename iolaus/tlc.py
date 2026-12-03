"""Model checking with TLC (checks K1 and K2).

A model is a TLA+ spec plus a TLC config. Each change the fix makes is a
boolean constant named FIX_<something>, assigned in the config on a line of
its own (`FIX_X = TRUE`, optionally preceded by CONSTANT or CONSTANTS).
`--fixes off` sets them all FALSE (K1: the model must reach the original
bug), `--fixes on` sets them all TRUE (K2: does the fixed model still
violate a property?), and `--fixes as-is` keeps the config's values.

The spec's directory (*.tla) and the config are snapshotted into
records/tlc/<id>/model/, and TLC runs on the snapshot. The model hash ignores
the FIX_* values, so a K1 call and a K2 call on the same model have the same
hash. The Iolaus kernel semantics library (tla/) is on TLC's library path.

TLC runs in tool mode (-tool). The outcome comes from TLC's exit status:
0 means no violation, 10-14 means a violation (assumption, deadlock, safety,
liveness, assertion), anything else means an error. The violation message
and the trace come from TLC's tool-mode messages: 2110 (invariant violated),
2114 (deadlock), 2217 (one state of the trace).
"""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import REPO
from .case import Case
from .ledger import Ledger

LIBRARY = REPO / "tla"
FIX_LINE = re.compile(r"^(\s*(?:CONSTANTS?\s+)?)(FIX_\w+)(\s*=\s*)(TRUE|FALSE)(\s*)$")
VIOLATIONS = {10: "assumption", 11: "deadlock", 12: "safety", 13: "liveness", 14: "assertion"}
MSG = re.compile(r"@!@!@STARTMSG (\d+):\d+ @!@!@\n(.*?)@!@!@ENDMSG \1 @!@!@", re.S)
STATE_HEAD = re.compile(r"^(\d+): <(.*?)>\s*$")
MSG_VIOLATION = {"2110", "2107", "2112", "2114", "2116", "2131", "2132"}


def set_fixes(cfg: str, mode: str) -> tuple:
    """Returns the config with FIX_* constants set, and their values."""
    out, fixes = [], {}
    for line in cfg.splitlines():
        m = FIX_LINE.match(line)
        if m:
            value = {"on": "TRUE", "off": "FALSE"}.get(mode, m.group(4))
            fixes[m.group(2)] = value == "TRUE"
            line = m.group(1) + m.group(2) + m.group(3) + value + m.group(5)
        out.append(line)
    return "\n".join(out) + "\n", fixes


def model_sha(model: Path, cfg_name: str) -> str:
    h = hashlib.sha256()
    for f in sorted(model.glob("*.tla")):
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    cfg = "\n".join(FIX_LINE.sub(r"\1\2\3*\5", l)
                    for l in (model / cfg_name).read_text().splitlines())
    h.update(cfg.encode())
    return h.hexdigest()


def parse_output(text: str) -> tuple:
    """TLC tool-mode output -> (violation message, trace, stats)."""
    message, trace, stats = None, [], None
    for code, body in MSG.findall(text):
        if code in MSG_VIOLATION and message is None:
            message = body.strip()
        elif code == "2217":
            head, _, state = body.partition("\n")
            m = STATE_HEAD.match(head)
            if m:
                label = m.group(2)
                action = "<Initial predicate>" if label == "Initial predicate" else label.split(" line ")[0]
                trace.append({"n": int(m.group(1)), "action": action, "location": label,
                              "state": state.strip()})
        elif code == "2199":
            stats = body.strip()
    return message, trace, stats


def run_tlc(java: str, jar: Path, model: Path, spec: str, cfg: str, scratch: Path,
            workers: int, timeout: int, heap: str) -> tuple:
    """Run TLC in tool mode on model/spec with model/cfg.

    Returns (exit status or None on timeout, output). scratch holds TLC's
    java.io.tmpdir and metadir: TLC unpacks its standard modules into the
    tmpdir, which must exist, and two TLC runs must not share it.
    """
    (scratch / "tmp").mkdir(parents=True)
    cmd = [java, "-XX:+UseParallelGC", f"-Xmx{heap}", f"-Djava.io.tmpdir={scratch / 'tmp'}",
           f"-DTLA-Library={LIBRARY}", "-cp", str(jar), "tlc2.TLC", "-tool",
           "-workers", str(workers), "-metadir", str(scratch / "meta"), "-config", cfg, spec]
    try:
        p = subprocess.run(cmd, cwd=model, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        code, output = p.returncode, p.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired as e:
        code, output = None, (e.stdout or b"").decode(errors="replace")
    shutil.rmtree(scratch / "tmp", ignore_errors=True)
    shutil.rmtree(scratch / "meta", ignore_errors=True)
    return code, output


def outcome(code) -> str:
    if code is None:
        return "timeout"
    if code == 0:
        return "no_violation"
    return "violation" if code in VIOLATIONS else "error"


def violation_name(code, message) -> str:
    name = re.match(r"(?:Invariant|Action property|Temporal properties) (\S+)", message or "")
    return name.group(1) if name else VIOLATIONS[code]


def snapshot(spec: Path, cfg: Path, fixes: str, model: Path) -> tuple:
    """Copy the spec's directory and the config into model/, with the FIX_*
    constants set. Returns (model dir, name of the config to run, FIX_*
    values, model hash)."""
    model.mkdir(parents=True)
    for f in spec.parent.glob("*.tla"):
        shutil.copy(f, model / f.name)
    text, values = set_fixes(cfg.read_text(), fixes)
    run_cfg = "run-" + cfg.name
    (model / run_cfg).write_text(text)
    (model / cfg.name).write_text(cfg.read_text())
    return model, run_cfg, values, model_sha(model, cfg.name)


def check(run: Path, spec: Path, cfg: Path, fixes: str, workers: int, timeout: int,
          heap: str) -> dict:
    case = Case(run)
    ledger = Ledger(case.run)
    inputs = {f"tla:{f.name}": f for f in sorted(spec.parent.glob("*.tla"))}
    inputs["cfg"] = cfg
    rid = ledger.start("tlc", {"spec": str(spec), "cfg": str(cfg), "fixes": fixes,
                               "workers": workers, "timeout": timeout, "heap": heap}, inputs)
    out = case.records / "tlc" / rid
    model, run_cfg, values, msha = snapshot(spec, cfg, fixes, out / "model")
    result = {"id": rid, "dir": str(out), "fixes_mode": fixes, "fixes": values,
              "model_sha256": msha}
    if fixes != "as-is" and not values:
        result["error"] = f"--fixes {fixes}: {cfg.name} assigns no FIX_* constant"
        ledger.end(rid, "failed", result)
        return result

    code, output = run_tlc(case.java, case.tla2tools, model, spec.name, run_cfg,
                           out / "scratch", workers, timeout, heap)
    (out / "tlc.out").write_text(output)

    message, trace, stats = parse_output(output)
    (out / "trace.json").write_text(json.dumps(trace, indent=2))
    result.update(exit=code, stats=stats, output=str(out / "tlc.out"), outcome=outcome(code))
    if result["outcome"] == "violation":
        result.update(violation={"kind": VIOLATIONS[code], "message": message,
                                 "name": violation_name(code, message)},
                      trace=str(out / "trace.json"),
                      actions=[s["action"] for s in trace])
    elif result["outcome"] == "error":
        result["error"] = f"TLC exited with {code}; see {out / 'tlc.out'}"
    ledger.end(rid, "failed" if result["outcome"] == "error" else "ok", result)
    return result
