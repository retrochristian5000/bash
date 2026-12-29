#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused executable lookup and Mach-O/script fallback regressions."""
import errno
import os
from pathlib import Path
import platform
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASH = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None
MAGICS = (
    "feedface", "cefaedfe", "feedfacf", "cffaedfe",
    "cafebabe", "bebafeca", "cafebabf", "bfbafeca",
)


class ExecPortability(unittest.TestCase):
    def test_effective_access_without_eaccess(self):
        # Build the real file_status() under a Darwin-like feature set.
        # Model an ACL denying execute despite executable mode bits, then
        # granting execute despite the traditional owner bit being absent.
        source = (ROOT / "findcmd.c").read_text()
        start = source.index("int\nfile_status (")
        end = source.index("\n/* Return non-zero if FILE exists", start)
        function = source[start:end]
        program = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#define HAVE_FACCESSAT 1
#define FS_EXISTS 1
#define FS_DIRECTORY 2
#define FS_EXECABLE 4
#define FS_READABLE 8
#define S_IXUGO (S_IXUSR | S_IXGRP | S_IXOTH)
static struct { uid_t euid; } current_user = {1000};
static int mock_group_member(gid_t gid) { return 0; }
static int ignored, allowed, modebits, calls;
static int exec_name_should_ignore(const char *name) { return ignored; }
static int mock_stat(const char *name, struct stat *st) {
    st->st_mode = S_IFREG | modebits;
    st->st_uid = 1000;
    st->st_gid = 1000;
    return 0;
}
static int mock_faccessat(int fd, const char *path, int mode, int flags) {
    assert(fd == AT_FDCWD && flags == AT_EACCESS);
    ++calls;
    if (mode == R_OK || (mode == X_OK && allowed))
        return 0;
    errno = EACCES;
    return -1;
}
#define group_member mock_group_member
#define stat(name, info) mock_stat(name, info)
#define faccessat mock_faccessat
""" + function + r"""
int main(void) {
    modebits = 0755; allowed = 0; calls = 0;
    assert(file_status("denied") == (FS_EXISTS | FS_READABLE));
    assert(calls == 2);
    modebits = 0600; allowed = 1; calls = 0;
    assert(file_status("allowed") == (FS_EXISTS | FS_READABLE | FS_EXECABLE));
    assert(calls == 2);
    ignored = 1; calls = 0;
    assert(file_status("ignored") == (FS_EXISTS | FS_READABLE));
    assert(calls == 1);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            c = Path(directory) / "lookup.c"
            exe = Path(directory) / "lookup"
            c.write_text(program)
            subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                           [str(c), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)

    @unittest.skipUnless(BASH, "pass the built Bash executable")
    def test_mach_o_never_interpreted_as_script(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate"
            for magic in MAGICS:
                path.write_bytes(bytes.fromhex(magic) + b'\nprintf "wrong fallback\\n"\n')
                path.chmod(0o755)
                for args in (["-c", '"$1"', "bash", str(path)],
                             ["-c", 'exec "$1"', "bash", str(path)],
                             [str(path)]):
                    with self.subTest(magic=magic, args=args):
                        result = subprocess.run([str(BASH), *args], capture_output=True,
                                                timeout=10)
                        self.assertEqual(result.returncode, 126, result.stderr)
                        self.assertEqual(result.stdout, b"")
            for payload, expected in (
                (b'printf "text fallback\\n"\n', b"text fallback\n"),
                (b'#!/bin/sh\nprintf "shebang\\n"\n', b"shebang\n"),
                (b"", b""),
            ):
                path.write_bytes(payload)
                result = subprocess.run([str(BASH), "-c", 'exec "$1"', "bash", str(path)],
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)

    @unittest.skipUnless(BASH, "pass the built Bash executable")
    def test_unterminated_shebang_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "script"
            interpreter = str(Path(directory) / "missing-interpreter-Z")
            for suffix in ("", "\n", "\r\n"):
                path.write_text("#!" + interpreter + suffix)
                path.chmod(0o755)
                # Some kernels reject an unterminated shebang with ENOEXEC
                # rather than diagnosing the missing interpreter. Only test
                # the diagnostic path when the kernel reports a lookup error.
                try:
                    subprocess.run([str(path)], capture_output=True, timeout=10)
                except OSError as exc:
                    if exc.errno == errno.ENOEXEC and not suffix:
                        continue
                result = subprocess.run(
                    [str(BASH), "-c", 'exec "$1"', "bash", str(path)],
                    capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 126, result.stderr)
                self.assertIn(interpreter.encode(), result.stderr)

    @unittest.skipUnless(BASH and platform.system() == "Darwin",
                         "requires native Darwin ACLs and a built Bash")
    def test_darwin_acl_path_search(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            denied, allowed = first / "probe", second / "probe"
            denied.write_text("#!/bin/sh\nprintf denied")
            allowed.write_text("#!/bin/sh\nprintf allowed")
            for p in (denied, allowed):
                p.chmod(0o755)
            user = subprocess.check_output(["/usr/bin/id", "-un"], text=True).strip()
            subprocess.run(["/bin/chmod", "+a", f"user:{user} deny execute", str(denied)],
                           check=True)
            self.assertTrue(denied.stat().st_mode & stat.S_IXUSR)
            self.assertFalse(os.access(denied, os.X_OK))
            env = dict(os.environ, PATH=f"{first}:{second}")
            result = subprocess.run(
                [str(BASH), "--noprofile", "--norc", "-c", "command -v probe; exec probe"],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f"{allowed}\nallowed")


if __name__ == "__main__":
    unittest.main()
