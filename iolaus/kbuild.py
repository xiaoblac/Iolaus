"""Kernel builds with patches applied or reverted, built incrementally.

Cache layout ($IOLAUS_CACHE, default ~/.cache/iolaus):

    trees/<tree-key>/            copy of the case's kernel source with
                                 kernel/iolaus-sched.patch applied;
                                 key = (source path, sched patch)
    trees/<tree-key>/.iolaus/    patches applied by the last build
    outs/<tree-key>-<cfg-key>/   O= build directory; key = config fragments

A build undoes the previous build's patches, applies its own, and runs make in
the cached output directory, so only the files the patches touch are rebuilt.
The bzImage, System.map and .config are copied to records/builds/<name>/.
"""

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import REPO
from .case import Case
from .ledger import Ledger, sha256

SCHED_PATCH = REPO / "kernel" / "iolaus-sched.patch"
REPLAY_CONFIG = REPO / "kernel" / "configs" / "replay.config"


def cache_root() -> Path:
    return Path(os.environ.get("IOLAUS_CACHE", Path.home() / ".cache" / "iolaus"))


def _key(*parts: bytes) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(hashlib.sha256(p).digest())
    return h.hexdigest()[:12]


def _patch(tree: Path, patch: Path, reverse: bool, log) -> None:
    args = ["patch", "-p1", "-f", "-s", "--no-backup-if-mismatch"] + (["-R"] if reverse else [])
    with open(patch, "rb") as f:
        dry = subprocess.run(args + ["--dry-run"], cwd=tree, stdin=f,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if dry.returncode:
        raise BuildError(f"{'reverting' if reverse else 'applying'} {patch.name} failed:\n"
                         + dry.stdout.decode(errors="replace"))
    with open(patch, "rb") as f:
        subprocess.run(args, cwd=tree, stdin=f, check=True, stdout=log, stderr=log)


class BuildError(Exception):
    pass


def _tree(case: Case, log) -> Path:
    key = _key(str(case.kernel_src).encode(), SCHED_PATCH.read_bytes())
    tree = cache_root() / "trees" / key
    if not (tree / ".iolaus" / "base.ok").exists():
        if tree.exists():
            shutil.rmtree(tree)
        tree.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "-a", "--reflink=auto", f"{case.kernel_src}/.", str(tree)],
                       check=True)
        _patch(tree, SCHED_PATCH, False, log)
        (tree / ".iolaus").mkdir()
        (tree / ".iolaus" / "applied.json").write_text("[]")
        (tree / ".iolaus" / "base.ok").write_text(str(case.kernel_src) + "\n")
    return tree


def _reset(tree: Path, log) -> None:
    state = tree / ".iolaus"
    applied = json.loads((state / "applied.json").read_text())
    for p in reversed(applied):
        _patch(tree, state / p["file"], not p["revert"], log)
        (state / p["file"]).unlink()
    (state / "applied.json").write_text("[]")


def _config_check(fragments: list, config: Path) -> list:
    """Options requested by a fragment that the final .config does not have."""
    final = {}
    for line in config.read_text().splitlines():
        if line.startswith("CONFIG_"):
            k, _, v = line.partition("=")
            final[k] = v
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            final[line[2:-len(" is not set")]] = "n"
    missing = []
    for frag in fragments:
        for line in frag.read_text().splitlines():
            if line.startswith("CONFIG_"):
                k, _, v = line.partition("=")
            elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
                k, v = line[2:-len(" is not set")], "n"
            else:
                continue
            if final.get(k, "n") != v:
                missing.append(f"{k}={v} (got {final.get(k, 'n')})")
    return missing


def build(run: Path, name: str, patches: list, reverts: list, configs: list,
          jobs: int, llvm: str | None) -> dict:
    case = Case(run)
    out_dir = case.records / "builds" / name
    if out_dir.exists():
        raise SystemExit(f"build {name} exists in records; pick a new name")
    out_dir.mkdir(parents=True)
    (out_dir / "patches").mkdir()
    series = [(Path(p), False) for p in patches] + [(Path(p), True) for p in reverts]
    for i, (p, rev) in enumerate(series):
        shutil.copy(p, out_dir / "patches" / f"{i:02d}-{'revert' if rev else 'apply'}-{p.name}")

    fragments = [REPLAY_CONFIG] + case.configs + [Path(c) for c in configs]
    for i, c in enumerate(fragments):
        shutil.copy(c, out_dir / f"config-{i:02d}-{c.name}")

    ledger = Ledger(case.run)
    inputs = {f"patch:{p.name}" if not rev else f"revert:{p.name}": p for p, rev in series}
    inputs.update({f"config:{c.name}": c for c in fragments})
    rid = ledger.start("build", {"name": name, "patches": [str(p) for p in patches],
                                 "reverts": [str(p) for p in reverts], "jobs": jobs,
                                 "llvm": llvm}, inputs)
    log_path = out_dir / "build.log"
    result = {"name": name, "log": str(log_path)}
    try:
        with open(log_path, "wb") as log:
            tree = _tree(case, log)
            cfg_key = _key(*(c.read_bytes() for c in fragments), (llvm or "").encode())
            obj = cache_root() / "outs" / f"{tree.name}-{cfg_key}"
            make = ["nice", "make", f"-j{jobs}", f"O={obj}"] + ([f"LLVM={llvm}"] if llvm else [])
            with open(tree.parent / f"{tree.name}.lock", "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                _reset(tree, log)
                state = tree / ".iolaus"
                applied = []
                for i, (p, rev) in enumerate(series):
                    kept = f"{i:02d}-{p.name}"
                    shutil.copy(p, state / kept)
                    _patch(tree, state / kept, rev, log)
                    applied.append({"file": kept, "revert": rev})
                    (state / "applied.json").write_text(json.dumps(applied))
                if not (obj / ".config").exists():
                    obj.mkdir(parents=True, exist_ok=True)
                    subprocess.run(make + ["defconfig"], cwd=tree, check=True, stdout=log, stderr=log)
                    subprocess.run(["scripts/kconfig/merge_config.sh", "-m", "-O", str(obj),
                                    str(obj / ".config")] + [str(c) for c in fragments],
                                   cwd=tree, check=True, stdout=log, stderr=log)
                    subprocess.run(make + ["olddefconfig"], cwd=tree, check=True, stdout=log, stderr=log)
                r = subprocess.run(make + ["bzImage"], cwd=tree, stdout=log, stderr=log)
                if r.returncode:
                    raise BuildError(f"make failed (exit {r.returncode}); see {log_path}")
                for f in ("arch/x86/boot/bzImage", "System.map", ".config"):
                    shutil.copy(obj / f, out_dir / Path(f).name)
        result.update(bzImage=str(out_dir / "bzImage"),
                      bzImage_sha256=sha256(out_dir / "bzImage"),
                      config_missing=_config_check(fragments, out_dir / ".config"))
        ledger.end(rid, "ok", result)
    except (BuildError, subprocess.CalledProcessError) as e:
        result["error"] = str(e)
        ledger.end(rid, "failed", result)
    result["id"] = rid
    return result
