#!/bin/sh
# Container start-up: give MakeMKV a fresh settings file with a key, then run
# bdrip with the container's arguments.
#
# MAKEMKV_KEY=BETA (default)  fetch the current beta key from the MakeMKV forum
# MAKEMKV_KEY=T-...           use this key
# MAKEMKV_KEY=NONE            write no key (MakeMKV's evaluation mode)
# BDRIP_DEVICE                the drive (default /dev/sr0); /output is the library
set -eu

# With docker run --user <uid>, HOME is often "/" and not writable.
if [ -z "${HOME:-}" ] || [ "$HOME" = / ] || ! [ -w "$HOME" ]; then
    export HOME=/tmp/bdrip-home
fi
mkdir -p "$HOME/.MakeMKV"
settings="$HOME/.MakeMKV/settings.conf"

# bdrip's config, made fresh at each start like MakeMKV's.
export XDG_CONFIG_HOME="$HOME/.config"
mkdir -p "$XDG_CONFIG_HOME/bdrip"
cat > "$XDG_CONFIG_HOME/bdrip/config.toml" <<EOF
output_dir = "/output"
device = "${BDRIP_DEVICE:-/dev/sr0}"
EOF

beta_key=/opt/bdrip-docker/makemkv_beta_key.py
case "${MAKEMKV_KEY:-BETA}" in
    BETA)
        if ! python3 "$beta_key" --settings "$settings"; then
            echo "warning: no MakeMKV beta key; MakeMKV may refuse Blu-rays until one is available" >&2
        fi
        ;;
    NONE) ;;
    *) python3 "$beta_key" --settings "$settings" --key "$MAKEMKV_KEY" ;;
esac

exec bdrip "$@"
