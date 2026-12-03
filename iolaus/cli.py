"""iolaus <command>

Host commands:   case init, agent, build, replay, tlc, schedule, trace, conform, ledger, verdict
In the sandbox:  the same without case init and agent (forwarded to the host)
"""

import argparse
import json
import os
import sys
from pathlib import Path

SANDBOX_COMMANDS = {"build", "replay", "tlc", "schedule", "trace", "conform", "ledger", "verdict"}


def _run_dir(args) -> Path:
    return Path(args.run or os.environ.get("IOLAUS_RUN") or ".").resolve()


def cmd_case_init(args):
    from .case import init
    if args.fix and args.src_has_fix is None:
        raise SystemExit("with --fix, say whether the kernel source has it: --src-has-fix or --src-lacks-fix")
    case = init(Path(args.dir), Path(args.kernel_src), Path(args.image), Path(args.image_key),
                Path(args.report_tool), Path(args.tla2tools), args.java, args.fix,
                bool(args.src_has_fix), args.bug_title, args.input, args.config, Path(args.task) if args.task else None)
    print(case.run)


def cmd_agent(args):
    from .agent.runner import run_agent
    print(json.dumps(run_agent(_run_dir(args), args.timeout, args.claude), indent=2))


def cmd_build(args):
    from .kbuild import build
    r = build(_run_dir(args), args.name, [Path(p).resolve() for p in args.patch],
              [Path(p).resolve() for p in args.revert], [Path(c).resolve() for c in args.config],
              args.jobs, args.llvm)
    print(json.dumps(r, indent=2))
    return 0 if "error" not in r else 1


def cmd_replay(args):
    from .replay import replay
    r = replay(_run_dir(args), args.build, Path(args.trigger).resolve(), args.arg,
               Path(args.schedule).resolve() if args.schedule else None,
               args.kmemleak, args.timeout, args.cpus, args.cmdline)
    print(json.dumps(r, indent=2))
    return 0 if "error" not in r else 1


def cmd_tlc(args):
    from .tlc import check
    r = check(_run_dir(args), Path(args.spec).resolve(), Path(args.cfg).resolve(), args.fixes,
              args.workers, args.timeout, args.heap)
    r.pop("actions", None)
    print(json.dumps(r, indent=2))
    return 0 if r.get("outcome") != "error" and "error" not in r else 1


def cmd_schedule(args):
    from .schedule import derive
    r = derive(_run_dir(args), args.from_, args.timeout_ms)
    print(json.dumps(r, indent=2))
    return 0 if "error" not in r else 1


def cmd_trace(args):
    from .trace import collect
    r = collect(_run_dir(args), args.build, Path(args.trigger).resolve(), args.arg, args.runs,
                args.timeout, args.cpus, args.cmdline)
    print(json.dumps(r, indent=2))
    return 0 if "error" not in r else 1


def cmd_conform(args):
    from .conform import conform
    r = conform(_run_dir(args), args.trace, Path(args.spec).resolve(), Path(args.cfg).resolve(),
                args.key, args.workers, args.timeout, args.heap)
    print(json.dumps(r, indent=2))
    return 0 if "error" not in r else 1


def cmd_verdict(args):
    from .verdict import compute
    print(json.dumps(compute(_run_dir(args)), indent=2))


def cmd_ledger(args):
    from .ledger import Ledger
    calls = Ledger(_run_dir(args)).calls()
    if args.id:
        print(json.dumps([c for c in calls if c["id"] == args.id], indent=2))
        return
    for c in calls:
        res = c.get("result", {})
        brief = res.get("error", "").splitlines()[0] if res.get("error") else ""
        if c["tool"] == "replay" and c["status"] == "ok":
            brief = (f"schedule_completed={res.get('schedule_completed')} "
                     f"reports={[r['title'] for r in res.get('reports', [])]}")
        elif c["tool"] == "tlc" and c["status"] == "ok":
            brief = (f"fixes={res['fixes_mode']} outcome={res['outcome']} "
                     f"{res.get('violation', {}).get('name', '')}")
        elif c["tool"] == "schedule" and c["status"] == "ok":
            brief = f"from={res['from']} steps={len(res['steps'])}"
        elif c["tool"] == "trace" and c["status"] == "ok":
            brief = f"slices={len(res['slice_lengths'])} reports={[r['title'] for r in res['reports']]}"
        elif c["tool"] == "conform" and c["status"] == "ok":
            brief = (f"fixes={res['fixes_mode']} checked={res['checked']} "
                     f"accepted_all={res['accepted_all']} rejected={res['rejected']}")
        print(f"{c['id']}  {c['status']:8} {json.dumps(c['args'])[:100]}  {brief}")


def parser():
    p = argparse.ArgumentParser(prog="iolaus")
    sub = p.add_subparsers(dest="cmd", required=True)

    case = sub.add_parser("case").add_subparsers(dest="sub", required=True)
    ci = case.add_parser("init", help="create a run directory for a case")
    ci.add_argument("dir")
    ci.add_argument("--kernel-src", required=True)
    ci.add_argument("--image", required=True)
    ci.add_argument("--image-key", required=True)
    ci.add_argument("--report-tool", required=True, help="reFuzz kernel_report_tool binary")
    ci.add_argument("--tla2tools", required=True, help="tla2tools.jar")
    ci.add_argument("--java", default="java")
    ci.add_argument("--fix", action="append", default=[], help="the fix under review (patch)")
    g = ci.add_mutually_exclusive_group()
    g.add_argument("--src-has-fix", dest="src_has_fix", action="store_true", default=None)
    g.add_argument("--src-lacks-fix", dest="src_has_fix", action="store_false")
    ci.add_argument("--bug-title", action="append", default=[],
                    help="title of a report the original bug produces (for K3)")
    ci.add_argument("--input", action="append", default=[], help="file copied to work/inputs/")
    ci.add_argument("--config", action="append", default=[], help="case kernel config fragment")
    ci.add_argument("--task", help="task statement (default: iolaus/agent/task.md)")
    ci.set_defaults(func=cmd_case_init)

    for name, func in (("agent", cmd_agent), ("build", cmd_build), ("replay", cmd_replay),
                       ("tlc", cmd_tlc), ("schedule", cmd_schedule), ("trace", cmd_trace),
                       ("conform", cmd_conform), ("ledger", cmd_ledger), ("verdict", cmd_verdict)):
        s = sub.add_parser(name)
        s.add_argument("--run", help="run directory (default: $IOLAUS_RUN or .)")
        s.set_defaults(func=func)
        if name == "agent":
            s.add_argument("--timeout", type=int, default=7200)
            s.add_argument("--claude")
        elif name == "build":
            s.add_argument("--name", required=True)
            s.add_argument("--patch", action="append", default=[])
            s.add_argument("--revert", action="append", default=[])
            s.add_argument("--config", action="append", default=[])
            s.add_argument("--jobs", type=int, default=2)
            s.add_argument("--llvm", help="e.g. -20 for LLVM=-20")
        elif name == "replay":
            s.add_argument("--build", required=True)
            s.add_argument("--trigger", required=True)
            s.add_argument("--arg", action="append", default=[])
            s.add_argument("--schedule")
            s.add_argument("--kmemleak", action="store_true")
            s.add_argument("--timeout", type=int, default=300)
            s.add_argument("--cpus", type=int, default=4)
            s.add_argument("--cmdline", default="")
        elif name == "tlc":
            s.add_argument("--spec", required=True)
            s.add_argument("--cfg", required=True)
            s.add_argument("--fixes", choices=["on", "off", "as-is"], required=True)
            s.add_argument("--workers", type=int, default=2)
            s.add_argument("--timeout", type=int, default=3600)
            s.add_argument("--heap", default="4g")
        elif name == "schedule":
            s.add_argument("--from", dest="from_", required=True, help="id of a TLC call")
            s.add_argument("--timeout-ms", type=int, default=10000)
        elif name == "trace":
            s.add_argument("--build", required=True)
            s.add_argument("--trigger", required=True)
            s.add_argument("--arg", action="append", default=[])
            s.add_argument("--runs", type=int, default=5)
            s.add_argument("--timeout", type=int, default=300)
            s.add_argument("--cpus", type=int, default=4)
            s.add_argument("--cmdline", default="")
        elif name == "conform":
            s.add_argument("--trace", required=True, help="id of a trace call")
            s.add_argument("--spec", required=True)
            s.add_argument("--cfg", required=True)
            s.add_argument("--key", action="append", default=[],
                           help="check only slices with this object key (default: all)")
            s.add_argument("--workers", type=int, default=1)
            s.add_argument("--timeout", type=int, default=600)
            s.add_argument("--heap", default="2g")
        elif name == "ledger":
            s.add_argument("id", nargs="?")
    return p


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    broker = os.environ.get("IOLAUS_BROKER")
    if broker:
        if not argv or argv[0] not in SANDBOX_COMMANDS:
            print(f"in the sandbox: iolaus {{{','.join(sorted(SANDBOX_COMMANDS))}}} ...",
                  file=sys.stderr)
            return 2
        from .agent.broker import client
        return client(broker, argv)
    args = parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
