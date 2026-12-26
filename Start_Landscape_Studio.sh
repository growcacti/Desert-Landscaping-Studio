#!/bin/bash
set -e
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
mkdir -p Data Projects
if [ "$(uname -m)" != x86_64 ]; then
  echo "This portable edition requires an x86-64 Intel or AMD Linux PC." >&2
  exit 1
fi
exec ./runtime/python3 ./studio_blender.py "$@"
