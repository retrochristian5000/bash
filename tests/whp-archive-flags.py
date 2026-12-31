#!/usr/bin/env python3
"""Exercise the real archive probe and generated Makefile failure handling."""
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROBE = ROOT / 'support/whp-check-archive.sh'


def run(args, *, cwd, env=None, good=True):
    result = subprocess.run(args, cwd=cwd, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert (result.returncode == 0) == good, (args, result.returncode, result.stdout)
    return result.stdout


def check_tool_paths(root, ar, ranlib):
    tools = root / "native tools (host)"
    tools.mkdir()
    log = root / "archive.log"
    for name, command in (("ar", ar), ("ranlib", ranlib)):
        wrapper = tools / name
        wrapper.write_text(
            f'#!/bin/sh\necho {name} >> {shlex.quote(str(log))}\n'
            f'exec {shlex.quote(command)} "$@"\n')
        wrapper.chmod(0o755)

    build = root / "path-build"
    build.mkdir()
    env = dict(os.environ, AR=str(tools / "ar"), ARFLAGS="cr",
               RANLIB=str(tools / "ranlib"))
    configure = ["sh", str(ROOT / "configure"), "-C", "--disable-nls",
                 "--without-bash-malloc"]
    # A site or cross-build cache can name a different, working pair.
    # Exercise both the prefixed and unprefixed Autoconf lookups.
    env.update(ac_cv_prog_AR=ar, ac_cv_prog_ac_ct_RANLIB=ranlib)
    run(configure, cwd=build, env=env)
    assert log.read_text().splitlines() == ["ar", "ranlib"]
    log.unlink()
    env.pop("ac_cv_prog_AR")
    env.pop("ac_cv_prog_ac_ct_RANLIB")
    env.update(ac_cv_prog_ac_ct_AR=ar, ac_cv_prog_RANLIB=ranlib)
    run(configure, cwd=build, env=env)
    assert log.read_text().splitlines() == ["ar", "ranlib"]
    log.unlink()
    run(["make", "pathnames.h"], cwd=build)
    run(["make", "libglob.a"], cwd=build / "lib/glob")
    assert log.read_text().splitlines() == ["ar", "ranlib"]


def main():
    ar = shutil.which('ar')
    ranlib = shutil.which('ranlib')
    assert ar and ranlib
    env = dict(os.environ, CC=os.environ.get('CC', 'cc'), CPPFLAGS='', CFLAGS='',
               LDFLAGS='', LIBS='', AR=ar, RANLIB=ranlib,
               OBJEXT='o', EXEEXT='')
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)

        def probe(flags, *, archiver=ar, indexer=ranlib, good=True):
            run(['sh', str(PROBE)], cwd=root,
                env=dict(env, ARFLAGS=flags, AR=archiver, RANLIB=indexer),
                good=good)
            assert not list(root.glob('conftest.whp-archive-*'))

        for flags in ('cr', '-cr', 'crs'):
            probe(flags)
        probe('crs', indexer=':')
        probe('t', good=False)
        probe('cr', archiver=':', good=False)
        probe('cr', indexer='false', good=False)
        # A single-member archive can link even if a wrapper drops inputs.
        lossy = root / 'one-member-ar'
        lossy.write_text(f'#!/bin/sh\nexec {shlex.quote(ar)} "$1" "$2" "$3"\n')
        lossy.chmod(0o755)
        probe('cr', archiver=shlex.quote(str(lossy)), good=False)
        llvm_ar = shutil.which('llvm-ar')
        llvm_ranlib = shutil.which('llvm-ranlib')
        if llvm_ar and llvm_ranlib:
            probe('cr', archiver=shlex.quote(llvm_ar), indexer=shlex.quote(llvm_ranlib))
            probe('crT', archiver=shlex.quote(llvm_ar), indexer=shlex.quote(llvm_ranlib),
                  good=False)
        version = subprocess.run([ar, '--version'], text=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT).stdout
        if 'GNU ar' in version:
            probe('crD')
            probe('crT', good=False)

        bad = root / 'bad-config'
        bad.mkdir()
        configure = run(['sh', str(ROOT / 'configure'), '--disable-nls',
                         '--without-bash-malloc'], cwd=bad,
                        env=dict(os.environ, AR=ar, ARFLAGS='t', RANLIB=ranlib),
                        good=False)
        assert 'cannot create and link a static library with AR=' in configure

        check_tool_paths(root, ar, ranlib)

        # A failed indexer must fail the real archive target and remove
        # the partial output, so a second make cannot skip the repair.
        if len(sys.argv) == 2:
            build = pathlib.Path(sys.argv[1]).resolve()
            glob = build / 'lib/glob'
            archive = glob / 'libglob.a'
            assert archive.is_file()
            archive.unlink()
            run(['make', 'libglob.a', 'ARFLAGS=t'], cwd=glob, good=False)
            assert not archive.exists()
            run(['make', 'libglob.a', 'RANLIB=false'], cwd=glob, good=False)
            assert not archive.exists()
            failed = root / 'partial-ar'
            failed.write_text('#!/bin/sh\n: > "$2"\nexit 41\n')
            failed.chmod(0o755)
            run(['make', 'libglob.a', 'AR=' + str(failed)], cwd=glob, good=False)
            assert not archive.exists()
            run(['make', 'libglob.a'], cwd=glob)
            assert archive.read_bytes().startswith(b'!<arch>\n')

    print('Archive creation/link, invalid flags, no-op tools and retry checks passed')


if __name__ == '__main__':
    main()
