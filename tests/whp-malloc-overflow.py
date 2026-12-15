#!/usr/bin/env python3
"""Exercise bundled malloc size guards using the actual C routines."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "lib/malloc/malloc.c").read_text(encoding="utf-8")


def routine(name):
    start = source.index("\n" + name + " (")
    start = source.rfind("\n", 0, start) + 1
    end = source.index("\n}\n", start) + len("\n}\n")
    return source[start:end]


for name in ("internal_malloc", "internal_realloc"):
    assert "malloc_request_valid (n)" in routine(name), name

fixture = r"""
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <assert.h>
#define PTR_T void *
#define MALLOC_INTERNAL 1
#define ISMEMALIGN 3
#define powerof2(x) ((((x) - 1) & (x)) == 0)
union mhead { uint64_t align[2]; struct { unsigned char alloc; uint32_t nbytes; } minfo; };
#define mh_alloc minfo.alloc
#define mh_nbytes minfo.nbytes
#define MOVERHEAD sizeof(union mhead)
#define MSLOP 4
#define MALIGN_MASK 15
#define MAXALLOC_SIZE 4294967295UL
static size_t requested;
static int calls;
static unsigned char buffer[128];
static void *internal_malloc(size_t n, const char *file, int line, int flags)
{
    (void)file; (void)line; (void)flags;
    ++calls; requested = n;
    return n <= sizeof(buffer) ? buffer : NULL;
}
""" + routine("malloc_request_valid") + routine("internal_memalign") + routine("internal_calloc") + r"""
int main(void)
{
    size_t max = MAXALLOC_SIZE - MOVERHEAD - MSLOP - MALIGN_MASK;
    assert(malloc_request_valid(0));
    assert(malloc_request_valid(64));
    assert(malloc_request_valid(max));
    errno = 0;
    assert(!malloc_request_valid(max + 1) && errno == ENOMEM);
    errno = 0;
    assert(!malloc_request_valid(SIZE_MAX) && errno == ENOMEM);
    errno = 0;
    assert(!malloc_request_valid(SIZE_MAX - 15) && errno == ENOMEM);

    errno = calls = 0;
    assert(!internal_calloc(SIZE_MAX / 2 + 1, 2, NULL, 0, 0));
    assert(errno == ENOMEM && calls == 0);
    memset(buffer, 0xff, sizeof(buffer));
    assert(internal_calloc(4, 8, NULL, 0, 0) == buffer);
    assert(calls == 1 && requested == 32);
    for (size_t i = 0; i < 32; ++i) assert(buffer[i] == 0);
    assert(internal_calloc(0, SIZE_MAX, NULL, 0, 0) == buffer);
    assert(calls == 2 && requested == 0);

    errno = calls = 0;
    assert(!internal_memalign(16, SIZE_MAX - 7, NULL, 0, 0));
    assert(errno == ENOMEM && calls == 0);
    errno = 0;
    assert(!internal_memalign(0, 16, NULL, 0, 0));
    assert(errno == EINVAL && calls == 0);
    errno = 0;
    assert(!internal_memalign(3, 16, NULL, 0, 0));
    assert(errno == EINVAL && calls == 0);
    assert(!internal_memalign(16, 256, NULL, 0, 0));
    assert(calls == 1 && requested == 272);
    return 0;
}
"""

compiler = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
if not compiler:
    raise SystemExit("A C compiler is required for the Bash malloc test")
with tempfile.TemporaryDirectory(prefix="whp-bash-malloc-") as d:
    cfile, exe = Path(d) / "test.c", Path(d) / "test"
    cfile.write_text(fixture, encoding="utf-8")
    subprocess.run([compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-fsanitize=undefined",
                    "-fno-sanitize-recover=undefined", str(cfile), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
print("WHP Bash bundled malloc size guards: passed")
