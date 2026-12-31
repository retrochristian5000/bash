#!/usr/bin/env python3
"""Check optimized Autoconf probes and synthetic wait statuses."""
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def check_feature_requests(path):
    # Reuse host probes, overriding individual results as a cross build can.
    work = path / 'features'
    work.mkdir()
    def configure(*args, error=None, **answers):
        result = subprocess.run(
            [str(ROOT / 'configure'), '-C', '--disable-nls', '--disable-readline',
             *args], cwd=work, env=dict(os.environ, **answers),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if error is None:
            assert result.returncode == 0, result.stdout[-1000:]
        else:
            assert result.returncode != 0 and error in result.stdout, result.stdout[-1000:]
        return result.stdout

    # Defaults can degrade gracefully even when both capabilities are absent.
    unavailable = dict(bash_cv_dev_fd='absent', bash_cv_sys_named_pipes='missing')
    log = configure('--enable-progcomp', ac_cv_func_regexec='no', **unavailable)
    assert 'ignoring --enable-progcomp' in log
    assert '#define PROGRAMMABLE_COMPLETION 1' not in (work / 'config.h').read_text()
    configure('--enable-cond-regexp', '--disable-cond-command',
              error='--enable-cond-regexp requires --enable-cond-command')
    configure('--enable-cond-regexp', ac_cv_func_regexec='no',
              error='--enable-cond-regexp requires regex.h')
    configure('--enable-process-substitution', **unavailable,
              error='--enable-process-substitution requires file descriptor paths')
    configure('--enable-process-substitution', bash_cv_dev_fd='absent',
              bash_cv_sys_named_pipes='present')
    configure('--enable-process-substitution', bash_cv_dev_fd='standard',
              bash_cv_sys_named_pipes='missing')


def check_regeneration(build, path):
    # Exercise the generated Makefile without rewriting the source checkout.
    recipe = path / 'fixture.mk'
    shutil.copyfile(build / 'Makefile', recipe)
    tools = path / 'host tools'
    tools.mkdir()
    generator = tools / 'autoconf'
    generator.write_text('#!/bin/sh\nprintf "%s\\n" "selected $*" > configure\n')
    generator.chmod(0o755)
    make = ['make', '-f', 'fixture.mk', 'srcdir=.', 'regen-configure']
    output = path / 'configure'
    env = dict(os.environ, AUTOCONF=str(generator))
    run(make, cwd=path, env=env)
    assert output.read_text() == 'selected \n'
    env['PATH'] = str(tools) + os.pathsep + env['PATH']
    run(make + ['AUTOCONF=autoconf -f'], cwd=path, env=env)
    assert output.read_text() == 'selected -f\n'
    env.pop('AUTOCONF')
    output.unlink()
    run(make[:-1] + ['configure'], cwd=path, env=env)
    assert output.read_text() == 'selected \n'


def main():
    build = pathlib.Path(sys.argv[1]).resolve()
    config = (build / 'config.h').read_text()
    assert 'WEXITSTATUS_OFFSET' not in config
    assert '#define socklen_t ' not in config
    cc = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp)
        check_regeneration(build, path)
        check_feature_requests(path)
        # The original unused assignment could disappear at -O2.
        src = path / 'errlist.c'
        exe = path / 'errlist'
        src.write_text('''
#include <errno.h>
extern char *sys_errlist[];
extern int sys_nerr;
int main(void) {
  volatile int count = sys_nerr;
  const char *volatile msg = sys_errlist[0];
  return count <= 0 || msg == 0;
}
''')
        result = subprocess.run(cc + ['-O2', str(src), '-o', str(exe)],
                                capture_output=True)
        expected = result.returncode == 0
        assert ('#define HAVE_SYS_ERRLIST 1' in config) == expected
        # Drive all 256 exit values with both the platform's real macros
        # and a synthetic lvalue-taking implementation with no W_EXITCODE.
        src = path / 'wait-status.c'
        for fixture in ('', '''
#undef W_EXITCODE
#undef WEXITSTATUS
#undef WIFEXITED
#define WEXITSTATUS(s) ((*(int *)&(s) >> 16) & 255)
#define WIFEXITED(s) ((*(int *)&(s) & 65535) == 0)
'''):
            src.write_text('''
#include <unistd.h>
#include <sys/wait.h>
#include <assert.h>
#define HAVE_SYS_WAIT_H 1
''' + fixture + '''
#include "posixwait.h"
int main(void) {
  WAIT status;
  for (int i = 0; i < 256; i++) {
    assert(bash_make_wait_status(i, &status));
    assert(WIFEXITED(status));
    assert(WEXITSTATUS(status) == i);
  }
  return 0;
}
''')
            run(cc + ['-std=c11', '-O2', '-D_DEFAULT_SOURCE', '-D_DARWIN_C_SOURCE',
                      '-I' + str(ROOT / 'include'), str(src),
                      '-o', str(exe)])
            run([str(exe)])
    run([str(build / 'bash'), '-c', '''
set -o pipefail
shopt -s lastpipe
finish() { return "$1"; }
for code in 0 1 2 42 127 128 130 255; do
  : | finish "$code"
  result=("$?" "${PIPESTATUS[@]}")
  [[ ${result[0]} == "$code" && ${result[1]} == 0 &&
     ${result[2]} == "$code" ]] || exit 9
done
'''])
    print('Real optimized symbol detection, 512 wait-status encodings and lastpipe passed')
    if os.environ.get('AUTOCONF') or shutil.which('autoconf'):
        run([sys.executable, str(ROOT / 'tests' / 'whp-m4-types.py')])
    else:
        print('Skipping M4 type fixtures because Autoconf is unavailable')


if __name__ == '__main__':
    main()
