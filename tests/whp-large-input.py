#!/usr/bin/env python3
"""Exercise real shell inputs beyond the old fixed parser/time buffers."""
import os
import subprocess
import sys
import tempfile
import shlex

bash = os.path.abspath(sys.argv[1])
env = dict(os.environ, LC_ALL="C", TZ="UTC0", HISTFILE="/dev/null")
env.pop("BASH_ENV", None)
env.pop("ENV", None)


def run(script, *options):
    p = subprocess.run(
        [bash, "--noprofile", "--norc", *options, "-c", script],
        env=env, capture_output=True, text=True, timeout=30,
    )
    assert p.returncode == 0, (p.returncode, p.stderr, script[:100])
    assert not p.stderr, p.stderr
    return p.stdout


def docs(prefix, count):
    redirects = " ".join(f"<<{prefix}{i}" for i in range(count))
    bodies = "".join(f"{prefix}-body-{i}\n{prefix}{i}\n" for i in range(count))
    return redirects, bodies


for n in (1, 16, 17, 32, 33, 64):
    redirs, bodies = docs("EOF", n)
    script = f"cat {redirs}\n{bodies}printf 'after\\n'\n"
    assert run(script) == f"EOF-body-{n - 1}\nafter\n"

# A large syntax-only command must not be limited by an arbitrary
# parser array size or by the OS descriptor count at execution.
redirs, bodies = docs("BIG", 2048)
assert run(f": {redirs}\n{bodies}", "-n") == ""

# Parsing the inner substitution grows its queue while the outer
# command still has pending here-documents, then restores that queue.
outer, outer_bodies = docs("OUT", 33)
inner, inner_bodies = docs("IN", 64)
script = (
    f"printf '%s\\n' {outer} \"$(cat {inner}\n{inner_bodies})\"\n"
    f"{outer_bodies}cat <<LAST\nlast\nLAST\n"
)
assert run(script) == "IN-body-63\nlast\n"

# Repeated eval uses the same parser, including both small and large queues.
redirs, bodies = docs("EVAL", 40)
script = f"eval 'cat {redirs}\n{bodies}'; eval 'cat <<X\nsmall\nX\n'"
assert run(script) == "EVAL-body-39\nsmall\n"

# Formatting grows for literal and conversion-heavy results; an
# epoch timestamp with UTC0 has a reproducible value.
for n in (126, 127, 128, 256, 4096, 65536):
    fmt = "x" * n + "%Y"
    assert run(f"printf '%({fmt})T' 0") == "x" * n + "1970"
fmt = "%Y" * 1000
assert run(f"printf '%({fmt})T' 0") == "1970" * 1000
assert run("printf -v result '%12.5(%Yabcdef)T' 0; printf '<%s>' \"$result\"") == "<       1970a>"
assert run("printf 'before%(%Y)Tafter' 0") == "before1970after"

# History uses the same checked formatter rather than stale stack data.
prefix = "z" * 512
with tempfile.TemporaryDirectory() as directory:
    history = os.path.join(directory, "history")
    with open(history, "w", encoding="utf-8") as f:
        f.write("#1700000000\nwhp-marker\n")
    output = run(f"HISTTIMEFORMAT='{prefix} %Y '; history -c; "
                 f"history -r {shlex.quote(history)}; history 1")
    assert prefix + " 2023 whp-marker" in output, output
print("large-input regressions passed")
