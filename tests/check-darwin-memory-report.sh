# Opt-in test for the Darwin Objective-C memory-report executable.
# Run after configuring Bash and invoking make darwin-memory-report:
#   /bin/sh /path/to/tests/check-darwin-memory-report.sh ./darwin-memory-report
set -eu
report=${1:-./darwin-memory-report}
if test "$(uname -s)" != Darwin; then
  exit 77
fi
json=$("$report" "$$")
for key in pid resident_bytes physical_footprint_bytes host_memory_bytes; do
  value=$(printf '%s' "$json" | plutil -extract "$key" raw -o - -)
  case "$value" in
    ''|*[!0-9]*) echo "invalid memory report field: $key" >&2; exit 1 ;;
  esac
  test "$value" -gt 0
  if test "$key" = pid; then
    test "$value" = "$$"
  fi
done
for invalid in 0 -1 invalid 999999999999999999999; do
  if "$report" "$invalid" >/dev/null 2>&1; then
    echo "invalid PID was accepted: $invalid" >&2
    exit 1
  fi
done
printf '%s\n' 'Darwin memory report: verified'
