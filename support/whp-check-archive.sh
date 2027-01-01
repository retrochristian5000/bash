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
# Recovery is only for automatically selected tools.  Explicit tool
# commands and the caller's archive flags are never replaced.
if test "${1-}" = --select; then
    archive_candidate ()
    {
        test -f "$1" && test -x "$1" || return 0
        case "$1" in
            /*) candidate=$1 ;;
            *) candidate="$(pwd -P)/$1" ;;
        esac
        # The same shell-word representation is consumed by Make recipes.
        printf '%s\n' "$candidate" | LC_ALL=C sed 's/[^a-zA-Z0-9_./+-]/\\&/g'
    }
    archive_candidates ()
    {
        test -z "$2" || printf '%s\n' "$2"
        test "$3" = no || return 0
        compiler_tool=$(eval "$CC -print-prog-name=$1" 2>/dev/null) || compiler_tool=
        case "$compiler_tool" in
            */*) archive_candidate "$compiler_tool" ;;
        esac
        # AC_CHECK_TOOL finds only the first PATH hit. Search all actual
        # candidate executables, including alternative implementations.
        for tool_name in "${WHP_TOOL_PREFIX-}$1" "$1" "llvm-$1" "gcc-$1"; do
            set -f
            saved_ifs=$IFS
            IFS=:
            for directory in $PATH; do
                IFS=$saved_ifs
                archive_candidate "${directory:-.}/$tool_name"
            done
            IFS=$saved_ifs
            set +f
        done
    }
    archive_candidates ar "${AR-}" "${WHP_AR_EXPLICIT-yes}" |
        awk '!seen[$0]++' > "$work/ar"
    archive_candidates ranlib "${RANLIB-}" "${WHP_RANLIB_EXPLICIT-yes}" |
        awk '!seen[$0]++' > "$work/ranlib"
    while IFS= read -r candidate_ar; do
        while IFS= read -r candidate_ranlib; do
            printf 'archive recovery: AR=%s RANLIB=%s\n' "$candidate_ar" "$candidate_ranlib" >&2
            if AR="$candidate_ar" RANLIB="$candidate_ranlib" "${CONFIG_SHELL:-/bin/sh}" "$0" >&2; then
                printf '%s\n%s\n' "$candidate_ar" "$candidate_ranlib"
                exit 0
            else
                status=$?
                test "$status" -le 128 || exit "$status"
            fi
        done < "$work/ranlib"
    done < "$work/ar"
    exit 1
fi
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
