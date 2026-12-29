#!/bin/zsh -f
# SPDX-License-Identifier: GPL-3.0-or-later
# Run Bash's POSIX configure and make commands independently of Bash.
# Set the emulation before the target script or -c argument is parsed.
# Re-exec Zsh (not /bin/sh) so positional arguments and exit status are
# unchanged, including Autoconf's own CONFIG_SHELL re-exec.
unset ENV BASH_ENV ZDOTDIR POSIXLY_CORRECT SHELLOPTS BASHOPTS
exec /bin/zsh --emulate sh -f "$@"
