#!/usr/bin/env bash
# End-to-end smoke test of build + replay on a real kernel.
#
# Usage: tests/smoke/run.sh RUN_DIR KERNEL_SRC IMAGE IMAGE_KEY REPORT_TOOL TLA2TOOLS
#
# KERNEL_SRC is a v6.14 tree (debug.patch targets kernel/sys.c of v6.14).
# Expected:
# - replay: schedule_completed=true, events.txt shows the steps passing in the
#   order of schedule.json (thread A waits at user:a and, spinning inside RCU,
#   at smoke:getppid-rcu), and the reports include a KASAN use-after-free in
#   getppid (and usually a memory leak in getppid: kmemleak can miss it when a
#   stale copy of the pointer is still in scanned memory);
# - trace + conform: Smoke_ok.cfg accepts every slice; Smoke_wrong.cfg, which
#   swaps thread A's two getppid points, rejects them.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
IOLAUS=$HERE/../../bin/iolaus
RUN=$1
"$IOLAUS" case init "$RUN" --kernel-src "$2" --image "$3" --image-key "$4" --report-tool "$5" \
    --tla2tools "$6"
"$IOLAUS" build --run "$RUN" --name smoke --patch "$HERE/debug.patch"
"$IOLAUS" replay --run "$RUN" --build smoke --trigger "$HERE/trigger.c" \
    --schedule "$HERE/schedule.json" --kmemleak
"$IOLAUS" trace --run "$RUN" --build smoke --trigger "$HERE/trigger.c" --runs 3
TRACE=$("$IOLAUS" ledger --run "$RUN" | awk '/^trace-/ {id = $1} END {print id}')
for c in ok wrong; do
    "$IOLAUS" conform --run "$RUN" --trace "$TRACE" --spec "$HERE/Smoke.tla" \
        --cfg "$HERE/Smoke_$c.cfg"
done
"$IOLAUS" ledger --run "$RUN"
