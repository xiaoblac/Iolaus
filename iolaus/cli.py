"""iolaus <command>

Host commands:   case init, agent, build, replay, ledger
In the sandbox:  build, replay, ledger (forwarded to the host)
"""

import argparse
import json
import os
import sys
from pathlib import Path

SANDBOX_COMMANDS = {"build", "replay", "ledger"}


def _run_dir(args) -> Path:
    return Path(args.run or os.environ.get("IOLAUS_RUN") or ".").resolve()


def cmd_case_init(args):
    from .case import init
    case = init(Path(args.dir), Path(args.kernel_src), Path(args.image), Path(args.image_key),
                Path(args.report_tool), args.input, args.config, Path(args.task) if args.task else None)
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
    ci.add_argument("--input", action="append", default=[], help="file copied to work/inputs/")
    ci.add_argument("--config", action="append", default=[], help="case kernel config fragment")
    ci.add_argument("--task", help="task statement (default: iolaus/agent/task.md)")
    ci.set_defaults(func=cmd_case_init)

    for name, func in (("agent", cmd_agent), ("build", cmd_build),
                       ("replay", cmd_replay), ("ledger", cmd_ledger)):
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
