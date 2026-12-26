# Desert Landscape Studio — Complete Edition
Note May not completely work as I can not get every thing needed uploaded.
December 22, 2026. Complete consolidated distribution for MX Linux or Windows.
No earlier Studio ZIP or separate plant model download is required.

## Start here

1. Close any running copy of Studio. Back up your old program folder, saved
   garden JSON files, and your user settings before changing versions.
2. Extract the entire ZIP to a new, permanent folder. Keep its subfolders intact.
3. On MX Linux, open a terminal in the extracted Desert_Landscape_Studio folder:
       python3.14 studio_blender.py
   Or use ./start_linux.sh (Python 3.14 if available, otherwise Python 3).
   On Windows run start_windows.bat. The launchers always start the full Studio.
4. Create a new design or open a saved project. Do not run each Python module
   or put Python scripts inside the assets directory.

## System requirements

Python 3 with Tkinter; Pillow is recommended for image features and preview.
If Pillow is missing, install it into the Python environment you use to launch
Studio (for example, python3.14 -m pip install pillow in your own virtual
environment). If Tkinter is missing, ensure your Python has Tcl/Tk support.
Install the Blender desktop application for model-based previews and exports.
Studio locates Blender on PATH; if needed use Blender > Set Blender executable.
No pip installation of bpy is required, even with Python 3.14.

## Included model library

- 81 Phoenix water-wise catalog entries with matching top-down PNG artwork.
- 107 default plant catalog records including four extra named variants from the earlier 37-entry database.
- 112 GLB mesh files and 112 corresponding transparent 384x384 PNG files.
- All 107 default records have prelinked GLB/PNG pairs: 95 indexed matches and
  12 illustrative proxies for older unidentified artwork (including a generic palm).
- Plant/material CSV management, asset gallery, precision drawing, ground areas,
  rotation/mirror controls, estimates, irrigation quantities and side artwork.

The 107 links are already stored in Phoenix_3D_Assets/default_plant_models.csv.
No association step is required, even if you have an existing Studio settings
file or open an old design. Missing links automatically use the bundled models.
Valid custom links are preserved; an explicit removal in this version stays
removed. The manager continues to support manual model replacement.
The default links are portable and follow the location of this program folder.
The normal plan now prefers the associated PNG for every matched plant,
including when older project catalogs still contain SVG-style symbols. Your
original images remain in the saved records unless you explicitly choose
Blender > Apply linked top-down PNGs to database. Save reusable libraries and
the design after applying; make a backup first. Disable View > Prefer linked
top-down PNGs to use the original artwork, or assign a custom PNG in the
Model Manager. Plant artwork is enabled on launch. Unmatched plants retain
their original artwork or placeholder; Blender > Plants needing artwork /
models lists those entries for later association.

## Preview

View > 3D landscape preview (associated models) or the same command in Blender.
The preview renders using Blender in the background inside a Studio window,
with rotate, tilt, zoom, camera presets, quality controls and PNG export.
It is a rendered preview, not an instant, real-time 3D viewport. Use Draft for
speed. The associated-model preview and .blend export now also include
selected ground material photographs automatically (all 18 supplied gravel
photos and custom material images). Photos repeat at an estimated physical
scale and use subtle bump shading, rather than millions of individual stones.
Ground polygon/circle/rectangle shapes retain their outlines. Generic
planting soil, paved paths, boulders, decks, patios and water receive
illustrative procedural surface shaders. Structure artwork appears on the top surface. Associate GLB… in the Structures
tab links a reusable 3D model independently of the 2D image; it copies the
GLB to ~/.desert_landscape_studio/structure_models and writes the link to
your structures.csv. Existing placed copies with matching template names use
the latest link. The 3D mesh is fitted to the footprint and obeys transforms;
height zero preserves proportional model height and the model bottom is
placed at grade, not excavated. Missing GLBs fall back to surface artwork. Older placed structures can
retrieve missing artwork from matching templates in your reusable database.
Visible pool/deck/patio and other recognized hardscape image layers appear as
transparent textured planes automatically. Use Image Layers > Toggle selected
image in 3D to include an arbitrary image or keep a reference image 2D only.
Raised structures retain their approximate rectangular height. A flat image
does not determine exact pool depth or deck geometry.
Packed images travel with the exported .blend file; no external texture
folder is needed for Blender. The simple-shape preview remains available without Blender. Export a
.blend file only if you want to edit the full scene in Blender.

## Your existing projects and settings

Studio stores reusable libraries and model settings in
~/.desert_landscape_studio (Linux; corresponding home directory on Windows).
The ZIP does not include the files on your computer. Leave these user settings
in place unless you intentionally want a reset. A project stores its own
catalog and placed artwork, so older projects may show their older catalog.
Existing designs automatically find bundled models by plant name or indexed
botanical matches. Existing stored 2D artwork is left unchanged unless you apply linked PNGs. For a fresh project
the complete bundled catalog is available on startup. Missing old paths are
automatically resolved when a bundled equivalent exists. Keep custom plants
and external model files that are not part of the bundle in a separate backup.

## Folder contents

- studio_blender.py: full application entry point.
- desert_landscape.py: core application (keep alongside all Python modules).
- assets/ and materials/: original artwork, textures and data.
- Phoenix_3D_Assets/GLB and PNG: ready-to-use plant mesh and map images.
- Phoenix_3D_Assets/default_plant_models.csv: prelinked default catalog.
- Phoenix_3D_Assets/plant_model_index.csv: index for matching additional records.
- plant_csv_manager.py: standalone CSV manager (start_csv_manager.sh/.bat).
- sample_garden.json: example design; it retains the original sample catalog.
- Other CSV files, Python modules and companion guides: keep in this folder.
- docs/ contains older reference guides; ignore their old installation steps.

The plant models are original illustrative procedural meshes, not exact
botanical scans. Plant sizes and estimate defaults should be independently
verified before professional specifications. Blender supplies its own bpy.

## User manual
Open Help > User manual (PDF) or read docs/Desert_Landscape_Studio_User_Manual.pdf.
Back up the entire personal profile, including structure_models, before transfer.

### Updated Plant Model Manager
Use Blender > 3D Plant Model Manager. Select or search for a plant,
view its linked PNG and actual model, edit catalog details, or open the
mesh in Blender to reshape individual leaves and branches. Export a
separate GLB and use Replace GLB to associate it safely. See
`docs/PLANT_MODEL_MANAGER_GUIDE.txt` for the complete workflow.
