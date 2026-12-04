#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Runs a command and retries it only when it died in Houdini 22's start-up crash: hython and husk sometimes segfault at
# start, in Houdini's own start-up code before any code of this project runs (docs/h22_issues.md). That is a fault of
# Houdini, not of this project: any other failure is returned as it is, at once, with the command's own exit code.
# The crash is recognised two ways, because it does not always leave the same traces:
#   - a `LM_*::lm...` frame in the output (Houdini's own signal handler printed a traceback: the GUI, husk);
#   - with -s only: exit 139 during the first CI_CRASH_SECONDS seconds, with no traceback: hython dies before Houdini's handler
#     is installed and prints nothing at all (measured 2026-11-12). -s is for a command that is hython alone: a husk or a
#     delegate that segfaults early is a real failure, and without -s it is returned as it is.
# A SIGSEGV later than that, or with a different exit code, is a real failure of the command.
# Usage: tools/ci_retry.sh [-n tries] [-w seconds] [-s] -- command [args...]
#   exit 0 the command passed (possibly at a later try)
#   exit N the command failed for another reason: the exit code of the last run
#   exit 75 every try died in that crash (a warning is printed; with CI_CRASH_STRICT=1 it is exit 1 instead, for
#          runs that must not go green without the check, such as releases)
# Environment: CI_RETRIES (default 3), CI_WAIT (seconds between tries, default 30), CI_CRASH_SECONDS (default 10),
#              CI_CRASH_STRICT.
set -uo pipefail
tries=${CI_RETRIES:-3}; wait_s=${CI_WAIT:-30}; crash_s=${CI_CRASH_SECONDS:-10}; silent=0
while [ $# -gt 0 ]; do
  case $1 in -n) tries=$2; shift 2;; -w) wait_s=$2; shift 2;; -s) silent=1; shift;; --) shift; break;; *) break;; esac
done
[ $# -gt 0 ] || { echo "usage: ci_retry.sh [-n tries] [-w seconds] [-s] -- command [args...]" >&2; exit 2; }
log=$(mktemp); trap 'rm -f "$log"' EXIT
startup_crash() {  # $1 = the run's exit code; the run's output is in $log
  grep -Eq 'LM_[A-Za-z]+::lm' "$log" && return 0
  [ "$silent" = 1 ] && [ "$1" = 139 ] && [ "$(( SECONDS - run_start ))" -le "$crash_s" ]
}
for try in $(seq 1 "$tries"); do
  run_start=$SECONDS
  "$@" 2>&1 | tee "$log"; rc=${PIPESTATUS[0]}
  [ "$rc" = 0 ] && exit 0
  startup_crash "$rc" || exit "$rc"
  echo "ci_retry: try $try of $tries died in Houdini's start-up crash (LM frames, or with -s a 139 in the first ${crash_s}s), not in this project: $*" >&2
  [ "$try" = "$tries" ] || sleep "$wait_s"
done
echo "::warning::Houdini's start-up crash hit $tries times in a row, so this check did not run: $*" >&2
[ -z "${GITHUB_STEP_SUMMARY:-}" ] || echo "- :warning: not checked, Houdini's start-up crash hit $tries times: \`$*\`" >> "$GITHUB_STEP_SUMMARY"
[ "${CI_CRASH_STRICT:-0}" != 1 ] || exit 1
exit 75
