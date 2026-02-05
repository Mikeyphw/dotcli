#!/bin/bash

# Prepend PATH
export PATH="$HOME/.local/bin/common:$HOME/.local/bin/specific:$PATH"

# Add completions to fpath
fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)

# Source files
