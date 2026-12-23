#!/bin/sh
# Separate persistent profile. No changes to the normal Luna instance or grants.
set -eu
cd "$(dirname "$0")"
export LUNA_COMPARE=1
exec ./run.sh
