#!/bin/sh

exec "$(dirname -- "$0")/run-webui.sh" --update "$@"
