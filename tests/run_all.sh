#!/usr/bin/env bash
# Runs every tests/scenes/*/ scene and the live-edit tests for one Houdini version.
# Usage: run_all.sh [HFS=/opt/hfs21.0] [--quick]
# --quick runs only the scenes listed in tests/ci_quick.txt and leaves the live-edit scenarios to tests/run_live.sh (pull requests in CI).
# A run that dies in Houdini 22's start-up crash (LM frames, or a silent 139 of hython at start, docs/h22_issues.md) is retried up to three times by
# tools/ci_retry.sh; if every try dies there the scene is reported as CRASH, not FAIL, and does not make the script fail
# (CI_CRASH_STRICT=1 makes it fail). A tree with no build/hou-<TAG> (a fresh worktree) reports the live scenarios as SKIP.
# One version at a time: every render uses all cores, and variant renders share tests/out/<scene>.
# GPU: the M08_gpu_* scenes skip themselves without a GPU; CYCLES_TEST_GPU=0 skips them anyway, =1 fails without one.
# CYCLES_DEVICE=optix (or cuda, gpu) runs every scene on that device; some checks expect the CPU, see docs/gpu.md.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); HFS=${1:-/opt/hfs21.0}; quick=0; [ "${2:-}" = --quick ] && quick=1; fail=0; lic=0; skip=0
RETRY=$ROOT/tools/ci_retry.sh
# run <label> <command...>: PASS, FAIL, CRASH (every try died in Houdini's start-up crash, not a failure of the project) or SKIP
# (the command could not run in this tree at all: exit 77 from run_live.sh when build/hou-<TAG> is missing)
run() { local label=$1; shift; "$RETRY" -- "$@" >"$ERR" 2>&1; case $? in
  0) echo "PASS $label";;
  75) echo "CRASH $label"; lic=$((lic+1));;
  77) echo "SKIP $label: $(head -n 1 "$ERR")"; skip=$((skip+1));;
  *) echo "FAIL $label"; tail -n 12 "$ERR" | sed 's/^/     /'; fail=1;; esac; }
ERR=$ROOT/tests/out.$(basename "$HFS" .0).err
for d in "$ROOT"/tests/scenes/*/; do
  [ -d "$d" ] || continue
  n=$(basename "$d")
  [ "$quick" = 0 ] || grep -qx "$n" "$ROOT/tests/ci_quick.txt" || continue
  run "$n" "$ROOT/tests/run_test.sh" "$n" "$HFS"
done
[ "$quick" = 0 ] || { [ "$lic" = 0 ] || echo "$lic checks not run: Houdini crashed at start"; rm -f "$ERR"; exit $fail; }
# One process per scenario: a crash must not hide the scenarios after it
for n in $(sed -n '/^@scenario/{n;s/^def \(.*\)(.*/\1/p}' "$ROOT/tests/live/live.py"); do
  run "live $n" "$ROOT/tests/run_live.sh" "$HFS" "$n"
done
[ "$lic" = 0 ] || echo "$lic checks not run: Houdini crashed at start (retried)"
[ "$skip" = 0 ] || echo "$skip live checks not run: this tree has no build/hou-$(basename "$HFS" .0) (build it with tools/build.sh $HFS)"
rm -f "$ERR"; exit $fail
