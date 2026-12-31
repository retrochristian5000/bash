#!/usr/bin/env python3
"""Exercise the Bash configure ARM64e contract and thin Mach-O validator."""
import os
from pathlib import Path
import platform
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "support/whp-arm64e-macho.sh"


class Arm64eABI(unittest.TestCase):
    def test_header_capability_and_file_type(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mach.o"
            for capability in range(256):
                for kind, filetype in (("object", 1), ("executable", 2), ("dylib", 6)):
                    path.write_bytes(struct.pack("<IIII", 0xFEEDFACF,
                                                 0x0100000C,
                                                 capability << 24 | 2,
                                                 filetype))
                    self.assertEqual(subprocess.run(
                        ["sh", CHECK, path, kind], check=False).returncode, 0)
            for header in (
                b"", b"\xcf\xfa\xed\xfe",
                struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 0, 1),
                struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 1, 1),
                struct.pack("<IIII", 0xFEEDFACF, 0x01000007, 2, 1),
                struct.pack(">IIII", 0xFEEDFACF, 0x0100000C, 2, 1),
                struct.pack(">IIII", 0xCAFEBABE, 1, 0x0100000C, 2),
                struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 0x102, 1),
                struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 2, 2),
            ):
                path.write_bytes(header)
                self.assertNotEqual(subprocess.run(
                    ["sh", CHECK, path, "object"], check=False).returncode, 0)

    def test_darwin_guess_preserves_explicit_uname_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            uname = Path(directory) / "uname"
            uname.write_text("""#!/bin/sh
case "$1" in
  -m) echo "$WHP_TEST_CPU" ;;
  -s) echo Darwin ;;
  -r) echo 24.0.0 ;;
  -v) echo "Darwin Kernel" ;;
  -p) echo arm ;;
esac
""")
            uname.chmod(0o755)
            for cpu, expected in (("arm64", "aarch64"), ("arm64e", "arm64e")):
                env = dict(os.environ, WHP_TEST_CPU=cpu,
                           PATH=f"{directory}:{os.environ['PATH']}")
                guess = subprocess.check_output(
                    ["sh", ROOT / "support/config.guess"], env=env, text=True
                ).strip()
                self.assertEqual(guess, f"{expected}-apple-darwin24.0.0")

    def test_explicit_arm64e_rejects_wrong_compiler(self):
        with tempfile.TemporaryDirectory() as directory:
            native = subprocess.check_output(
                ["sh", ROOT / "support/config.guess"], text=True).strip()
            env = dict(os.environ, CC="cc")
            if platform.system() == "Darwin":
                env.update(CC="clang", CFLAGS="-arch arm64",
                           LDFLAGS="-arch arm64")
            result = subprocess.run(
                ["sh", ROOT / "configure", f"--build={native}",
                 "--host=arm64e-apple-darwin", "--disable-nls",
                 "--without-bash-malloc"], cwd=directory, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("arm64e host requires an Apple arm64e compiler",
                          result.stdout)


    @unittest.skipUnless(platform.system() == "Linux",
                         "portable compiler handoff fixture")
    def test_object_only_link_rejects_a_downgraded_slice(self):
        # Delegate normal configure probes to the real native compiler.
        # Only emulate the Mach-O object and link output at the ABI check;
        # this exercises configure's actual command routing, not Apple codegen.
        with tempfile.TemporaryDirectory() as directory:
            wrapper = Path(directory) / "cc-wrapper"
            wrapper.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
import struct
import sys

args = sys.argv[1:]
source = Path("conftest.c")
obj = Path("conftest.o")
if "-c" in args and source.exists() and "compiler does not select Apple arm64e" in source.read_text():
    obj.write_bytes(struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 2, 1))
    sys.exit(0)
if "conftest.o" in args and obj.exists() and obj.read_bytes()[:4] == b"\\xcf\\xfa\\xed\\xfe":
    assert "-DWHP_COMPILE_ONLY=1" not in args
    Path(args[args.index("-o") + 1]).write_bytes(
        struct.pack("<IIII", 0xFEEDFACF, 0x0100000C, 0, 2))
    sys.exit(0)
os.execvp("cc", ["cc", *args])
""")
            wrapper.chmod(0o755)
            native = subprocess.check_output(
                ["sh", ROOT / "support/config.guess"], text=True).strip()
            env = dict(os.environ, CC=str(wrapper),
                       CFLAGS="-DWHP_COMPILE_ONLY=1")
            result = subprocess.run(
                ["sh", ROOT / "configure", f"--build={native}",
                 "--host=arm64e-apple-darwin", "--disable-nls",
                 "--without-bash-malloc"], cwd=directory, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("the compiler emits arm64e Mach-O objects... yes",
                          result.stdout)
            self.assertIn("arm64e link did not produce an arm64e Mach-O executable",
                          result.stdout)

    def test_cached_arm64e_c_abi_is_64_bit(self):
        # Exercise the actual generated configure branch independently of
        # target hardware; this cached full-ABI value is used by gettext.
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, CC="cc", gl_cv_host_cpu_c_abi="arm64e")
            env.pop("gl_cv_host_cpu_c_abi_32bit", None)
            result = subprocess.run(
                ["sh", ROOT / "configure", "--disable-nls",
                 "--without-bash-malloc"], cwd=directory, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn("checking 32-bit host C ABI... no", result.stdout)

    def test_native_build_tools_keep_their_explicit_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, CC="cc", CC_FOR_BUILD="cc",
                       CFLAGS="-O0 -DWHP_TARGET_ONLY=1",
                       CFLAGS_FOR_BUILD="-O0 -DWHP_BUILD_ONLY=1")
            result = subprocess.run(
                ["sh", ROOT / "configure", "--disable-nls",
                 "--without-bash-malloc"], cwd=directory, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
            for makefile in ("Makefile", "builtins/Makefile", "support/Makefile"):
                flags = next(line for line in (Path(directory) / makefile)
                             .read_text().splitlines()
                             if line.startswith("CFLAGS_FOR_BUILD ="))
                self.assertIn("-DWHP_BUILD_ONLY=1", flags)
                self.assertNotIn("-DWHP_TARGET_ONLY=1", flags)


if __name__ == "__main__":
    unittest.main()
