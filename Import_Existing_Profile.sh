#!/bin/bash
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec ./runtime/python3 ./Import_Existing_Profile.py
