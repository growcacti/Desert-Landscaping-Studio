#!/bin/bash
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec ./runtime/python3 ./plant_csv_manager.py "$@"
