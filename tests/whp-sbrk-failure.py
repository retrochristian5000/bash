#!/usr/bin/env python3
"""Exercise the actual allocator heap routines with a fault-injected sbrk."""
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


assert "released = lesscore (nunits);" in source
assert "if (released)\n\t    goto free_return;" in source
fixture = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <signal.h>
#include <string.h>
#define NBUCKETS 28
#define MALIGN_MASK 15
#define MALLOC_PAGESIZE_MIN 1024
#define PREPOP_SIZE 64
#define PREPOP_BIN 1
#define ISFREE 1
#define SPLIT_MIN 1
#define COMBINE_MIN 1
#define COMBINE_MAX (pagebucket - 1)
#define MALLOC_STATS 1
union mhead { struct { char mh_alloc, mh_index; } info; uint64_t align[2]; };
#define mh_alloc info.mh_alloc
#define mh_index info.mh_index
#define CHAIN(p) (*(union mhead **)((char *)(p) + sizeof(char *)))
#define binsize(i) (32UL << (i))
static union mhead *nextf[NBUCKETS];
static char busy[NBUCKETS];
static int pagesz, pagebucket, malloc_mmap_threshold = -1;
static char *memtop;
static struct {
    long nsbrk, tsbrk, nlesscore[NBUCKETS], nmorecore[NBUCKETS];
} _mstats;
static _Alignas(4096) char arena[65536];
static char *actual = arena + 64;
static int fail_query, fail_grow, fail_shrink, shrink_calls, signals_blocked;
static int getpagesize(void) { return 4096; }
static void *sbrk(long delta)
{
    char *old = actual;
    if (delta < 0) ++shrink_calls;
    if ((!delta && fail_query) || (delta > 0 && fail_grow) ||
        (delta < 0 && fail_shrink)) {
        errno = ENOMEM;
        return (void *)-1;
    }
    assert(delta >= arena - actual && delta <= arena + sizeof(arena) - actual);
    actual += delta;
    return old;
}
static void _malloc_block_signals(sigset_t *set, sigset_t *oset)
{ (void)set; (void)oset; ++signals_blocked; }
static void _malloc_unblock_signals(sigset_t *set, sigset_t *oset)
{ (void)set; (void)oset; --signals_blocked; }
static void bsplit(int n) { (void)n; }
static void bcoalesce(int n) { (void)n; }
""" + routine("lesscore") + routine("morecore") + routine("pagealign") + r"""
int main(void)
{
    fail_query = 1;
    assert(pagealign() == -1 && pagesz == 0 && memtop == NULL);
    assert(_mstats.nsbrk == 0 && nextf[PREPOP_BIN] == NULL);
    fail_query = 0; fail_grow = 1;
    assert(pagealign() == -1 && pagesz == 0 && memtop == NULL);
    assert(_mstats.nsbrk == 0 && actual == arena + 64);
    fail_grow = 0;
    assert(pagealign() == 0 && pagesz == 4096 && memtop == arena + 4096);
    assert(nextf[PREPOP_BIN] != NULL && _mstats.tsbrk == 4032);

    const int bucket = 8;
    char *oldtop = memtop;
    fail_grow = 1;
    morecore(bucket);
    assert(memtop == oldtop && nextf[bucket] == NULL);
    assert(_mstats.nsbrk == 1 && _mstats.tsbrk == 4032);
    fail_grow = 0;
    morecore(bucket);
    assert(memtop == oldtop + 8192 && actual == memtop && nextf[bucket]);
    assert(_mstats.nsbrk == 2 && _mstats.tsbrk == 12224);

    oldtop = memtop;
    fail_shrink = 1;
    assert(lesscore(bucket) == 0 && memtop == oldtop && actual == oldtop);
    assert(_mstats.nlesscore[bucket] == 0 && _mstats.nsbrk == 2);
    fail_shrink = 0; fail_query = 1;
    assert(lesscore(bucket) == 0 && shrink_calls == 1);
    fail_query = 0; actual += 4096;
    assert(lesscore(bucket) == 0 && shrink_calls == 1 && memtop == oldtop);
    actual = oldtop;
    assert(lesscore(bucket) == 1 && memtop == oldtop - 8192);
    assert(actual == memtop && _mstats.nlesscore[bucket] == 1);
    assert(_mstats.nsbrk == 3 && _mstats.tsbrk == 4032);
    assert(signals_blocked == 0);
    return 0;
}
"""

compiler = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
if not compiler:
    raise SystemExit("A C compiler is required for the Bash sbrk test")
with tempfile.TemporaryDirectory(prefix="whp-bash-sbrk-") as d:
    cfile, exe = Path(d) / "test.c", Path(d) / "test"
    cfile.write_text(fixture, encoding="utf-8")
    subprocess.run([compiler, "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                    "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-sign-compare",
                    "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                    str(cfile), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("WHP Bash sbrk heap failure recovery: passed")
