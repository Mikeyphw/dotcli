###############################################
# RUST + GNU COREUTILS WRAPPER (ZSH VERSION)
# Safe + Lazy Caching + Fallback + Builtins
###############################################

RUST_DIR="$HOME/.cargo/bin/cargoutils"
GNU_DIR="${PREFIX:-/usr}/bin"

# Commands that must NOT use aliases
NO_ALIAS=("ls" "grep" "printf")

# Tools to wrap
TOOLS=(
    arch b2sum base64 basename cat chgrp chmod chown cp cut date dd df
    dir dirname du env fold head id join ln ls md5sum mkdir mktemp mv
    od paste printenv printf pwd readlink realpath rm rmdir seq sha1sum
    sha256sum sha512sum sleep sort split stat tail tee test touch tr
    true uname uniq wc who whoami yes
)

#####################################################
# Utilities
#####################################################
_in_array() {
    local needle="$1"; shift
    for t in "$@"; do [[ "$t" == "$needle" ]] && return 0; done
    return 1
}

#####################################################
# Lazy cache storage
#####################################################
typeset -gA COREUTILS_BIN_CACHE
typeset -gA COREUTILS_ALIAS_ALLOWED

#####################################################
# Resolve a single tool lazily
#####################################################
coreutils-resolve-binary() {
    local tool="$1"

    # Associative-array key presence is the cache signal. An empty value is a
    # deliberately cached "missing" result and must not trigger another probe.
    (( ${+COREUTILS_BIN_CACHE[$tool]} )) && return 0

    local rust="$RUST_DIR/$tool"
    local gnu="$GNU_DIR/$tool"

    # Determine binary
    if [[ -x "$rust" ]]; then
        COREUTILS_BIN_CACHE[$tool]="$rust"
    elif [[ -x "$gnu" ]]; then
        COREUTILS_BIN_CACHE[$tool]="$gnu"
    else
        COREUTILS_BIN_CACHE[$tool]=""   # mark as missing
    fi

    # Alias rules (cached once)
    if _in_array "$tool" "${NO_ALIAS[@]}"; then
        COREUTILS_ALIAS_ALLOWED[$tool]="no"
    else
        COREUTILS_ALIAS_ALLOWED[$tool]="yes"
    fi
}

#####################################################
# Re-cache: now clears, not rebuilds
#####################################################
coreutils-recache() {
    builtin printf "Clearing lazy coreutils cache…\n"
    COREUTILS_BIN_CACHE=()
    COREUTILS_ALIAS_ALLOWED=()
    builtin printf "Cache cleared. Will rebuild lazily.\n"
}

#####################################################
# Build wrappers only when an external implementation exists.
# Missing optional tools must never replace a working shell builtin/function.
#####################################################
for tool in "${TOOLS[@]}"; do
    [[ -x "$RUST_DIR/$tool" || -x "$GNU_DIR/$tool" ]] || continue
    unalias "$tool" 2>/dev/null
    unset -f "$tool" 2>/dev/null

# Special printf wrapper (supports -v)
if [[ "$tool" == "printf" ]]; then
eval '
printf() {
    # handle zsh builtin extension
    if [[ "$1" == "-v" ]]; then
        builtin printf "$@"
        return $?
    fi

    coreutils-resolve-binary printf
    local bin="${COREUTILS_BIN_CACHE[printf]}"

    if [[ -z "$bin" ]]; then
        builtin printf "rust-utils: no implementation for %s\n" "printf" >&2
        return 127
    fi

    if [[ "$bin" = -* ]]; then
        builtin printf "rust-utils: invalid binary path for %s → %s\n" "printf" "$bin" >&2
        return 127
    fi

    if [[ "${COREUTILS_ALIAS_ALLOWED[printf]}" == "yes" ]]; then
        if alias printf >/dev/null 2>&1; then
            command printf "$@"
            return $?
        fi
    fi

    command "$bin" "$@"
}
'
continue
fi

# Generic wrapper
eval "
$tool() {
    coreutils-resolve-binary $tool
    local bin=\"\${COREUTILS_BIN_CACHE[$tool]}\"

    if [[ -z \"\$bin\" ]]; then
        builtin printf \"rust-utils: no implementation for %s\n\" \"$tool\" >&2
        return 127
    fi

    if [[ \"\$bin\" = -* ]]; then
        builtin printf \"rust-utils: invalid binary path for %s → %s\n\" \"$tool\" \"\$bin\" >&2
        return 127
    fi

    if [[ \"\${COREUTILS_ALIAS_ALLOWED[$tool]}\" == \"yes\" ]]; then
        if alias $tool >/dev/null 2>&1; then
            command $tool \"\$@\"
            return \$?
        fi
    fi

    command \"\$bin\" \"\$@\"
}
"
done

#####################################################
# Debug
#####################################################
coreutils-debug() {
    local t="$1"
    [[ -z "$t" ]] && { builtin printf "usage: coreutils-debug <tool>\n"; return 1; }

    coreutils-resolve-binary "$t"
    builtin printf "--- debug %s ---\n" "$t"
    builtin printf "Binary:      %s\n" "${COREUTILS_BIN_CACHE[$t]:-(missing)}"
    builtin printf "Alias OK:    %s\n" "${COREUTILS_ALIAS_ALLOWED[$t]}"
    builtin printf "Has alias:   "
    if alias "$t" >/dev/null 2>&1; then alias "$t"; else builtin printf "no\n"; fi
    builtin printf "Shell sees:  %s\n" "$(command -v "$t")"
}
