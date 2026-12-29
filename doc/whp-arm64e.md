# Bash Apple ARM64e build contract
A requested `--host=arm64e-apple-darwin...` must produce thin ARM64e
Mach-O objects and an ARM64e linked executable. The configure check links
an actual object using the same separation of compiler and linker flags as
the final Bash build. Specify the ABI in `CC` or in both `CFLAGS` and
`LDFLAGS`; a compile-only target selector does not select the final link ABI.
Build-time helpers retain their separately supplied `CFLAGS_FOR_BUILD`
even for native builds.
