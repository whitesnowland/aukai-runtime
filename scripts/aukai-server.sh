#!/usr/bin/env sh
set -eu

exec python3 /opt/aukai/server/aukai_server.py "$@"
