# Optional external GNU gettext

Bash includes GNU gettext 0.21.1's libintl as a fallback in lib/intl.
NLS is opt-in by default in the WHP fork. Use `--enable-nls` to enable
message catalogs and automatic provider selection; `--disable-nls` remains
supported.

To use a separately built gettext fork, install its runtime library and headers
in a dedicated prefix, then configure Bash in a fresh build directory:

    /path/to/bash/configure --enable-nls --with-external-gettext \
        --with-libintl-prefix=/path/to/gettext-prefix

The new option requires a usable external GNU libintl and prevents fallback
to libc or Bash's bundled copy. It uses the existing discovery and link checks.
The prefix is a search hint, not proof of provenance; verify INTLLIBS and the
linked library if a specific fork or revision is required. Do not combine
this option with --disable-nls or --with-included-gettext.

Build and install gettext separately with the same host ABI and SDK as Bash.
No dependency download is performed by configure. The bundled fallback and
Bash's translation catalogs remain available for standalone builds.
