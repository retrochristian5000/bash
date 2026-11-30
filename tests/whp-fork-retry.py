#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the signal mask in the actual make_child retry block, without
exhausting the host's process table. Requires a POSIX C compiler."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ForkRetryTests(unittest.TestCase):
    def test_retry_preserves_blocked_signals(self):
        source = (ROOT / "jobs.c").read_text()
        start = source.index("  while ((pid = fork ())")
        end = source.index("  fork_errno = errno;", start)
        retry = source[start:end]
        program = r"""
#include <assert.h>
#include <errno.h>
#include <signal.h>
#include <sys/types.h>
#include <unistd.h>
#define FORKSLEEP_MAX 16
static int calls, interrupt_state, interrupted;
static pid_t fake_fork(void) {
    sigset_t current;
    assert(sigprocmask(SIG_BLOCK, NULL, &current) == 0);
    assert(sigismember(&current, SIGUSR1) == 1);
    assert(sigismember(&current, SIGCHLD) == 1);
    assert(sigismember(&current, SIGINT) == 1);
    assert(sigismember(&current, SIGTERM) == 1);
    if (++calls == 1) { errno = EAGAIN; return -1; }
    return 123;
}
static void waitchld(int pid, int block) { errno = ECHILD; }
static void sys_error(const char *message) { errno = EIO; }
static unsigned int fake_sleep(unsigned int seconds) {
    errno = EINTR;
    return interrupted ? 1 : 0;
}
#define fork fake_fork
#define sleep fake_sleep
static void run(int stop) {
    sigset_t set, original, oset_copy;
    unsigned int forksleep = 1;
    pid_t pid;
    calls = 0;
    interrupted = stop;
    sigemptyset(&original);
    sigaddset(&original, SIGUSR1);
    assert(sigprocmask(SIG_SETMASK, &original, NULL) == 0);
    oset_copy = original;
    sigaddset(&oset_copy, SIGTERM);
    sigemptyset(&set);
    sigaddset(&set, SIGCHLD);
    sigaddset(&set, SIGINT);
    sigaddset(&set, SIGTERM);
    assert(sigprocmask(SIG_BLOCK, &set, NULL) == 0);
""" + retry + r"""
    if (stop) {
        assert(pid == -1 && errno == EAGAIN && calls == 1);
    } else {
        assert(pid == 123 && calls == 2);
    }
    assert(sigprocmask(SIG_SETMASK, &original, NULL) == 0);
}
int main(void) { run(0); run(1); return 0; }
"""
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / "retry.c"
            exe = Path(tmp) / "retry"
            c.write_text(program)
            subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                           [str(c), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)

    def test_both_backends_preserve_fork_errno(self):
        for name in ("jobs.c", "nojobs.c"):
            with self.subTest(backend=name):
                source = (ROOT / name).read_text()
                start = source.index("make_child (char *command, int flags)")
                end = source.index("return (pid);", start)
                body = source[start:end]
                self.assertLess(body.index("fork_errno = errno;"),
                                body.index("if (pid != 0)"))
                self.assertIn('errno = fork_errno;\n      sys_error ("fork");',
                              body)


if __name__ == "__main__":
    unittest.main()
