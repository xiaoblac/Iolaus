"""Forward the agent's tool calls out of its sandbox.

Builds and VMs run on the host. Inside the sandbox, `iolaus <command>` sends
its argv and working directory over a Unix socket; the broker maps /work and
/records to the run's directories, runs the command on the host with --run set
to this run, and streams the output back. Only the tool commands are
accepted (build, replay, tlc, schedule, trace, conform, ledger, verdict), and
every absolute path must be under /work or /records.
"""

import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

from .. import REPO

ALLOWED = {"build", "replay", "tlc", "schedule", "trace", "conform", "ledger", "verdict"}
FORBIDDEN_OPTS = {"--run"}
SANDBOX = {"/work": "work", "/records": "records"}


class _Mapper:
    def __init__(self, run: Path):
        self.to_host = {k: str(run / v) for k, v in SANDBOX.items()}

    def path(self, p: str) -> str:
        for k, v in self.to_host.items():
            if p == k or p.startswith(k + "/"):
                return v + p[len(k):]
        raise ValueError(f"path outside /work and /records: {p}")

    def arg(self, a: str) -> str:
        if a.startswith("/"):
            return self.path(a)
        if a.startswith("--") and "=" in a:
            k, _, v = a.partition("=")
            return f"{k}={self.arg(v)}"
        return a

    def back(self, text: str) -> str:
        for k, v in self.to_host.items():
            text = text.replace(v, k)
        return text


def serve(run: Path, sock: Path) -> socketserver.BaseServer:
    mapper = _Mapper(run)

    class Handler(socketserver.StreamRequestHandler):
        def send(self, obj):
            self.wfile.write((json.dumps(obj) + "\n").encode())
            self.wfile.flush()

        def handle(self):
            req = json.loads(self.rfile.readline())
            argv = req["argv"]
            try:
                if not argv or argv[0] not in ALLOWED:
                    raise ValueError(f"commands available in the sandbox: {', '.join(sorted(ALLOWED))}")
                if any(a.split("=")[0] in FORBIDDEN_OPTS for a in argv):
                    raise ValueError("--run is set by the sandbox")
                cwd = mapper.path(req["cwd"])
                args = [argv[0], "--run", str(run)] + [mapper.arg(a) for a in argv[1:]]
            except ValueError as e:
                self.send({"o": f"iolaus: {e}\n"})
                self.send({"rc": 2})
                return
            connected = True
            with subprocess.Popen([sys.executable, "-m", "iolaus.cli"] + args, cwd=cwd,
                                  env=dict(os.environ, PYTHONPATH=str(REPO)),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
                # If the client goes away, keep reading so the call is not
                # blocked on a full pipe: it still finishes and is recorded.
                for line in p.stdout:
                    if connected:
                        try:
                            self.send({"o": mapper.back(line.decode(errors="replace"))})
                        except (BrokenPipeError, ConnectionResetError):
                            connected = False
                rc = p.wait()
            if connected:
                try:
                    self.send({"rc": rc})
                except (BrokenPipeError, ConnectionResetError):
                    pass

    if sock.exists():
        sock.unlink()
    server = socketserver.ThreadingUnixStreamServer(str(sock), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def client(path: str, argv: list) -> int:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    s.sendall((json.dumps({"argv": argv, "cwd": os.getcwd()}) + "\n").encode())
    rc = 1
    for line in s.makefile("r"):
        msg = json.loads(line)
        if "o" in msg:
            sys.stdout.write(msg["o"])
            sys.stdout.flush()
        else:
            rc = msg["rc"]
    return rc
