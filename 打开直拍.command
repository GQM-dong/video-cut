#!/bin/zsh
set -eu
base=${0:A:h}
exec "$base/run" --edit "$@"
