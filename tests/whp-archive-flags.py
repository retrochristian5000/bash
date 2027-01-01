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
    log.unlink()

    relative_build = root / "relative-build"
    relative_build.mkdir()
    relative_env = dict(os.environ, AR="../native tools (host)/ar", ARFLAGS="cr",
                        RANLIB="../native tools (host)/ranlib")
    run(configure, cwd=relative_build, env=relative_env)
    run(["make", "pathnames.h"], cwd=relative_build)
    run(["make", "libglob.a"], cwd=relative_build / "lib/glob")
    assert log.read_text().splitlines() == ["ar", "ranlib", "ar", "ranlib"]


def check_archive_recovery(root, env, ar, ranlib):
    broken = root / "broken tools"
    working = root / "working tools"
    for directory in (broken, working):
        directory.mkdir()
    for name, tool in (("ar", ar), ("ranlib", ranlib)):
        bad = broken / name
        bad.write_text("#!/bin/sh\nexit 22\n")
        bad.chmod(0o755)
        good = working / name
        good.write_text(f'#!/bin/sh\nexec {shlex.quote(tool)} "$@"\n')
        good.chmod(0o755)
    # A broken first PATH hit must not hide a usable later pair.
    selected_env = dict(env, PATH=os.pathsep.join(
        [str(broken), str(working), env["PATH"]]),
        AR="ar", RANLIB="ranlib", ARFLAGS="cr",
        WHP_AR_EXPLICIT="no", WHP_RANLIB_EXPLICIT="no",
        WHP_TOOL_PREFIX="")
    # Suppress compiler-reported absolute tools to exercise later PATH hits.
    compiler = root / "compiler"
    compiler.write_text('#!/bin/sh\ncase "$1" in -print-prog-name=*) echo missing; exit 0;; esac\n'
                        f'exec {shlex.quote(shutil.which("cc"))} "$@"\n')
    compiler.chmod(0o755)
    selected_env["CC"] = str(compiler)
    selected = subprocess.run(["sh", str(PROBE), "--select"], cwd=root,
                              env=selected_env, capture_output=True, text=True)
    assert selected.returncode == 0, selected.stderr
    result = selected.stdout.splitlines()
    assert result == [str(working / "ar").replace(" ", r"\ "),
                      str(working / "ranlib").replace(" ", r"\ ")], result
    run(["sh", str(PROBE)], cwd=root,
        env=dict(selected_env, AR=result[0], RANLIB=result[1]))
    for explicit in ("WHP_AR_EXPLICIT", "WHP_RANLIB_EXPLICIT"):
        run(["sh", str(PROBE), "--select"], cwd=root,
            env=dict(selected_env, **{explicit: "yes"}), good=False)
    for name, value in zip(("AR", "RANLIB"), result):
        mixed = dict(selected_env, **{name: value, "WHP_" + name + "_EXPLICIT": "yes"})
        selected = subprocess.run(["sh", str(PROBE), "--select"], cwd=root,
                                  env=mixed, capture_output=True, text=True)
        assert selected.returncode == 0, selected.stderr
        assert selected.stdout.splitlines()[("AR", "RANLIB").index(name)] == value
    assert not list(root.glob("conftest.whp-archive-*"))


def check_configure_recovery(root, ar, ranlib):
    # Poison the implicit cached candidates, even when a working native
    # compiler and real archive tools are already available on PATH.
    build = root / "recovery-build"
    build.mkdir()
    env = dict(os.environ, ac_cv_prog_AR="false", ac_cv_prog_ac_ct_AR="false",
               ac_cv_prog_RANLIB="false", ac_cv_prog_ac_ct_RANLIB="false")
    for name in ("AR", "ARFLAGS", "RANLIB"):
        env.pop(name, None)
    configure = ["sh", str(ROOT / "configure"), "-C", "--disable-nls",
                 "--without-bash-malloc"]
    result = run(configure, cwd=build, env=env)
    assert "yes (recovered AR=" in result, result
    run(["make", "pathnames.h"], cwd=build)
    run(["make", "libglob.a"], cwd=build / "lib/glob")
    assert (build / "lib/glob/libglob.a").read_bytes().startswith(b'!<arch>\n')
    for tool in ("AR", "RANLIB"):
        rejected = root / ("explicit-bad-" + tool)
        rejected.mkdir()
        args = dict(os.environ, AR=ar, ARFLAGS="cr", RANLIB=ranlib)
        args[tool] = "false"
        result = run(configure, cwd=rejected, env=args, good=False)
        assert "cannot create and link a static library" in result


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

        check_archive_recovery(root, env, ar, ranlib)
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
        check_configure_recovery(root, ar, ranlib)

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
