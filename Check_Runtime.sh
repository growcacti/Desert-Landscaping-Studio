#!/bin/bash
set -e
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
./runtime/python3 -c 'import tkinter,numpy,PIL; from PIL import ImageTk; print("Python/Tk/Pillow/NumPy OK:", tkinter.Tcl().eval("info patchlevel"),PIL.__version__,numpy.__version__)'
./runtime/blender --background --factory-startup --python-exit-code 1 --python-expr 'import bpy,numpy; print("Blender OK:",bpy.app.version_string)'
echo "Both runtimes passed the basic check."
