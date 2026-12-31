#!/bin/sh
# Verify a thin, little-endian ARM64e Mach-O header without requiring lipo.
# The high CPU subtype byte contains capability/version bits, not the subtype.
case ${2-} in
  object) kind=01000000 ;;
  executable) kind=02000000 ;;
  dylib) kind=06000000 ;;
  *) exit 1 ;;
esac
header=$(LC_ALL=C od -An -tx1 -N16 "$1" | tr -d '[:space:]')
case "$header" in
  cffaedfe0c000001020000??"$kind") exit 0 ;;
  *) exit 1 ;;
esac
