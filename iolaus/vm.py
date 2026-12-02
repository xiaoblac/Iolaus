"""A QEMU guest booted from a build's bzImage, reached over ssh.

The disk image is opened with -snapshot, so it is never modified. The serial
console is written to a file for the oracle.
"""

import socket
import subprocess
import time
from pathlib import Path

CMDLINE = ("root=/dev/sda rw console=ttyS0 earlyprintk=serial net.ifnames=0 "
           "kasan_multi_shot")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class VM:
    def __init__(self, kernel: Path, image: Path, key: Path, console: Path,
                 cpus: int = 4, mem: int = 2048, cmdline: str = ""):
        self.kernel, self.image, self.key, self.console = kernel, image, key, console
        self.cpus, self.mem = cpus, mem
        self.cmdline = f"{CMDLINE} {cmdline}".strip()
        self.port = _free_port()
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            ["qemu-system-x86_64", "-m", str(self.mem), "-smp", str(self.cpus),
             "-enable-kvm", "-cpu", "host",
             "-kernel", str(self.kernel), "-append", self.cmdline,
             "-drive", f"file={self.image},format=raw,index=0,media=disk",
             "-snapshot",
             "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{self.port}-:22",
             "-device", "e1000,netdev=n0",
             "-display", "none", "-monitor", "none",
             "-serial", f"file:{self.console}", "-no-reboot"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return self

    def __exit__(self, *exc):
        self.proc.kill()
        self.proc.wait()

    def _ssh_opts(self) -> list:
        return ["-i", str(self.key), "-o", "StrictHostKeyChecking=no",
                "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]

    def wait_ssh(self, timeout: int = 300) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("qemu exited: " + self.proc.stderr.read().decode(errors="replace"))
            if self.run("true", timeout=20).returncode == 0:
                return
            time.sleep(3)
        raise TimeoutError(f"no ssh after {timeout}s; see {self.console}")

    def run(self, cmd: str, timeout: int) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(["ssh", "-p", str(self.port)] + self._ssh_opts()
                                  + ["root@127.0.0.1", cmd],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=timeout)
        except subprocess.TimeoutExpired as e:
            return subprocess.CompletedProcess(e.cmd, 124, e.stdout or b"", e.stderr or b"")

    def put(self, local: Path, remote: str) -> None:
        subprocess.run(["scp", "-P", str(self.port)] + self._ssh_opts()
                       + [str(local), f"root@127.0.0.1:{remote}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       timeout=120)
