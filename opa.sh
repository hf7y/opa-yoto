#!/bin/sh
# sh opa.sh                     set up the Opa card (once)
# sh opa.sh "Pirate ship.m4a"   add a story to the shelf
# sh opa.sh help                everything else
exec python3 "$(dirname "$0")/yoto.py" tpc_tVXbntfS9UpF1QHBjLb9yx "$@"
