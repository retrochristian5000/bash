#!/usr/bin/env python3
"""Exercise Bash's actual M4 type probes with a simulated cross target."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
command = os.environ.get("AUTOCONF") or "autoconf"
autoconf = [command] if os.path.isfile(command) else shlex.split(command)

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / "sys").mkdir()
    (work / "aclocal.m4").write_bytes((root / "aclocal.m4").read_bytes())
    for name in ("config.guess", "config.sub", "install-sh"):
        (work / name).write_bytes((root / "support" / name).read_bytes())
    macro = "host-cpu-c-abi.m4"
    (work / macro).write_bytes((root / "m4" / macro).read_bytes())
    (work / "configure.ac").write_text(r"""
AC_INIT([bash-type-test], [1])
AC_CANONICAL_HOST
AC_PROG_CC
m4_include([host-cpu-c-abi.m4])
host_cpu=$fixture_cpu
gl_HOST_CPU_C_ABI_32BIT
AC_MSG_NOTICE([fixture ABI: $HOST_CPU_C_ABI_32BIT])
AC_TYPE_LONG_LONG_INT
AC_CHECK_SIZEOF([long long])
AS_IF([test "$ac_cv_sizeof_long_long" != 8], [AC_MSG_ERROR([need 8-byte long long])])
dnl Simulate 32-bit long and 64-bit pointers without running target code.
cross_compiling=yes
CPPFLAGS="-I. $CPPFLAGS"
ac_cv_sizeof_long=4
ac_cv_sizeof_int=4
dnl An unusual field width should trigger the optional quad_t probe.
ac_cv_type_quad_t=yes
ac_includes_default='typedef struct { char bytes[[12]]; } quad_t;'
BASH_TYPE_RLIMIT
ac_cv_sizeof_char_p=8
ac_cv_type_ptrdiff_t=no
BASH_TYPE_PTRDIFF_T
ac_cv_sizeof_char_p=4
ac_cv_sizeof_double=4
ac_cv_type_bits64_t=no
BASH_TYPE_BITS64_T
AC_CONFIG_HEADERS([result.h])
AC_OUTPUT
""")
    (work / "result.h.in").write_text("#undef ptrdiff_t\n#undef bits64_t\n#undef RLIMTYPE\n")
    subprocess.run(autoconf + ["-Wall", "-Werror"], cwd=work, check=True, timeout=30)

    for cpu, abi, declaration, expected in (
        ("sh4", "yes", "struct rlimit { unsigned long long rlim_cur; };", "unsigned long long"),
        ("sh2eb", "yes", "struct rlimit { unsigned int rlim_cur; };", "unsigned long"),
        ("sh4el", "yes", "typedef unsigned long long rlim_t;", "rlim_t"),
        ("alphaev6", "no", "struct rlimit { char rlim_cur[12]; };", "quad_t"),
        ("sh1234", "unknown", "struct rlimit { int other; };", "unsigned long"),
    ):
        (work / "sys/resource.h").write_text(declaration + "\n")
        result = subprocess.run(["sh", "./configure"], cwd=work, text=True,
                                env=dict(os.environ, fixture_cpu=cpu, CONFIG_SITE="/dev/null"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
        if result.returncode:
            raise RuntimeError(result.stdout)
        assert f"fixture ABI: {abi}" in result.stdout, (cpu, result.stdout)
        lines = (work / "result.h").read_text().splitlines()
        for name, value in (("RLIMTYPE", expected), ("ptrdiff_t", "long long"),
                            ("bits64_t", "long long")):
            assert f"#define {name} {value}" in lines, (declaration, name, value, lines)
    print("CPU patterns, cross-target resource limits and long long fallbacks passed")
