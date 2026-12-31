#!/usr/bin/env python3
"""Exercise actual Bash lookup and execution against controlled PATHs."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

bash = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory(prefix="bash-lookup-") as name:
    root = Path(name)
    a, b = root / "first path", root / "second path"
    a.mkdir()
    b.mkdir()
    def program(path, message):
        path.write_text("#!/bin/sh\nprintf '%s\\n' " + message + "\n")
        path.chmod(0o755)
    program(a / "cat", "custom-cat")
    program(b / "cat", "second-cat")
    for cmd in ("removed", "chmodded", "dirswap", "normal"):
        program(a / cmd, "first")
        program(b / cmd, "second")
    (a / "onlybad").mkdir()
    (b / "onlybad").write_text("not executable\n")
    # X_OK can succeed on a FIFO; it must not be a command.
    os.mkfifo(a / "fifo")
    (a / "fifo").chmod(0o755)
    program(b / "fifo", "regular")
    (b / "bin").mkdir()
    program(b / "bin" / "normal", "local")
    env = dict(os.environ, A=str(a), B=str(b))
    script = r'''
set -eu
PATH="$A:$B:/usr/bin:/bin"
fail() { printf '%s\n' "FAIL: $*" >&2; exit 1; }
eq() { [[ "$1" == "$2" ]] || fail "$1 != $2"; }

# Standard-path execution and description must agree and leave the normal
# PATH cache alone, both when it is populated and when it is empty.
hash cat
eq "$(command -v cat)" "$A/cat"
standard=$(command -p -v cat)
[[ "$standard" != "$A/cat" && "$standard" != "$B/cat" ]] || fail standard-description
eq "$(command -p cat /dev/null)" ""
command -p cat /dev/null
eq "$(hash -t cat)" "$A/cat"
eq "$(cat)" custom-cat
hash -r
command -p cat /dev/null
if hash -t cat >/dev/null 2>&1; then fail standard-cache; fi

# An all-results query must not duplicate the hash or list a non-PATH entry.
hash -p "$B/normal" cat
eq "$(type -aP cat | head -n 2)" "$A/cat"$'\n'"$B/cat"
eq "$(type -ap cat | head -n 2)" "$A/cat"$'\n'"$B/cat"
eq "$(PATH="$B" command -v cat)" "$B/cat"
eq "$(PATH="$B" type -aP cat)" "$B/cat"

# Explicit hash entries still work with validation disabled.
hash -p "$A/missing" deliberately_pinned
eq "$(hash -t deliberately_pinned)" "$A/missing"
eq "$(command -v deliberately_pinned)" "$A/missing"
shopt -s checkhash
if command -v deliberately_pinned; then fail stale-explicit; fi

# Validate stale entries consistently for type and command -v, as well as
# actual execution.  Exercise deletion, chmod, and replacement by directory.
hash removed chmodded dirswap
/bin/rm "$A/removed" "$A/dirswap"
/bin/chmod -x "$A/chmodded"
/bin/mkdir "$A/dirswap"
for name in removed chmodded dirswap; do
  eq "$(type -P "$name")" "$B/$name"
  eq "$(command -v "$name")" "$B/$name"
  eq "$("$name")" second
done

# A directory in an earlier PATH entry cannot hide the later file that
# supplies the correct EACCES diagnostic.  No bogus hash is installed.
shopt -u checkhash
if type -P onlybad; then fail non-executable-description; fi
if command -v onlybad; then fail non-executable-command; fi
set +e
onlybad >/dev/null 2>&1; status=$?
set -e
eq "$status" 126
if hash -t onlybad >/dev/null 2>&1; then fail failed-command-hash; fi
if type -P "$A/fifo"; then fail fifo-description; fi
eq "$(command -v fifo)" "$B/fifo"
eq "$(fifo)" regular

# Preserve valid normal cache behavior and explicit absolute file lookup.
hash normal
eq "$(hash -t normal)" "$A/normal"
eq "$(type -P "$B/normal")" "$B/normal"
eq "$(normal)" first

# A relative directory can gain or lose priority after cd. Exercise
# both automatic insertion and the hash builtin, with checkhash off.
cd "$A"
PATH="bin:$A"
normal > "$A/result"
eq "$(< "$A/result")" first
eq "$(hash -t normal)" "$A/normal"
hash -p "$A/normal" pinned
BASH_CMDS[assigned]="$A/normal"
if cd "$A/missing" 2>/dev/null; then fail unexpected-cd; fi
eq "$(hash -t normal)" "$A/normal"
cd "$B"
eq "$(type -P normal)" "bin/normal"
eq "$(normal)" local
eq "$(pinned)" first
eq "$(assigned)" first
hash normal
set +h
cd "$A"
set -h
eq "$(command -v normal)" "$A/normal"
eq "$(normal)" first

# An absolute hit before the relative directory survives cd.
PATH="$A:bin"
hash normal
eq "$(hash -t normal)" "$A/normal"
cd "$B"
eq "$(hash -t normal)" "$A/normal"

printf 'command lookup cases passed\n'
'''
    subprocess.run([bash, "--noprofile", "--norc", "-c", script],
                   env=env, check=True, timeout=20)
