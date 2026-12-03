#!/usr/bin/env bash
# End-to-end smoke test of build + replay on a real kernel.
#
# Usage: tests/smoke/run.sh RUN_DIR KERNEL_SRC IMAGE IMAGE_KEY REPORT_TOOL TLA2TOOLS
#
# KERNEL_SRC is a v6.14 tree (debug.patch targets kernel/sys.c of v6.14).
# Expected: schedule_completed=true, events.txt shows the steps passing in the
# order of schedule.json (thread A waits at user:a and, spinning inside RCU,
# at smoke:getppid-rcu), and the reports include a KASAN use-after-free and a
# memory leak, both in getppid (titles as syzkaller writes them).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
IOLAUS=$HERE/../../bin/iolaus
RUN=$1
"$IOLAUS" case init "$RUN" --kernel-src "$2" --image "$3" --image-key "$4" --report-tool "$5" \
    --tla2tools "$6"
"$IOLAUS" build --run "$RUN" --name smoke --patch "$HERE/debug.patch"
"$IOLAUS" replay --run "$RUN" --build smoke --trigger "$HERE/trigger.c" \
    --schedule "$HERE/schedule.json" --kmemleak
"$IOLAUS" ledger --run "$RUN"
