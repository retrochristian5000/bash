"""Check help -m with loadable builtins and missing or unreadable help text."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
shell = Path(sys.argv[1]).resolve()
build = shell.parent
cc = shlex.split(os.environ.get("CC", "cc"))
link = ["-bundle", "-undefined", "dynamic_lookup"] if sys.platform == "darwin" else ["-shared"]
with tempfile.TemporaryDirectory() as directory:
    source = Path(directory) / "help.c"
    module = source.with_suffix(".so")
    source.write_text(r"""
#include <config.h>
#include <sys/types.h>
#include "shell.h"
#include "builtins.h"
static int sample (WORD_LIST *list) { return 0; }
static char *empty[] = { 0 };
static char *unreadable[] = { "/", 0 };
struct builtin nodoc_struct = {
  "nodoc", sample, BUILTIN_ENABLED, empty, "nodoc", 0
};
struct builtin baddoc_struct = {
  "baddoc", sample, BUILTIN_ENABLED, unreadable, "baddoc", 0
};
""")
    includes = ["-I" + str(path) for path in (build, root, root / "include", root / "lib")]
    subprocess.run(cc + ["-fPIC"] + link + includes + [str(source), "-o", str(module)],
                   check=True, timeout=30)
    script = r'''
enable -f "$1" nodoc baddoc || exit 2
help -m nodoc || exit 3
help -m baddoc nodoc && exit 4
echo survived
'''
    result = subprocess.run([shell, "--noprofile", "--norc", "-c", script, "bash", module],
                            capture_output=True, text=True, check=True, timeout=10)
    assert result.stdout.count("    nodoc - ") == 2, result.stdout
    assert result.stdout.endswith("survived\n"), result.stdout
    assert "help:" in result.stderr, result.stderr
    print("Missing help text, read failure and subsequent topics passed")
