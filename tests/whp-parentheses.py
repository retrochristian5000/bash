#!/usr/bin/env python3
"""Check the manpage continuation parser against a protected input boundary."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "support/man2html.c").read_text()
start = source.index("static char *\nskip_till_newline(")
end = source.index("\nstatic void\noutputPageHeader", start)
fixture = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
static int newline_for_fun;
""" + source[start:end] + r"""
int main(void)
{
    static const struct { const char *input; size_t offset; } cases[] = {
        {"", 0}, {"abc", 3}, {"abc\nnext", 4},
        {"\\", 1}, {"\\{", 2}, {"\\{\ncontinued", 12},
        {"\\{\n\\}\nnext", 6}, {"\\{\\{\n\\}\\}\nnext", 10},
        {"\\}abc\n", 6}, {"a\\\nb\nnext", 5}
    };
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    char *mem = mmap(NULL, page * 2, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANON, -1, 0);
    if (mem == MAP_FAILED || mprotect(mem + page, page, PROT_NONE))
        return 2;
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        size_t len = strlen(cases[i].input);
        char *input = mem + page - len - 1;
        memcpy(input, cases[i].input, len + 1);
        newline_for_fun = 1;
        char *out = skip_till_newline(input);
        if (out != input + cases[i].offset) {
            fprintf(stderr, "case %zu: got %td, expected %zu\n",
                    i, out - input, cases[i].offset);
            return 1;
        }
    }
    munmap(mem, page * 2);
    puts("10 manpage termination and continuation cases passed");
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="bash-parentheses-") as name:
    path = Path(name)
    (path / "test.c").write_text(fixture)
    subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                   ["-Wall", "-Wextra", "-Werror=parentheses",
                    str(path / "test.c"), "-o", str(path / "test")],
                   check=True)
    subprocess.run([str(path / "test")], check=True)
