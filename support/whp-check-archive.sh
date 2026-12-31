#!/bin/sh
# Check that the selected host compiler, archiver flags and indexer can
# produce an ordinary static library accepted by the selected linker.
# Do not run the target executable: configure may be cross-compiling.
# Tool and flag strings have the same shell-word semantics as Make recipes.
set -e
work=conftest.whp-archive-$$
(umask 077 && mkdir "$work") || exit 1
trap 'rm -rf "$work"' 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
test -n "$AR" || { echo "no archiver selected" >&2; exit 1; }

# Put the provider first so the linker must resolve a reference from
# a later member, as it does for Bash's multi-object libraries.
cat >"$work/provider.c" <<'END_C'
int whp_archive_value(void);
int whp_archive_value(void) { return 42; }
END_C
cat >"$work/member.c" <<'END_C'
extern int whp_archive_value(void);
int whp_archive_probe(void);
int whp_archive_probe(void) { return whp_archive_value(); }
END_C
cat >"$work/main.c" <<'END_C'
extern int whp_archive_probe(void);
int main(void) { return whp_archive_probe() != 42; }
END_C

# Keep the working directory unchanged for relative tool paths and flags.
for source in provider member; do
    eval "$CC $CPPFLAGS $CFLAGS -c \"$work/$source.c\" -o \"$work/$source.$OBJEXT\""
done
eval "$AR $ARFLAGS \"$work/libprobe.a\" \"$work/provider.$OBJEXT\" \"$work/member.$OBJEXT\""
# A command that exits zero without producing a normal archive is not
# a successful writer.  Thin archives are not self-contained libraries.
test -f "$work/libprobe.a"
test "$(LC_ALL=C dd if="$work/libprobe.a" bs=8 count=1 2>/dev/null)" = '!<arch>'
if test -n "$RANLIB"; then
    eval "$RANLIB \"$work/libprobe.a\""
fi
rm -f "$work/provider.$OBJEXT" "$work/member.$OBJEXT"
eval "$CC $CPPFLAGS $CFLAGS $LDFLAGS \"$work/main.c\" \"$work/libprobe.a\" $LIBS -o \"$work/probe$EXEEXT\""
test -f "$work/probe$EXEEXT"
