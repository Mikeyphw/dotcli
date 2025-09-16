#!/bin/bash

if [ -z "$1" ]; then
    exit 1
fi

BASE62=({0..9} {A..Z} {a..z})

hex2dec() {
    echo "ibase=16; $(echo "$1" | tr '[:lower:]' '[:upper:]')" | bc
}

encoded=$(
    hex_hash=$(echo -n "$1" | sha256sum | awk '{print $1}')
    dec_hash=$(hex2dec "$hex_hash")
    base62_hash=""
    
    while [ $dec_hash -gt 0 ]; do
        remainder=$((dec_hash % 62))
        base62_hash="${BASE62[remainder]}$base62_hash"
        dec_hash=$((dec_hash / 62))
    done
    
    [ -z "$base62_hash" ] && base62_hash="0"
    echo "$base62_hash"
)

echo "$encoded"